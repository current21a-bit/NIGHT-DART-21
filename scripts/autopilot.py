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
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.0-flash-lite",
]
GEMINI_IMG_MODEL = "gemini-2.5-flash-image"

SHOTS = ["wide", "medium", "close", "over", "medium", "close", "wide", "over", "close", "medium", "wide", "close"]
MOODS = ["hook", "penasaran", "jelas", "hangat", "tegang", "jelas", "lucu", "hangat", "penasaran", "jelas", "hangat", "punch"]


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
    base_char = CHARACTERS.get(char_key, CHARACTERS["tanpa_karakter"])
    style_desc = VISUAL_STYLES.get(style_key, VISUAL_STYLES["animasi_3d"])
    lock_note = f", {char_lock}" if char_lock else ""
    auto_trait = (
        f"consistent character design for '{char_key}', expressive face, natural posture, "
        f"adapted to story '{topic}' ({preset_key}), {style_desc}{lock_note}"
    )
    return {
        "key": char_key,
        "voice_default": base_char["voice"],
        "visual_lock": f"{base_char['desc']}, {auto_trait}",
    }


def _fallback_scenes(topic, preset_key, char_bible, style_key, scene_count):
    preset_info = PRESETS.get(preset_key, PRESETS["fakta_unik"])
    style_desc = VISUAL_STYLES.get(style_key, VISUAL_STYLES["animasi_3d"])
    char_lock_desc = char_bible["visual_lock"]
    core = _clean_topic_phrase(topic)

    base_beats = [
        ("hook", f"Di tengah aktivitas sehari-hari, {core} sering memunculkan tanda tanya yang jarang kita gali sampai tuntas. Padahal kalau ditelusuri, ada inti cerita yang sangat dekat dengan pengalaman kita."),
        ("penasaran", f"Secara perlahan, kita mulai melihat bahwa {core} tidak berdiri sendiri. Ada latar belakang, kebiasaan, dan faktor nyata yang saling terhubung di baliknya."),
        ("jelas", f"Bagian terpentingnya terletak pada fungsi dan dampak langsungnya. Hal ini menentukan bagaimana orang bereaksi dan mengambil keputusan di situasi tersebut."),
        ("hangat", f"Bayangkan suasana nyata ketika seseorang mengalaminya secara langsung. Detail kecil di sekitar sering memberi petunjuk yang jauh lebih jelas daripada sekadar teori."),
        ("tegang", f"Tantangannya muncul ketika muncul salah paham atau tekanan keadaan. Di titik inilah ketelitian dan pemahaman yang benar sangat diuji."),
        ("jelas", f"Jika kita membandingkan sudut pandang yang keliru dengan fakta yang lebih masuk akal, perbedaannya langsung terlihat jelas."),
        ("lucu", f"Menariknya, dalam keseharian ada saja momen tak terduga yang bikin kita senyum tipis karena hal yang tadinya dikira rumit ternyata punya logika sederhana."),
        ("hangat", f"Seiring cerita berjalan, karakter dan keadaan di sekitarnya memberi pelajaran praktis yang bisa langsung kita rasakan manfaatnya."),
        ("penasaran", f"Kalau ditarik ke situasi yang lebih luas, pola seperti ini juga sering berulang dalam berbagai kisah dan keputusan hidup sehari-hari."),
        ("jelas", f"Inti yang perlu dipegang adalah memahami sebab utamanya sebelum buru-buru menyimpulkan sesuatu."),
        ("hangat", f"Pesan akhirnya mengajak kita untuk lebih peka, bijak, dan melihat persoalan dengan kepala dingin."),
        ("punch", f"Pada akhirnya, kisah tentang {core} mengingatkan kita bahwa makna terbesarnya selalu kembali pada pelajaran yang bisa kita bawa pulang."),
    ]

    scenes = []
    for i in range(scene_count):
        mood, vo = base_beats[i % len(base_beats)]
        shot = SHOTS[i % len(SHOTS)]
        visual = (
            f"realistic everyday scene inspired by {style_desc}, {preset_info['setting']}, "
            f"{char_lock_desc}, scene {i + 1} focusing on core message of '{topic}', "
            f"{mood} mood, natural lighting, no text, no watermark"
        )
        scenes.append({"vo": vo, "visual": visual, "shot": shot, "mood": mood})
    return scenes


def _call_gemini_text(model_name, prompt, api_key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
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
        return fallback, char_bible, "fallback-structured", None

    prompt = (
        f"Kamu adalah penulis naskah, kreator karakter, dan sutradara konten, cerita, serta film berbahasa Indonesia.\n"
        f"User hanya memberikan ide: {topic}\n"
        f"Susun {scene_count} adegan yang mengalir utuh, tetap fokus pada inti & pesan utama, menarik ditonton, serta terasa hidup dan relatable dengan dunia nyata.\n"
        f"Jenis cerita ({preset_key}): {preset_info['rule']}\n"
        f"Latar bawaan: {preset_info['setting']}\n"
        f"Gaya visual ({style_key}): {style_desc}\n"
        f"Profil karakter awal: {char_lock_desc}\n\n"
        "ATURAN UTAMA:\n"
        "1. Buat profil 'character_profile' yang konsisten (penampilan, kepribadian, peran dalam cerita) agar karakter terasa hidup dan konsisten di seluruh adegan.\n"
        "2. Setiap adegan harus menggerakkan cerita/pesan maju ke inti—jangan berputar-putar atau mengulang kalimat judul mentah.\n"
        "3. Tiap 'vo' berisi narasi bahasa Indonesia yang natural, mengalir, dan bermakna (sekitar 28-45 kata per adegan) agar durasi leluasa dan pesan tersampaikan penuh.\n"
        "4. Tiap 'visual' ditulis dalam bahasa Inggris dengan detail adegan dunia nyata yang kuat, ekspresi & gestur natural, pencahayaan sesuai mood, tanpa teks di gambar.\n\n"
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
            if created_profile:
                active_bible["visual_lock"] = f"{created_profile}, {char_bible['visual_lock']}"

            scenes = []
            for idx, item in enumerate(raw_scenes[:scene_count]):
                fb = fallback[idx]
                vo = str(item.get("vo") or "").strip()
                if len(vo.split()) < 8:
                    vo = fb["vo"]
                vis = str(item.get("visual") or "").strip()
                full_vis = (
                    f"realistic everyday scene, {style_desc}, {active_bible['visual_lock']}, {vis}, no text, no watermark"
                    if vis
                    else fb["visual"]
                )
                shot = str(item.get("shot") or SHOTS[idx % len(SHOTS)]).strip().lower()
                if shot not in ("wide", "medium", "close", "over", "extreme"):
                    shot = SHOTS[idx % len(SHOTS)]
                mood = str(item.get("mood") or MOODS[idx % len(MOODS)]).strip().lower()
                if mood not in ("hook", "penasaran", "jelas", "tegang", "lucu", "hangat", "punch"):
                    mood = MOODS[idx % len(MOODS)]
                scenes.append({"vo": vo, "visual": full_vis, "shot": shot, "mood": mood})

            while len(scenes) < scene_count:
                scenes.append(fallback[len(scenes)])

            return scenes, active_bible, model_name, None
        except Exception as err:
            last_err = read_err(err)

    return fallback, char_bible, "fallback-structured", last_err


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


def _animate_still(img_path, dur, w, h, fps, motion_key, out_mp4):
    z_expr, _ = MOTIONS.get(motion_key, MOTIONS["halus"])
    frames = max(12, int(round(dur * fps)))
    vf = (
        f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,"
        f"crop={w * 2}:{h * 2},"
        f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps},"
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


def main():
    video_format = os.getenv("VIDEO_FORMAT", "semua").strip() or "semua"
    episode_tag = os.getenv("EPISODE_TAG", "EP01").strip() or "EP01"
    preset_key = os.getenv("PRESET", "fakta_unik").strip() or "fakta_unik"
    style_key = os.getenv("VISUAL_STYLE", "animasi_3d").strip() or "animasi_3d"
    char_choice = os.getenv("CHARACTER_TYPE", "auto").strip() or "auto"
    motion_key = os.getenv("MOTION_STYLE", "halus").strip() or "halus"
    voice_choice = os.getenv("TTS_VOICE", "auto").strip() or "auto"
    # Tidak dibatasi angka kecil; izinkan adegan panjang hingga 60 adegan untuk cerita/film panjang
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
        prompt_lines.append(f"[Scene {idx:02d} | {sc['shot']} | {sc['mood']}] {sc['visual']}")

        raw_audio, engine_used = synthesize_voice(sc["vo"], voice_key, voice_spec, work, idx, sc["mood"])
        tts_engines.add(engine_used)
        part_wav = work / f"part-{idx:02d}.wav"
        _audio_to_wav(raw_audio, part_wav)
        wav_parts.append(part_wav)

        voice_dur = float(probe_json(part_wav)["format"]["duration"])
        cdur = max(3.2, voice_dur + 0.65)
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
            _animate_still(still_path, cdur, w, h, fps, motion_key, clip_path)
            image_sources.append(f"local-image:{local_img.name}")
        elif use_ai_images and api_key:
            try:
                generate_ai_image(img_url, sc["visual"], ratio, api_key, w, h, still_path)
                _animate_still(still_path, cdur, w, h, fps, motion_key, clip_path)
                image_sources.append("gemini-image")
            except Exception as err:
                last_image_err = read_err(err)
                render_actor_clip(
                    preset_key, style_key, char_key, idx, cdur, w, h, fps,
                    part_wav, clip_path, sc["shot"], sc["mood"], sc["vo"]
                )
                image_sources.append("stage-rig" if has_rig else "stage-svg")
        else:
            render_actor_clip(
                preset_key, style_key, char_key, idx, cdur, w, h, fps,
                part_wav, clip_path, sc["shot"], sc["mood"], sc["vo"]
            )
            image_sources.append("stage-rig" if has_rig else "stage-svg")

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
