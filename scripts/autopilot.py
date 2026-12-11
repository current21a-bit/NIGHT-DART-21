import json
import os
import re
import subprocess
import time
from pathlib import Path
from autopilot_assets import find_scene_clip, find_scene_image, prepare_clip, prepare_image
from autopilot_config import CHARACTERS, MOTIONS, PRESETS, VISUAL_STYLES, VOICES, resolve_character
from autopilot_media import generate_ai_image, post_json, probe_json, synthesize_voice
from autopilot_render import mux_and_qc
from autopilot_stage import render_actor_clip

clean = lambda s, n: re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,!?()&'=:_-]", "", str(s))).strip()[:n]
pick = lambda k, m, d: os.environ.get(k, d).strip().lower() if os.environ.get(k, d).strip().lower() in m else d

preset_key = pick("PRESET", PRESETS, "fakta_unik")
style_key = pick("VISUAL_STYLE", VISUAL_STYLES, "diorama_3d")
motion_key = pick("MOTION_STYLE", MOTIONS, "halus")
video_format = pick("VIDEO_FORMAT", {"animatic", "episodik", "semua"}, "semua")
episode_tag = clean(os.environ.get("EPISODE_TAG", ""), 24) or "EP01"
topic = clean(os.environ.get("TOPIC", ""), 120) or "Kenapa lampu minimarket tetap terang tengah malam"
short_topic = topic[:56].rstrip(" .,!?")
char_key = resolve_character(os.environ.get("CHARACTER_TYPE", "auto").strip().lower(), preset_key, topic)
raw_voice = os.environ.get("TTS_VOICE", "auto").strip().lower()
voice_key = raw_voice if raw_voice in VOICES else CHARACTERS[char_key]["voice"]
setting_lock = PRESETS[preset_key]["setting"]
style_bible = ", ".join(x for x in [VISUAL_STYLES[style_key], setting_lock, CHARACTERS[char_key]["desc"], clean(os.environ.get("CHAR_LOCK", ""), 200), "no text"] if x)

ratio = os.environ.get("RATIO", "9:16")
scene_count = max(4, min(8, int(os.environ.get("SCENE_COUNT", "6"))))
use_ai_images = os.environ.get("USE_AI_IMAGES", "false").lower() == "true"
api_key = os.environ.get("GEMINI_API_KEY", "").strip()
W, H = (720, 1280) if ratio == "9:16" else (1280, 720)
FPS = 24
API_HOST = ".".join(("generativelanguage", "googleapis", "com"))
API_BASE = f"https://{API_HOST}/v1beta/models"
TEXT_MODEL = clean(os.environ.get("TEXT_MODEL", ""), 80) or "gemini-3.5-flash-lite"
IMAGE_MODEL = clean(os.environ.get("IMAGE_MODEL", ""), 80) or "gemini-2.5-flash-image"
BANNED_OPENERS = ("pernah kepikiran", "tahukah kamu", "di balik itu")
SHOT_CYCLE = ("wide establishing", "medium", "close-up", "over-the-shoulder", "extreme close-up", "medium two-beat", "close-up", "wide pull-back")

scenes = [
    {"vo": f"{short_topic} bukan kebetulan, ada hitungannya.", "visual": f"establishing shot about {short_topic}", "shot": SHOT_CYCLE[0], "mood": "hook"},
    {"vo": "Banyak orang kira ini cuma soal gaya.", "visual": "medium shot showing hidden detail", "shot": SHOT_CYCLE[1], "mood": "penasaran"},
    {"vo": "Padahal keputusan kecil ini menekan risiko harian.", "visual": "close-up highlighting contrast and lighting", "shot": SHOT_CYCLE[2], "mood": "jelas"},
    {"vo": "Begitu polanya kebaca, alasannya terasa masuk akal.", "visual": "over-the-shoulder view revealing cause and effect", "shot": SHOT_CYCLE[3], "mood": "jelas"},
    {"vo": "Contohnya terlihat jelas saat jam sepi datang.", "visual": "side angle showing quiet routine", "shot": SHOT_CYCLE[4], "mood": "hangat"},
    {"vo": "Dari jauh pun sinyalnya langsung kebaca.", "visual": "wide frame with strong warm-cool color contrast", "shot": SHOT_CYCLE[5], "mood": "tegang"},
    {"vo": "Yang mahal bukan alatnya, tapi salah tebak.", "visual": "tight detail shot of everyday props", "shot": SHOT_CYCLE[6], "mood": "lucu"},
    {"vo": "Jadi yang terlihat boros sering justru penghemat.", "visual": "warm pull-back ending shot", "shot": SHOT_CYCLE[7], "mood": "punch"},
][:scene_count]
script_source, last_text_err = "local_procedural_fallback", (None if api_key else "GEMINI_API_KEY kosong")

if api_key:
    try:
        shot_plan = ", ".join(f"adegan {n}={SHOT_CYCLE[(n - 1) % len(SHOT_CYCLE)]}" for n in range(1, scene_count + 1))
        format_rules = []
        if video_format in ("animatic", "semua"):
            format_rules.append(f"Wajib ikuti jarak kamera ini: {shot_plan}.")
        if video_format in ("episodik", "semua"):
            format_rules.append(f"Ini seri episodik {episode_tag}; jaga dunia & karakter konsisten, dan adegan terakhir sisakan pancingan halus ke episode berikutnya.")
        prompt = (
            f"Buat JSON array tepat {scene_count} objek untuk video vertikal '{preset_key}' tentang: {topic}. "
            f"Alur: {PRESETS[preset_key]['rule']} Latar: {setting_lock}. Karakter: {char_key}. "
            f"{' '.join(format_rules)} "
            f"Adegan 1 wajib klaim atau kontras tajam; dilarang buka dengan 'pernah kepikiran' atau 'tahukah kamu'. "
            f"Adegan 2 patahkan anggapan umum. Adegan tengah jelaskan mekanisme dan 1 contoh konkret. "
            f"Key wajib: 'vo' (bahasa Indonesia lisan, pakai koma/titik/'...' untuk jeda napas, tanpa emoji), "
            f"'visual' (bahasa Inggris, 1 adegan konkret, tanpa teks), "
            f"'shot' (jarak kamera), dan 'mood' (hook, penasaran, jelas, tegang, lucu, hangat, punch). Balas JSON murni."
        )
        payload = post_json(
            f"{API_BASE}/{TEXT_MODEL}:generateContent",
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 1500},
            },
            api_key,
            40,
        )
        raw = re.sub(r"^```(?:json)?|```$", "", payload["candidates"][0]["content"]["parts"][0]["text"].strip(), flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == scene_count:
            cand = [
                {
                    "vo": clean(x.get("vo", ""), 240),
                    "visual": clean(x.get("visual", ""), 280),
                    "shot": clean(x.get("shot", SHOT_CYCLE[idx % len(SHOT_CYCLE)]), 40),
                    "mood": clean(x.get("mood", "jelas"), 20).lower(),
                }
                for idx, x in enumerate(parsed)
            ]
            if all(c["vo"] and c["visual"] for c in cand) and not cand[0]["vo"].lower().startswith(BANNED_OPENERS):
                scenes, script_source, last_text_err = cand, TEXT_MODEL, None
    except Exception as err:
        last_text_err = str(err)[:220]

base = Path("output/autopilot")
base.mkdir(parents=True, exist_ok=True)
clips, voices, prompt_lines, image_sources, clip_durs = [], [], [], [], []
tts_engines, xfade, last_image_err, ai_quota_dead = set(), 0.25, None, False

for i, sc in enumerate(scenes, 1):
    default_mood = "hook" if i == 1 else ("punch" if i == len(scenes) else "jelas")
    raw_audio, engine_used = synthesize_voice(sc["vo"], voice_key, VOICES[voice_key], base, i, sc.get("mood") or default_mood)
    tts_engines.add(engine_used)
    breath = 0.20 if i == 1 else (0.45 if i == len(scenes) else 0.55)
    step_dur = round(max(1.4, float(probe_json(raw_audio)["format"]["duration"]) + breath), 2)
    clip_dur = round(step_dur + (xfade if i < len(scenes) else 0.0), 2)
    clip_durs.append(clip_dur)

    pad_w = base / f"v-{i:02d}.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw_audio), "-af", f"apad=whole_dur={step_dur:.3f}", "-t", f"{step_dur:.3f}", "-ar", "44100", "-ac", "1", str(pad_w)], check=True)
    voices.append(pad_w)

    still = base / f"scene-{i:02d}.png"
    clip = base / f"scene-{i:02d}.mp4"
    local_clip = find_scene_clip(i)
    local_img = find_scene_image(i)
    use_still = False

    if local_clip:
        prepare_clip(local_clip, clip_dur, W, H, FPS, clip)
        image_sources.append(f"local_clip:{local_clip.name}")
    elif local_img:
        prepare_image(local_img, W, H, still)
        image_sources.append(f"local_asset:{local_img.name}")
        use_still = True
    elif use_ai_images and api_key and not ai_quota_dead:
        try:
            img_prompt = f"{style_bible}. {sc['visual']}, {sc.get('shot', 'medium')} shot. No text, no letters, no watermark."
            generate_ai_image(f"{API_BASE}/{IMAGE_MODEL}:generateContent", img_prompt, ratio, api_key, W, H, still)
            image_sources.append(IMAGE_MODEL)
            use_still = True
            if i < len(scenes):
                time.sleep(8)
        except Exception as err:
            last_image_err = str(err)[:220]
            ai_quota_dead = ai_quota_dead or ("PerDay" in last_image_err or "limit: 0" in last_image_err)

    if use_still:
        total_f = max(24, int(round(clip_dur * FPS)))
        zoom_expr = MOTIONS[motion_key][0] if i % 2 else MOTIONS[motion_key][1]
        x_expr = (f"(iw-iw/zoom)*on/{total_f}" if i % 2 else f"(iw-iw/zoom)*(1-on/{total_f})") if motion_key == "geser_sinematik" else "iw/2-(iw/zoom/2)"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(still), "-vf", f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},zoompan=z='{zoom_expr}':x='{x_expr}':y='ih/2-(ih/zoom/2)':d={total_f}:s={W}x{H}:fps={FPS},format=yuv420p", "-t", f"{clip_dur:.3f}", "-c:v", "libx264", "-movflags", "+faststart", str(clip)], check=True)
    elif not local_clip:
        render_actor_clip(preset_key, style_key, char_key, i, clip_dur, W, H, FPS, pad_w, clip)
        image_sources.append(f"actor:{style_key}:{char_key}")

    prompt_lines.append(f"SCENE {i:02d}\nSHOT: {sc.get('shot', 'medium')}\nMOOD: {sc.get('mood') or default_mood}\nVO: {sc['vo']}\nPROMPT: {sc['visual']}\nSOURCE: {image_sources[-1]}\n")
    clips.append(clip)

mux_and_qc(base, clips, voices, prompt_lines, image_sources, clip_durs, {
    "recipe": {"preset": preset_key, "setting": setting_lock, "visual_style": style_key, "character": char_key, "motion": motion_key, "voice": voice_key},
    "video_format": video_format,
    "episode_tag": episode_tag,
    "topic": topic,
    "scenes": scenes,
    "gemini_key_present": bool(api_key),
    "use_ai_images": use_ai_images,
    "script_source": script_source,
"tts_engines": tts_engines,
"last_text_err": last_text_err,
"last_image_err": last_image_err,
})
