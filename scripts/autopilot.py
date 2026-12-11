import asyncio
import base64
import io
import json
import os
import random
import re
import subprocess
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

clean = lambda s, n: re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,!?()&'=:_-]", "", str(s))).strip()[:n]

PRESETS = {
    "fakta_unik": "Buka dengan fakta/pertanyaan mengejutkan, jelaskan sebab tersembunyi, beri contoh visual kontras, tutup dengan pengamatan ringan.",
    "health_talk": "Buka dengan kebiasaan harian, jelaskan dampak umum di tubuh, tunjukkan tanda yang sering lewat, tutup dengan langkah aman tanpa klaim diagnosis.",
    "objek_berbicara": "Sudut pandang orang pertama ('aku') dari benda utama. Mulai dari keluhan lucu, bongkar rahasia kerja, luruskan salah kaprah, tutup dengan celetukan.",
    "cerita_mini": "Mulai dari situasi awal yang akrab, munculkan gangguan kecil, beri titik balik, tutup dengan akhir yang nempel.",
    "edukasi": "Mulai dari masalah nyata, pecah konsep inti dengan bahasa sederhana, beri contoh harian, tutup dengan 1 kalimat pegangan.",
    "komedi": "Bangun setup normal, naikkan ekspektasi, jatuhkan ke realita receh, tutup dengan punchline pendek.",
}

VISUAL_STYLES = {
    "diorama_3d": "stylized 3D miniature diorama, warm rim light, shallow depth of field, crisp silhouette",
    "pixar_clean": "clean 3D animated film look, soft global illumination, rich surface texture, expressive framing",
    "anime_malam": "modern Japanese anime background art, glowing night signage, atmospheric rain reflections",
    "dokumenter_hangat": "editorial cinematic photography look, natural tungsten light, 35mm lens depth",
    "komik_tegas": "bold stylized graphic novel illustration, clean ink lines, high-contrast cel shading",
}

CHARACTERS = {
    "tanpa_karakter": "no recurring main character, focus on environment and key props",
    "maskot_benda": "same cute 3D everyday object mascot with big expressive eyes and tiny limbs in every scene",
    "kurir_kota": "same young Indonesian courier in dark navy jacket and yellow helmet in every scene",
    "penjaga_toko": "same friendly night-shift store clerk in dark apron and rolled sleeves in every scene",
    "dokter_santai": "same friendly presenter in neat casual coat, warm expression, consistent face and hair",
    "pelajar_kepo": "same curious young Indonesian student with glasses and canvas tote bag in every scene",
    "kucing_kampung": "same clever ginger-and-white street cat with a notched ear in every scene",
    "skeleton_lucu": "same stylized cartoon 3D skeleton wearing sneakers and hoodie, playful posture, consistent design",
}

VOICES = {
    "ardi": "id-ID-ArdiNeural",
    "gadis": "id-ID-GadisNeural",
}

MOTIONS = {
    "halus": ("min(zoom+0.0007,1.07)", "if(eq(on,1),1.07,max(zoom-0.0007,1.0))"),
    "dinamis": ("min(zoom+0.0014,1.14)", "if(eq(on,1),1.14,max(zoom-0.0014,1.0))"),
    "punch_zoom": ("if(lte(on,8),1.10,min(zoom+0.0005,1.14))", "if(lte(on,8),1.12,max(zoom-0.0006,1.02))"),
    "geser_sinematik": ("1.10", "1.10"),
}


def pick(env_name, mapping, default):
    val = os.environ.get(env_name, default).strip().lower()
    return val if val in mapping else default


def resolve_character(choice, preset_name, topic_text):
    if choice in CHARACTERS:
        return choice
    t = topic_text.lower()
    if preset_name == "objek_berbicara":
        return "maskot_benda"
    if preset_name == "health_talk" or any(k in t for k in ("tidur", "kopi", "gula", "lambung", "jantung", "obat")):
        return "dokter_santai"
    if any(k in t for k in ("minimarket", "kasir", "warung", "toko", "indomaret", "alfamart")):
        return "penjaga_toko"
    if any(k in t for k in ("paket", "ojol", "kurir", "jalan", "macet", "hujan")):
        return "kurir_kota"
    if any(k in t for k in ("kucing", "hewan", "gang")):
        return "kucing_kampung"
    if any(k in t for k in ("tulang", "skeleton", "otot", "sendi")):
        return "skeleton_lucu"
    if preset_name == "edukasi":
        return "pelajar_kepo"
    return "tanpa_karakter"


preset_key = pick("PRESET", PRESETS, "fakta_unik")
style_key = pick("VISUAL_STYLE", VISUAL_STYLES, "diorama_3d")
motion_key = pick("MOTION_STYLE", MOTIONS, "halus")
voice_key = pick("TTS_VOICE", VOICES, "ardi")

topic = clean(os.environ.get("TOPIC", ""), 120) or "Kenapa lampu minimarket tetap terang tengah malam"
short_topic = topic[:56].rstrip(" .,!?")
raw_char = os.environ.get("CHARACTER_TYPE", "auto").strip().lower()
char_key = resolve_character(raw_char, preset_key, topic)
extra_lock = clean(os.environ.get("CHAR_LOCK", ""), 200)
style_bible = ", ".join(x for x in [VISUAL_STYLES[style_key], CHARACTERS[char_key], extra_lock, "no text"] if x)

ratio = os.environ.get("RATIO", "9:16")
min_sec = max(3, min(8, int(os.environ.get("SEC", "5"))))
scene_count = max(4, min(8, int(os.environ.get("SCENE_COUNT", "6"))))
use_ai_images = os.environ.get("USE_AI_IMAGES", "false").lower() == "true"
api_key = os.environ.get("GEMINI_API_KEY", "").strip()

W, H = (720, 1280) if ratio == "9:16" else (1280, 720)
FPS = 24
API_HOST = "generativelanguage" + ".googleapis.com"
API_BASE = f"https://{API_HOST}/v1beta/models"
TEXT_MODEL = clean(os.environ.get("TEXT_MODEL", ""), 80) or "gemini-2.5-flash"
IMAGE_MODEL = clean(os.environ.get("IMAGE_MODEL", ""), 80) or "imagen-3.0-generate-002"


def read_err(err):
    if isinstance(err, urllib.error.HTTPError):
        body = err.read().decode("utf-8", errors="ignore")
        return f"HTTP {err.code}: {body[:220]}"
    return str(err)[:220]


def post_json(url, payload, timeout):
    delays = [2, 5, 12]
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(len(delays)):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as err:
            msg = read_err(err)
            if "PerDay" in msg or "limit: 0" in msg:
                raise RuntimeError(msg) from err
            retryable = any(tag in msg for tag in ("HTTP 429", "HTTP 503", "HTTP 504", "RESOURCE_EXHAUSTED", "timed out"))
            if not retryable or attempt == len(delays) - 1:
                raise RuntimeError(msg) from err
            time.sleep(delays[attempt] + random.uniform(0.5, 2.0))


fallback_pool = [
    {"vo": f"Pernah kepikiran soal {short_topic}?", "visual": f"establishing shot about {short_topic}"},
    {"vo": "Sekilas sepele, padahal ada hitungannya.", "visual": "medium shot showing hidden detail"},
    {"vo": "Bagian kecil ini sering kelewat mata.", "visual": "close-up highlighting contrast and lighting"},
    {"vo": "Begitu polanya kebaca, rasanya masuk akal.", "visual": "over-the-shoulder view revealing cause and effect"},
    {"vo": "Yang bikin beda justru kebiasaan di baliknya.", "visual": "side angle showing quiet routine at night"},
    {"vo": "Dari jauh pun sinyalnya langsung kebaca.", "visual": "wide frame with strong warm-cool color contrast"},
    {"vo": "Bukan kebetulan, tapi keputusan praktis.", "visual": "tight detail shot of everyday props"},
    {"vo": "Coba perhatiin lagi pas lewat nanti.", "visual": "warm pull-back ending shot"},
]
scenes = fallback_pool[:scene_count]
script_source = "local_procedural_fallback"
last_text_err = None if api_key else "GEMINI_API_KEY kosong"

if api_key:
    try:
        prompt = (
            f"Buat JSON array berisi tepat {scene_count} objek untuk video vertikal format '{preset_key}' tentang: {topic}. "
            f"Alur: {PRESETS[preset_key]} "
            f"Tiap objek wajib punya key 'vo' (bahasa Indonesia lisan santai, 8-13 kata, tanpa emoji) "
            f"dan 'visual' (bahasa Inggris, 1 adegan konkret, sudut kamera jelas, tanpa teks di gambar, cocok dengan: {style_bible}). "
            f"Balas JSON array murni saja."
        )
        payload = post_json(
            f"{API_BASE}/{TEXT_MODEL}:generateContent",
            {"contents": [{"parts": [{"text": prompt}]}]},
            timeout=40,
        )
        raw = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == scene_count:
            cand = [{"vo": clean(x.get("vo", ""), 140), "visual": clean(x.get("visual", ""), 280)} for x in parsed]
            if all(c["vo"] and c["visual"] for c in cand):
                scenes = cand
                script_source = TEXT_MODEL
                last_text_err = None
    except Exception as err:
        last_text_err = str(err)[:220]

base = Path("output/autopilot")
base.mkdir(parents=True, exist_ok=True)
local_assets = Path("assets/scenes")
font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44 if ratio == "9:16" else 50)
font_md = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 19)

palettes = [
    ((11, 18, 36), (22, 42, 74), (34, 211, 238)),
    ((15, 23, 42), (34, 48, 78), (251, 191, 36)),
    ((17, 24, 39), (38, 44, 68), (52, 211, 153)),
    ((22, 26, 48), (52, 58, 86), (244, 114, 182)),
]


def fit_canvas(img):
    iw, ih = img.size
    scale = max(W / iw, H / ih)
    resized = img.resize((int(round(iw * scale)), int(round(ih * scale))), Image.LANCZOS)
    left = (resized.width - W) // 2
    top = (resized.height - H) // 2
    return resized.crop((left, top, left + W, top + H)).convert("RGB")


def make_card(idx, vo_text, out_path):
    top_c, bot_c, accent = palettes[(idx - 1) % len(palettes)]
    img = Image.new("RGB", (W, H), top_c)
    d = ImageDraw.Draw(img)
    
"local_card_fallback") for src in image_sources)
sub_style = "FontName=DejaVu Sans,FontSize=15,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Shadow=0,Alignment=2,MarginV=52"
video_args = (
["-vf", f"subtitles={srt_path.as_posix()}:force_style='{sub_style}'", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
if burn_sub
else ["-c:v", "copy"]
)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "video.mp4"), "-i", str(base / "voice.wav"),
"-af", f"afade=t=out:st={fade_start:.2f}:d=0.5",
"-map", "0:v", "-map", "1:a", *video_args, "-c:a", "aac", "-b:a", "128k",
"-shortest", "-movflags", "+faststart", str(base / "final.mp4"),
], check=True)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "final.mp4"),
"-vf", f"fps={len(scenes)}/{total_dur:.3f},scale=320:-1,tile={len(scenes)}x1",
"-frames:v", "1", str(base / "contact-sheet.jpg"),
], check=True)
probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(base / "final.mp4")], text=True))
v_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
a_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
failures = [m for ok, m in [(bool(v_stream), "video stream hilang"), (bool(a_stream), "audio stream hilang")] if not ok]
qc = {
"video_file": "final.mp4",
"recipe": {"preset": preset_key, "visual_style": style_key, "character": char_key, "motion": motion_key, "voice": voice_key},
"resolution": f"{v_stream['width']}x{v_stream['height']}" if v_stream else None,
"frame_rate": v_stream.get("avg_frame_rate") if v_stream else None,
"duration_seconds": probe.get("format", {}).get("duration"),
"scene_count": len(scenes),
"subtitle_burned": burn_sub,
"contact_sheet_status": "PASS" if (base / "contact-sheet.jpg").exists() else "FAIL",
"audio_status": "PASS" if a_stream else "NO_AUDIO_TRACK",
"gemini_key_present": bool(api_key),
"use_ai_images_requested": use_ai_images,
"script_source": script_source,
"image_sources": image_sources,
"tts_engines": sorted(tts_engines),
"last_text_error": last_text_err,
"last_image_error": last_image_err,
"failures": failures,
"conclusion": "FAIL" if failures else "PASS",
}
(base / "storyboard.json").write_text(json.dumps({"recipe": qc["recipe"], "topic": topic, "scenes": scenes}, indent=2, ensure_ascii=False), encoding="utf-8")
(base / "visual-qc-report.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
if failures:
raise SystemExit("; ".join(failures))
