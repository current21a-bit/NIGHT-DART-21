import json
import os
import re
import subprocess
import time
from pathlib import Path
from PIL import Image
from autopilot_config import CHARACTERS, MOTIONS, PRESETS, VISUAL_STYLES, VOICES, resolve_character
from autopilot_media import fit_canvas, fmt_srt, generate_ai_image, make_card, post_json, probe_json, synthesize_voice
from autopilot_render import mux_and_qc

clean = lambda s, n: re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,!?()&'=:_-]", "", str(s))).strip()[:n]
pick = lambda k, m, d: os.environ.get(k, d).strip().lower() if os.environ.get(k, d).strip().lower() in m else d

preset_key = pick("PRESET", PRESETS, "fakta_unik")
style_key = pick("VISUAL_STYLE", VISUAL_STYLES, "diorama_3d")
motion_key = pick("MOTION_STYLE", MOTIONS, "halus")
topic = clean(os.environ.get("TOPIC", ""), 120) or "Kenapa lampu minimarket tetap terang tengah malam"
short_topic = topic[:56].rstrip(" .,!?")
char_key = resolve_character(os.environ.get("CHARACTER_TYPE", "auto").strip().lower(), preset_key, topic)
raw_voice = os.environ.get("TTS_VOICE", "auto").strip().lower()
voice_key = raw_voice if raw_voice in VOICES else CHARACTERS[char_key]["voice"]
setting_lock = PRESETS[preset_key]["setting"]
style_bible = ", ".join(x for x in [VISUAL_STYLES[style_key], setting_lock, CHARACTERS[char_key]["desc"], clean(os.environ.get("CHAR_LOCK", ""), 200), "no text"] if x)

ratio = os.environ.get("RATIO", "9:16")
min_sec = max(3, min(8, int(os.environ.get("SEC", "5"))))
scene_count = max(4, min(8, int(os.environ.get("SCENE_COUNT", "6"))))
use_ai_images = os.environ.get("USE_AI_IMAGES", "false").lower() == "true"
api_key = os.environ.get("GEMINI_API_KEY", "").strip()
W, H = (720, 1280) if ratio == "9:16" else (1280, 720)
FPS = 24
API_HOST = ".".join(("generativelanguage", "googleapis", "com"))
API_BASE = f"https://{API_HOST}/v1beta/models"
TEXT_MODEL = clean(os.environ.get("TEXT_MODEL", ""), 80) or "gemini-3.5-flash-lite"
IMAGE_MODEL = clean(os.environ.get("IMAGE_MODEL", ""), 80) or "gemini-2.5-flash-image"

scenes = [
    {"vo": f"Pernah kepikiran soal {short_topic}?", "visual": f"establishing shot about {short_topic}"},
    {"vo": "Sekilas sepele, padahal ada hitungannya.", "visual": "medium shot showing hidden detail"},
    {"vo": "Bagian kecil ini sering kelewat mata.", "visual": "close-up highlighting contrast and lighting"},
    {"vo": "Begitu polanya kebaca, rasanya masuk akal.", "visual": "over-the-shoulder view revealing cause and effect"},
    {"vo": "Yang bikin beda justru kebiasaan di baliknya.", "visual": "side angle showing quiet routine"},
    {"vo": "Dari jauh pun sinyalnya langsung kebaca.", "visual": "wide frame with strong warm-cool color contrast"},
    {"vo": "Bukan kebetulan, tapi keputusan praktis.", "visual": "tight detail shot of everyday props"},
    {"vo": "Coba perhatiin lagi pas lewat nanti.", "visual": "warm pull-back ending shot"},
][:scene_count]
script_source, last_text_err = "local_procedural_fallback", (None if api_key else "GEMINI_API_KEY kosong")

if api_key:
    try:
        prompt = (
            f"Buat JSON array tepat {scene_count} objek untuk video vertikal '{preset_key}' tentang: {topic}. "
            f"Alur: {PRESETS[preset_key]['rule']} Latar: {setting_lock}. Karakter: {char_key}. "
            f"Wajib langsung jawab intinya sejak adegan 2 dengan alasan konkret, bukan basa-basi. "
            f"Adegan terakhir wajib kasih kesimpulan tegas. "
            f"Key wajib: 'vo' (bahasa Indonesia lisan 14-20 kata, tanpa emoji) dan 'visual' (bahasa Inggris, 1 adegan konkret, tanpa teks). Balas JSON murni."
        )
        payload = post_json(
            f"{API_BASE}/{TEXT_MODEL}:generateContent",
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "responseMimeType": "application/json",
                    "maxOutputTokens": 1200,
                },
            },
            api_key,
            40,
        )
        raw = re.sub(r"^```(?:json)?|```$", "", payload["candidates"][0]["content"]["parts"][0]["text"].strip(), flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == scene_count:
            cand = [{"vo": clean(x.get("vo", ""), 200), "visual": clean(x.get("visual", ""), 280)} for x in parsed]
            if all(c["vo"] and c["visual"] for c in cand):
                scenes, script_source, last_text_err = cand, TEXT_MODEL, None
    except Exception as err:
        last_text_err = str(err)[:220]

base, local_assets = Path("output/autopilot"), Path("assets/scenes")
base.mkdir(parents=True, exist_ok=True)
clips, voices, srt_lines, prompt_lines, image_sources, clip_durs = [], [], [], [], [], []
tts_engines, xfade, cursor, last_image_err, ai_quota_dead = set(), 0.25, 0.0, None, False

for i, sc in enumerate(scenes, 1):
    still, manual_file = base / f"scene-{i:02d}.png", local_assets / f"scene-{i:02d}.png"
    if manual_file.exists():
        with Image.open(manual_file) as img:
            fit_canvas(img, W, H).save(still)
        image_sources.append("local_asset")
    elif use_ai_images and api_key and not ai_quota_dead:
        try:
            img_prompt = f"{style_bible}. {sc['visual']}. No text, no letters, no watermark."
            generate_ai_image(f"{API_BASE}/{IMAGE_MODEL}:generateContent", img_prompt, ratio, api_key, W, H, still)
            image_sources.append(IMAGE_MODEL)
            if i < len(scenes):
                time.sleep(8)
        except Exception as err:
            last_image_err = str(err)[:220]
            ai_quota_dead = ai_quota_dead or ("PerDay" in last_image_err or "limit: 0" in last_image_err)
            make_card(i, scene_count, preset_key.upper(), f"{char_key} · {voice_key}", sc["vo"], W, H, ratio, still)
            image_sources.append("local_card_fallback")
    else:
        make_card(i, scene_count, preset_key.upper(), f"{char_key} · {voice_key}", sc["vo"], W, H, ratio, still)
        image_sources.append("local_card")

    prompt_lines.append(f"SCENE {i:02d}\nVO: {sc['vo']}\nPROMPT: {sc['visual']}\nSOURCE: {image_sources[-1]}\n")
    raw_audio, engine_used = synthesize_voice(sc["vo"], voice_key, VOICES[voice_key], base, i)
    tts_engines.add(engine_used)
    step_dur = round(max(float(min_sec), float(probe_json(raw_audio)["format"]["duration"]) + 0.35), 2)
    clip_dur = round(step_dur + (xfade if i < len(scenes) else 0.0), 2)
    clip_durs.append(clip_dur)

    pad_w = base / f"v-{i:02d}.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw_audio), "-af", f"apad=whole_dur={step_dur:.3f}", "-t", f"{step_dur:.3f}", "-ar", "44100", "-ac", "1", str(pad_w)], check=True)
    voices.append(pad_w)

    clip, total_f = base / f"scene-{i:02d}.mp4", max(24, int(round(clip_dur * FPS)))
    zoom_expr = MOTIONS[motion_key][0] if i % 2 else MOTIONS[motion_key][1]
    x_expr = (f"(iw-iw/zoom)*on/{total_f}" if i % 2 else f"(iw-iw/zoom)*(1-on/{total_f})") if motion_key == "geser_sinematik" else "iw/2-(iw/zoom/2)"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(still), "-vf", f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},zoompan=z='{zoom_expr}':x='{x_expr}':y='ih/2-(ih/zoom/2)':d={total_f}:s={W}x{H}:fps={FPS},format=yuv420p", "-t", f"{clip_dur:.3f}", "-c:v", "libx264", "-movflags", "+faststart", str(clip)], check=True)
    clips.append(clip)
    srt_lines.append(f"{i}\n{fmt_srt(cursor)} --> {fmt_srt(cursor + step_dur)}\n{sc['vo']}\n")
    cursor += step_dur

mux_and_qc(base, clips, voices, srt_lines, prompt_lines, image_sources, clip_durs, {
    "recipe": {"preset": preset_key, "setting": setting_lock, "visual_style": style_key, "character": char_key, "motion": motion_key, "voice": voice_key},
    "topic": topic, "scenes": scenes, "gemini_key_present": bool(api_key), "use_ai_images": use_ai_images,
    "script_source": script_source, "tts_engines": tts_engines, "last_text_err": last_text_err, "last_image_err": last_image_err,
})
