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
    fit_canvas,
    generate_ai_image,
    probe_json,
    read_err,
    synthesize_voice,
)
from autopilot_render import mux_and_qc
from autopilot_stage import render_actor_clip

GEMINI_TEXT_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
GEMINI_IMG_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent"

SHOTS = ["medium", "close", "wide", "over", "close", "extreme", "medium", "wide"]
MOODS = ["hook", "penasaran", "jelas", "tegang", "lucu", "hangat", "punch"]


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
        raise ValueError("Respons Gemini bukan JSON valid")
    return json.loads(cleaned[start : end + 1])


def _fallback_scenes(topic, preset_key, char_key, style_key, char_lock, scene_count):
    preset_info = PRESETS.get(preset_key, PRESETS["fakta_unik"])
    char_desc = CHARACTERS.get(char_key, CHARACTERS["tanpa_karakter"])["desc"]
    style_desc = VISUAL_STYLES.get(style_key, VISUAL_STYLES["animasi_3d"])
    lock_part = f", {char_lock}" if char_lock else ""

    templates = [
        ("hook", f"Pernah kepikiran soal {topic}? Ini sisi yang jarang disadari."),
        ("penasaran", f"Kalau diperhatikan dari dekat, {topic} punya alasan yang cukup masuk akal."),
        ("jelas", f"Dalam kehidupan sehari-hari, hal seperti ini sering muncul tanpa kita sadari."),
        ("tegang", f"Masalahnya, banyak orang keliru menebak penyebab di balik {topic}."),
        ("lucu", f"Padahal penjelasannya sederhana, cuma kadang terdengar agak kocak."),
        ("hangat", f"Begitu tahu polanya, kita bisa melihat situasi ini dengan lebih santai."),
        ("jelas", f"Contoh kecilnya gampang banget ditemui di sekitar kita."),
        ("punch", f"Nah, itulah alasan {topic} selalu bikin kita mikir dua kali."),
    ]
    scenes = []
    for i in range(scene_count):
        mood, vo = templates[i % len(templates)]
        shot = SHOTS[i % len(SHOTS)]
        visual = (
            f"{style_desc}, {preset_info['setting']}, {char_desc}{lock_part}, "
            f"scene {i + 1} about {topic}, {mood} atmosphere, no text"
        )
        scenes.append({"vo": vo, "visual": visual, "shot": shot, "mood": mood})
    return scenes


def _generate_scenes(topic, preset_key, char_key, style_key, char_lock, scene_count, api_key):
    preset_info = PRESETS.get(preset_key, PRESETS["fakta_unik"])
    char_desc = CHARACTERS.get(char_key, CHARACTERS["tanpa_karakter"])["desc"]
    style_desc = VISUAL_STYLES.get(style_key, VISUAL_STYLES["animasi_3d"])
    lock_part = f"\nDetail tambahan karakter/latar: {char_lock}" if char_lock else ""

    if not api_key:
        return _fallback_scenes(topic, preset_key, char_key, style_key, char_lock, scene_count), "fallback-template", None

    prompt = (
        f"Buat naskah video pendek bahasa Indonesia dengan {scene_count} adegan.\n"
        f"Topik: {topic}\n"
        f"Jenis cerita ({preset_key}): {preset_info['rule']}\n"
        f"Latar bawaan: {preset_info['setting']}\n"
        f"Gaya visual ({style_key}): {style_desc}\n"
        f"Karakter ({char_key}): {char_desc}{lock_part}\n\n"
        "Balas HANYA JSON valid dengan format:\n"
        '{"scenes":[{"vo":"narasi singkat natural","visual":"prompt visual bahasa Inggris tanpa teks","shot":"medium","mood":"hook"}]}\n'
        "Aturan:\n"
        "- Adegan 1 wajib hook kuat.\n"
        "- Adegan terakhir wajib punchline atau penutup berkesan.\n"
        "- shot pilih dari: wide, medium, close, over, extreme.\n"
        "- mood pilih dari: hook, penasaran, jelas, tegang, lucu, hangat, punch.\n"
        "- vo natural untuk dibacakan narator, tanpa tanda baca aneh."
    )
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.85, "responseMimeType": "application/json"},
    }
    try:
        data = json.loads(
            urllib.request.urlopen(
                urllib.request.Request(
                    GEMINI_TEXT_URL,
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                ),
                timeout=45,
            ).read().decode("utf-8")
        )
        txt = ""
        for cand in data.get("candidates") or []:
            for part in (cand.get("content") or {}).get("parts") or []:
                if part.get("text"):
                    txt += part["text"]
        parsed = _extract_json(txt)
        raw_scenes = parsed.get("scenes") or []
        if not raw_scenes:
            raise ValueError("Daftar scenes kosong")
        scenes = []
        for idx, item in enumerate(raw_scenes[:scene_count]):
            vo = str(item.get("vo") or "").strip() or _fallback_scenes(topic, preset_key, char_key, style_key, char_lock, scene_count)[idx]["vo"]
            vis = str(item.get("visual") or "").strip()
            full_vis = f"{style_desc}, {char_desc}{lock_part}, {vis}, no text" if vis else _fallback_scenes(topic, preset_key, char_key, style_key, char_lock, scene_count)[idx]["visual"]
            shot = str(item.get("shot") or SHOTS[idx % len(SHOTS)]).strip().lower()
            mood = str(item.get("mood") or MOODS[idx % len(MOODS)]).strip().lower()
            scenes.append({"vo": vo, "visual": full_vis, "shot": shot, "mood": mood})
        while len(scenes) < scene_count:
            scenes.append(_fallback_scenes(topic, preset_key, char_key, style_key, char_lock, scene_count)[len(scenes)])
        return scenes, "gemini-2.5-flash", None
    except Exception as err:
        err_msg = read_err(err)
        return _fallback_scenes(topic, preset_key, char_key, style_key, char_lock, scene_count), "fallback-template", err_msg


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
    scene_count = max(1, min(12, int(os.getenv("SCENE_COUNT", "6") or "6")))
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
    if voice_choice in VOICES:
        voice_key = voice_choice
    else:
        voice_key = CHARACTERS.get(char_key, CHARACTERS["tanpa_karakter"])["voice"]
    voice_spec = VOICES.get(voice_key, VOICES["ardi_santai"])

    w, h = _ratio_dims(ratio)
    fps = 24
    base = Path("output/autopilot")
    work = base / "work"
    base.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    scenes, script_source, last_text_err = _generate_scenes(
        topic, preset_key, char_key, style_key, char_lock, scene_count, api_key
    )

    clips = []
    wav_parts = []
    clip_durs = []
    image_sources = []
    prompt_lines = []
    tts_engines = set()
    last_image_err = None
    has_rig = find_character_rig(char_key) is not None

    for idx, sc in enumerate(scenes, 1):
        prompt_lines.append(f"[Scene {idx:02d} | {sc['shot']} | {sc['mood']}] {sc['visual']}")

        raw_audio, engine_used = synthesize_voice(sc["vo"], voice_key, voice_spec, work, idx, sc["mood"])
        tts_engines.add(engine_used)
        part_wav = work / f"part-{idx:02d}.wav"
        _audio_to_wav(raw_audio, part_wav)
        wav_parts.append(part_wav)

        voice_dur = float(probe_json(part_wav)["format"]["duration"])
        cdur = max(2.2, voice_dur + 0.30)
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
                generate_ai_image(GEMINI_IMG_URL, sc["visual"], ratio, api_key, w, h, still_path)
                _animate_still(still_path, cdur, w, h, fps, motion_key, clip_path)
                image_sources.append("gemini-image")
            except Exception as err:
                last_image_err = read_err(err)
                render_actor_clip(preset_key, style_key, char_key, idx, cdur, w, h, fps, part_wav, clip_path, sc["shot"])
                image_sources.append("stage-rig" if has_rig else "stage-svg")
        else:
            render_actor_clip(preset_key, style_key, char_key, idx, cdur, w, h, fps, part_wav, clip_path, sc["shot"])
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
            "scene_count": scene_count,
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
