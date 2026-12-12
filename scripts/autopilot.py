import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path

from autopilot_assets import (
    find_character_rig,
    find_scene_clip,
    find_scene_image,
    prepare_clip,
    prepare_image,
)
from autopilot_config import (
    CHARACTERS,
    MOTIONS,
    PRESETS,
    VISUAL_STYLES,
    VOICES,
    resolve_character,
)
from autopilot_media import (
    generate_ai_image,
    probe_json,
    read_err,
    synthesize_voice,
)
from autopilot_render import mux_and_qc
from autopilot_stage import render_actor_clip

GEMINI_TEXT_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash-lite",
]
GEMINI_IMG_MODEL = "gemini-2.5-flash-image"

SHOTS = ["wide", "medium", "close", "over", "medium", "close", "wide", "over", "close", "medium", "wide", "close"]
MOODS = ["hook", "penasaran", "jelas", "hangat", "tegang", "jelas", "lucu", "hangat", "penasaran", "jelas", "hangat", "punch"]

SHOT_MOTIONS = [
    "zoom='zoom+0.0014':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
    "zoom='1.12-0.0012*on':x='iw*0.55-(iw/zoom/2)':y='ih*0.45-(ih/zoom/2)'",
    "zoom='1.08':x='(iw-iw/zoom)*(on/{frames})':y='ih*0.48-(ih/zoom/2)'",
    "zoom='1.02+0.0011*on':x='iw*0.44-(iw/zoom/2)':y='ih*0.52-(ih/zoom/2)'",
]


def _env_bool(name, default=False):
    val = os.getenv(name, "").strip().lower()
    if not val:
        return default
    return val in ("1", "true", "yes", "ya", "on")


def _ratio_dims(ratio):
    if ratio == "16:9":
        return 1280, 720
    return 720, 1280


def _extract_json(raw):
    cleaned = re.sub(r"^```(?:json)?|```$", "", (raw or "").strip(), flags=re.MULTILINE).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("Respons model bukan JSON valid")
    return json.loads(cleaned[start : end + 1])


def _clean_topic_phrase(topic):
    t = re.sub(r"\s+", " ", (topic or "").strip())
    return re.sub(r"^(kenapa|mengapa|bagaimana|apa)\s+", "", t, flags=re.IGNORECASE).strip() or t


def _build_character_bible(char_key, preset_key, topic, char_lock, style_key):
    if char_key == "tanpa_karakter":
        return {
            "key": "tanpa_karakter",
            "voice_default": CHARACTERS["tanpa_karakter"]["voice"],
            "visual_lock": (
                f"no human character, no person, no mascot, pure environment and visual storytelling "
                f"for '{topic}', {VISUAL_STYLES.get(style_key, VISUAL_STYLES['animasi_3d'])}"
                + (f", {char_lock}" if char_lock else "")
            ),
        }
    base_char = CHARACTERS.get(char_key, CHARACTERS["pelajar_kepo"])
    style_desc = VISUAL_STYLES.get(style_key, VISUAL_STYLES["animasi_3d"])
    lock_note = f", {char_lock}" if char_lock else ""
    return {
        "key": char_key,
        "voice_default": base_char["voice"],
        "visual_lock": (
            f"{base_char['desc']}, consistent character design for '{char_key}', "
            f"expressive face, natural posture, story '{topic}' ({preset_key}), {style_desc}{lock_note}"
        ),
    }


def _build_sub_visuals(topic, preset_info, char_lock_desc, style_desc, scene_idx, vo_text, main_vis):
    setting = preset_info["setting"]
    base_prefix = f"{style_desc}, {setting}, {char_lock_desc}"
    short_vo = " ".join((vo_text or "").split()[:14])
    return [
        f"{base_prefix}, wide establishing shot, scene {scene_idx} shot 1: {short_vo}, atmospheric lighting, no text, no watermark",
        f"{base_prefix}, medium narrative action shot, scene {scene_idx} shot 2: {main_vis[:170]}, dynamic angle, no text, no watermark",
        f"{base_prefix}, dramatic close-up detail shot, scene {scene_idx} shot 3 focusing on core detail of '{topic}', rich texture, no text, no watermark",
        f"{base_prefix}, cinematic atmospheric angle shot, scene {scene_idx} shot 4 continuing story of '{topic}', depth and mood, no text, no watermark",
    ]


def _fallback_scenes(topic, preset_key, char_bible, style_key, scene_count):
    preset_info = PRESETS.get(preset_key, PRESETS["fakta_unik"])
    style_desc = VISUAL_STYLES.get(style_key, VISUAL_STYLES["animasi_3d"])
    char_lock_desc = char_bible["visual_lock"]
    core = _clean_topic_phrase(topic)
    low = core.lower()

    if "borobudur" in low:
        beats = [
            ("hook", f"Bayangkan berdiri di puncak {core} saat fajar mulai menyingsing. Kabut tipis menyelimuti perbukitan, dan susunan batu vulkanik raksasa ini seolah menyimpan kisah ribuan tahun."),
            ("penasaran", f"Banyak yang mengira {core} cuma tumpukan batu raksasa tanpa sistem. Padahal setiap lekuk tangga dan terasnya dirancang dengan perhitungan matang agar tahan gempa dan hujan tropis."),
            ("jelas", f"Menariknya, struktur {core} tersusun bertingkat seperti perjalanan batin. Dari bagian bawah yang ramai kisah duniawi, naik menuju bagian atas yang tenang dan terbuka ke langit."),
            ("hangat", f"Kalau kamu perhatikan relief di dindingnya, ukiran-ukiran itu bercerita tentang kehidupan sehari-hari. Ada kapal layar, warga, pepohonan, sampai ekspresi wajah yang terasa sangat manusiawi."),
            ("tegang", f"Bayangkan betapa rumitnya membangun mahakarya sebesar ini tanpa alat berat modern. Ribuan batu diukir lalu dirangkai saling mengunci satu sama lain."),
            ("jelas", f"Salah satu detail cerdik di {core} adalah sistem drainasenya. Air hujan dialirkan lewat celah dan pancuran khusus agar batu tidak mudah lapuk tergenang."),
            ("lucu", f"Lucunya, dulu waktu datang ke candi, banyak orang cuma buru-buru foto lalu pulang. Padahal kalau pelan-pelan menyimak ceritanya, setiap sudutnya punya makna sendiri."),
            ("hangat", f"Saat sinar matahari mengenai batuan gelapnya, suasananya bikin siapa pun betah berhenti sebentar. Ada rasa kagum yang susah digantikan cuma lewat layar ponsel."),
            ("penasaran", f"Warisan seperti {core} juga bikin kita sadar bahwa ketekunan lintas generasi itu nyata. Sesuatu yang dibangun dengan niat kuat bisa bertahan berabad-abad."),
            ("jelas", f"Pesan sederhananya, karya besar selalu lahir dari detail kecil yang dikerjakan dengan sabar. Bukan instan, tapi dipikirkan untuk jangka panjang."),
            ("hangat", f"Kapan pun kamu berkunjung atau membaca kisah tentang {core}, coba lihat melampaui bentuk luarnya. Ada jejak budaya dan kecerdasan leluhur yang patut dihargai."),
            ("punch", f"Pada akhirnya, {core} bukan cuma destinasi wisata sejarah. Ia adalah pengingat bahwa karya yang dirawat dengan akal dan rasa akan selalu punya cerita untuk diteruskan."),
        ]
    else:
        beats = [
            ("hook", f"Pernah nggak sih kamu mikirin soal {core}? Sekilas kelihatan biasa, tapi kalau dikulik lebih dalam, ceritanya jauh lebih seru dari yang dibayangkan."),
            ("penasaran", f"Banyak orang langsung nebak asal-usul {core} dari luarnya saja. Padahal ada proses dan alasan di baliknya yang bikin semuanya jadi masuk akal."),
            ("jelas", f"Hal paling menarik dari {core} ada pada cara kerjanya sehari-hari. Detail kecil yang sering kita lewatkan justru jadi kunci utamanya."),
            ("hangat", f"Coba bayangin suasananya langsung di kehidupan nyata. Hal-hal sederhana di sekitar kita sering kasih gambaran yang jauh lebih gampang dipahami."),
            ("tegang", f"Masalahnya, kalau salah paham soal {core}, keputusan yang diambil bisa kurang pas. Di sinilah kita perlu lihat fakta utuhnya pelan-pelan."),
            ("jelas", f"Begitu dibandingkan dengan kenyataan di lapangan, bedanya langsung kelihatan. Nggak serumit yang sering ditakutkan banyak orang."),
            ("lucu", f"Kadang kita suka bikin teori sendiri yang malah bikin pusing. Padahal penjelasan aslinya simpel banget sampai bikin kita manggut-manggut sendiri."),
            ("hangat", f"Kalau diperhatikan lagi, banyak kebiasaan di sekitar kita yang punya alasan praktis. Tinggal mau atau nggak kita meluangkan waktu buat memperhatikannya."),
            ("penasaran", f"Dari {core} ini kita juga bisa lihat pola yang mirip di hal lain. Sesuatu yang konsisten biasanya punya fondasi yang kuat."),
            ("jelas", f"Intinya, ngerti alasan di balik {core} bikin kita nggak gampang ikut-ikutan arus tanpa tahu maksudnya."),
            ("hangat", f"Semoga cerita singkat tentang {core} ini bisa jadi teman ngobrol atau bahan renungan santai hari ini."),
            ("punch", f"Kesimpulannya, {core} ngajarin kita satu hal penting: perhatikan detail kecilnya, karena di situlah letak makna sebenarnya."),
        ]

    scenes = []
    for i in range(scene_count):
        mood, vo = beats[i % len(beats)]
        shot = SHOTS[i % len(SHOTS)]
        visual = (
            f"{style_desc}, {preset_info['setting']}, {char_lock_desc}, "
            f"scene {i + 1} depicting '{topic}', {mood} atmosphere, rich storytelling details, no text, no watermark"
        )
        sub_vis = _build_sub_visuals(topic, preset_info, char_lock_desc, style_desc, i + 1, vo, visual)
        scenes.append({"vo": vo, "visual": visual, "sub_visuals": sub_vis, "shot": shot, "mood": mood})
    return scenes


def _call_gemini_text(model_name, prompt, api_key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    txt = ""
    for cand in data.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            if part.get("text"):
                txt += part["text"]
    return _extract_json(txt)


def _generate_scenes(topic, preset_key, char_bible, style_key, scene_count, api_key):
    preset_info = PRESETS.get(preset_key, PRESETS["fakta_unik"])
    style_desc = VISUAL_STYLES.get(style_key, VISUAL_STYLES["animasi_3d"])
    char_lock_desc = char_bible["visual_lock"]
    fallback = _fallback_scenes(topic, preset_key, char_bible, style_key, scene_count)

    if not api_key:
        return fallback, char_bible, "fallback-story", None

    prompt = (
        f"Kamu adalah kreator konten, penulis cerita, dan sutradara yang gaya berceritanya hidup, hangat, mengalir, dan bikin penonton betah sampai akhir.\n"
        f"Ide dari user: {topic}\n"
        f"Buat naskah {scene_count} adegan yang benar-benar membahas topik '{topic}' secara spesifik, menarik, dan menyentuh inti pesannya.\n"
        f"Jenis cerita ({preset_key}): {preset_info['rule']}\n"
        f"Latar bawaan: {preset_info['setting']}\n"
        f"Gaya visual ({style_key}): {style_desc}\n"
        f"Karakter: {char_lock_desc}\n\n"
        "ATURAN:\n"
        "1. Bahasa Indonesia lisan yang luwes dan hidup seperti bercerita ke teman—hindari kalimat kaku atau template klise.\n"
        "2. Setiap adegan harus punya isi spesifik tentang topik dan menggerakkan cerita menuju pesan utama.\n"
        "3. Tiap 'vo' sekitar 25-40 kata agar durasi nyaman dan jelas.\n"
        "4. Tiap 'visual' dalam bahasa Inggris menggambarkan adegan spesifik yang berbeda tiap scene, tanpa teks di gambar.\n\n"
        "Balas HANYA JSON valid:\n"
        '{"character_profile":"...","scenes":[{"vo":"...","visual":"...","shot":"medium","mood":"hook"}]}'
    )

    last_err = None
    for model_name in GEMINI_TEXT_MODELS:
        try:
            parsed = _call_gemini_text(model_name, prompt, api_key)
            raw_scenes = parsed.get("scenes") or []
            if not raw_scenes:
                raise ValueError("Daftar scenes kosong")

            created_profile = str(parsed.get("character_profile") or "").strip()
            active_bible = dict(char_bible)
            if created_profile and char_bible["key"] != "tanpa_karakter":
                active_bible["visual_lock"] = f"{created_profile}, {char_bible['visual_lock']}"

            scenes = []
            for idx, item in enumerate(raw_scenes[:scene_count]):
                fb = fallback[idx]
                vo = str(item.get("vo") or "").strip()
                if len(vo.split()) < 8:
                    vo = fb["vo"]
                vis = str(item.get("visual") or "").strip()
                full_vis = (
                    f"{style_desc}, {active_bible['visual_lock']}, {vis}, no text, no watermark"
                    if vis
                    else fb["visual"]
                )
                shot = str(item.get("shot") or SHOTS[idx % len(SHOTS)]).strip().lower()
                if shot not in ("wide", "medium", "close", "over", "extreme"):
                    shot = SHOTS[idx % len(SHOTS)]
                mood = str(item.get("mood") or MOODS[idx % len(MOODS)]).strip().lower()
                if mood not in ("hook", "penasaran", "jelas", "tegang", "lucu", "hangat", "punch"):
                    mood = MOODS[idx % len(MOODS)]
                sub_vis = _build_sub_visuals(topic, preset_info, active_bible["visual_lock"], style_desc, idx + 1, vo, full_vis)
                scenes.append({"vo": vo, "visual": full_vis, "sub_visuals": sub_vis, "shot": shot, "mood": mood})

            while len(scenes) < scene_count:
                scenes.append(fallback[len(scenes)])

            return scenes, active_bible, model_name, None
        except Exception as err:
            last_err = read_err(err)

    return fallback, char_bible, "fallback-story", last_err


def _audio_to_wav(src_audio, dst_wav):
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(src_audio),
            "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le",
            str(dst_wav),
        ],
        check=True,
    )


def _animate_shot_still(img_path, dur, w, h, fps, motion_key, shot_idx, out_mp4):
    frames = max(12, int(round(dur * fps)))
    if motion_key == "halus":
        z_expr = SHOT_MOTIONS[shot_idx % len(SHOT_MOTIONS)].format(frames=max(1, frames))
    else:
        base_z, _ = MOTIONS.get(motion_key, MOTIONS["halus"])
        z_expr = base_z
    vf = (
        f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,"
        f"crop={w * 2}:{h * 2},"
        f"zoompan=z='{z_expr}':d={frames}:s={w}x{h}:fps={fps},"
        "setsar=1,format=yuv420p"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(img_path),
            "-t", f"{dur:.3f}", "-vf", vf,
            "-c:v", "libx264", "-movflags", "+faststart", str(out_mp4),
        ],
        check=True,
    )


def _concat_subclips(sub_clips, out_mp4):
    if len(sub_clips) == 1:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(sub_clips[0]), "-c", "copy", str(out_mp4)], check=True)
        return
    list_txt = out_mp4.with_suffix(".txt")
    list_txt.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in sub_clips), encoding="utf-8")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4)],
        check=True,
    )


def main():
    video_format = os.getenv("VIDEO_FORMAT", "semua").strip() or "semua"
    episode_tag = os.getenv("EPISODE_TAG", "EP01").strip() or "EP01"
    preset_key = os.getenv("PRESET", "fakta_unik").strip() or "fakta_unik"
    style_key = os.getenv("VISUAL_STYLE", "animasi_3d").strip() or "animasi_3d"
    char_choice = os.getenv("CHARACTER_TYPE", "auto").strip() or "auto"
    motion_key = os.getenv("MOTION_STYLE", "halus").strip() or "halus"
    voice_choice = os.getenv("TTS_VOICE", "auto").strip() or "auto"
    scene_count = max(1, min(60, int(os.getenv("SCENE_COUNT", "10") or "10")))
    topic = os.getenv("TOPIC", "Kenapa lampu minimarket tetap terang tengah malam").strip() or "Kenapa lampu minimarket tetap terang tengah malam"
    char_lock = os.getenv("CHAR_LOCK", "").strip()
    ratio = os.getenv("RATIO", "9:16").strip() or "9:16"
    use_ai_images = _env_bool("USE_AI_IMAGES", True)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()

    if preset_key not in PRESETS:
        preset_key = "fakta_unik"
    if style_key not in VISUAL_STYLES:
        style_key = "animasi_3d"

    char_key = resolve_character(char_choice, preset_key, topic)
    char_bible = _build_character_bible(char_key, preset_key, topic, char_lock, style_key)

    if voice_choice in VOICES:
        voice_key = voice_choice
    else:
        voice_key = char_bible["voice_default"]
    voice_spec = VOICES.get(voice_key, VOICES["ardi_santai"])

    w, h = _ratio_dims(ratio)
    fps = 24
    shots_per_scene = 4
    base = Path("output/autopilot")
    work = base / "work"
    base.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    scenes, char_bible, script_source, last_text_err = _generate_scenes(
        topic, preset_key, char_bible, style_key, scene_count, api_key
    )
    (base / "character-bible.json").write_text(
        json.dumps(char_bible, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    clips = []
    wav_parts = []
    clip_durs = []
    image_sources = []
    prompt_lines = []
    tts_engines = set()
    last_image_err = None
    has_rig = find_character_rig(char_key) is not None
    img_url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_IMG_MODEL}:generateContent"

    for idx, sc in enumerate(scenes, 1):
        sub_visuals = sc.get("sub_visuals") or [sc["visual"]]
        for s_i, sv in enumerate(sub_visuals, 1):
            prompt_lines.append(f"[Scene {idx:02d} | Shot {s_i}/{len(sub_visuals)} | {sc['shot']} | {sc['mood']}] {sv}")

        raw_audio, engine_used = synthesize_voice(sc["vo"], voice_key, voice_spec, work, idx, sc["mood"])
        tts_engines.add(engine_used)
        part_wav = work / f"part-{idx:02d}.wav"
        _audio_to_wav(raw_audio, part_wav)
        wav_parts.append(part_wav)

        voice_dur = float(probe_json(part_wav)["format"]["duration"])
        cdur = max(4.8, voice_dur + 0.75)
        clip_durs.append(cdur)

        clip_path = work / f"clip-{idx:02d}.mp4"
        still_path = base / f"scene-{idx:02d}.png"
        local_clip = find_scene_clip(idx)
        local_img = find_scene_image(idx)

        if local_clip:
            prepare_clip(local_clip, cdur, w, h, fps, clip_path)
            image_sources.append(f"local-clip:{local_clip.name}")
        elif local_img:
            prepare_image(local_img, w, h, still_path)
            _animate_shot_still(still_path, cdur, w, h, fps, motion_key, idx, clip_path)
            image_sources.append(f"local-image:{local_img.name}")
        else:
            sub_clips = []
            sub_dur = cdur / shots_per_scene
            scene_srcs = []
            for s_i in range(shots_per_scene):
                s_vis = sub_visuals[s_i % len(sub_visuals)]
                s_still = work / f"scene-{idx:02d}-s{s_i + 1}.png"
                s_clip = work / f"sub-{idx:02d}-s{s_i + 1}.mp4"
                try:
                    src_used = generate_ai_image(img_url, s_vis, ratio, api_key if use_ai_images else "", w, h, s_still)
                    _animate_shot_still(s_still, sub_dur, w, h, fps, motion_key, idx + s_i, s_clip)
                    scene_srcs.append(src_used)
                except Exception as err:
                    last_image_err = read_err(err)
                    s_wav = work / f"subwav-{idx:02d}-s{s_i + 1}.wav"
                    subprocess.run(
                        ["ffmpeg", "-y", "-v", "error", "-i", str(part_wav), "-ss", f"{s_i * sub_dur:.3f}", "-t", f"{sub_dur:.3f}", str(s_wav)],
                        check=True,
                    )
                    render_actor_clip(
                        preset_key, style_key, char_key, idx, sub_dur, w, h, fps,
                        s_wav, s_clip, sc["shot"], sc["mood"], sc["vo"]
                    )
                    scene_srcs.append("stage-rig" if has_rig else "stage-svg")
                sub_clips.append(s_clip)

            if (work / f"scene-{idx:02d}-s1.png").exists():
                still_path.write_bytes((work / f"scene-{idx:02d}-s1.png").read_bytes())

            _concat_subclips(sub_clips, clip_path)
            image_sources.append("+".join(dict.fromkeys(scene_srcs)))

        clips.append(clip_path)

    ctx = {
        "topic": topic,
        "episode_tag": episode_tag,
        "video_format": video_format,
        "scenes": scenes,
        "recipe": {
            "preset": preset_key,
            "visual_style": style_key,
            "character": char_key,
            "motion_style": motion_key,
            "tts_voice": voice_key,
            "aspect_ratio": ratio,
            "scene_count": len(scenes),
            "shots_per_scene": shots_per_scene,
        },
        "gemini_key_present": bool(api_key),
        "use_ai_images": use_ai_images,
        "script_source": script_source,
        "tts_engines": tts_engines,
        "last_text_err": last_text_err,
        "last_image_err": last_image_err,
    }

    mux_and_qc(base, clips, wav_parts, prompt_lines, image_sources, clip_durs, ctx)
    print(f"Selesai merender {base / 'final.mp4'}")


if __name__ == "__main__":
    main()
