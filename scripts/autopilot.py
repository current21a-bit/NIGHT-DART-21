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
    "fakta_unik": {
        "rule": "Buka dengan fakta mengejutkan, bongkar sebab tersembunyi, beri contoh kontras, tutup dengan pengamatan ringan.",
        "setting": "bustling Indonesian street corner at dusk, warm practical lamps, lived-in props",
    },
    "health_talk": {
        "rule": "Buka dengan kebiasaan harian, jelaskan efek umum di tubuh, tunjukkan tanda yang sering lewat, tutup dengan langkah aman tanpa klaim diagnosis.",
        "setting": "bright clean consultation room, soft daylight, wooden desk, calm teal accents",
    },
    "objek_berbicara": {
        "rule": "Sudut pandang orang pertama ('aku') dari benda utama. Keluhan lucu, rahasia kerja, salah kaprah, celetukan akhir.",
        "setting": "macro tabletop world from tiny object eye level, dramatic bokeh background",
    },
    "cerita_mini": {
        "rule": "Situasi awal akrab, gangguan kecil, titik balik, akhir yang nempel.",
        "setting": "rain-slicked neighborhood alley with warm warung glow and wet asphalt reflections",
    },
    "edukasi": {
        "rule": "Masalah nyata, konsep inti sederhana, contoh harian, 1 kalimat pegangan.",
        "setting": "tidy creative study desk, warm lamp, notebooks, clean visual metaphors",
    },
    "komedi": {
        "rule": "Setup wajar, ekspektasi tinggi, realita receh, punchline singkat.",
        "setting": "cramped everyday hangout spot, exaggerated props, punchy warm lighting",
    },
    "misteri_kota": {
        "rule": "Detail ganjil di tempat biasa, petunjuk kedua, penjelasan masuk akal tapi bikin mikir, penutup menggantung.",
        "setting": "quiet midnight city overpass, sodium streetlights, mist, long shadows",
    },
    "sejarah_kilat": {
        "rule": "Momen pemicu, kondisi zaman itu, dampak yang masih terasa hari ini, penutup singkat.",
        "setting": "tactile historical diorama, aged paper, brass tools, warm museum spotlight",
    },
    "kuliner_nusantara": {
        "rule": "Aroma/bunyi pembuka, rahasia bumbu atau teknik, kesalahan umum, alasan bikin nagih.",
        "setting": "steaming Indonesian street food cart at night, glowing charcoal, rich food texture",
    },
    "psikologi_harian": {
        "rule": "Kebiasaan kecil yang sering dilakukan, mekanisme pikiran secara umum, contoh situasi, cara menyikapi ringan.",
        "setting": "quiet coffee shop window seat, soft afternoon light, subtle reflections",
    },
}

VISUAL_STYLES = {
    "diorama_3d": "stylized 3D miniature diorama, warm rim light, shallow depth of field, crisp silhouette",
    "pixar_clean": "clean 3D animated film look, soft global illumination, rich surface texture, expressive framing",
    "anime_malam": "modern Japanese anime background art, glowing signage, atmospheric reflections",
    "dokumenter_hangat": "editorial cinematic photography look, natural tungsten light, 35mm lens depth",
    "komik_tegas": "bold stylized graphic novel illustration, clean ink lines, high-contrast cel shading",
}

CHARACTERS = {
    "tanpa_karakter": {
        "desc": "no recurring main character, focus on environment and key props",
        "voice": "ardi_santai",
    },
    "maskot_benda": {
        "desc": "same cute 3D everyday object mascot with big expressive eyes and tiny limbs in every scene",
        "voice": "gadis_ceria",
    },
    "kurir_kota": {
        "desc": "same young Indonesian courier in dark navy jacket and yellow helmet in every scene",
        "voice": "ardi_cepat",
    },
    "penjaga_toko": {
        "desc": "same friendly night-shift store clerk in dark apron and rolled sleeves in every scene",
        "voice": "ardi_kalem",
    },
    "dokter_santai": {
        "desc": "same friendly presenter in neat casual coat, warm expression, consistent face and hair",
        "voice": "gadis_tenang",
    },
    "pelajar_kepo": {
        "desc": "same curious young Indonesian student with glasses and canvas tote bag in every scene",
        "voice": "gadis_ceria",
    },
    "kucing_kampung": {
        "desc": "same clever ginger-and-white street cat with a notched ear in every scene",
        "voice": "ardi_jahil",
    },
    "skeleton_lucu": {
        "desc": "same stylized cartoon 3D skeleton wearing sneakers and hoodie, playful posture, consistent design",
        "voice": "ardi_jahil",
    },
    "koki_gerobak": {
        "desc": "same cheerful Indonesian street chef with headband and towel over shoulder in every scene",
        "voice": "ardi_tegas",
    },
    "detektif_malam": {
        "desc": "same observant storyteller in dark trench jacket holding a small flashlight in every scene",
        "voice": "ardi_berat",
    },
}

VOICES = {
    "ardi_santai": ("id-ID-ArdiNeural", "+0%", "+0Hz"),
    "ardi_cepat": ("id-ID-ArdiNeural", "+10%", "+2Hz"),
    "ardi_kalem": ("id-ID-ArdiNeural", "-6%", "-2Hz"),
    "ardi_tegas": ("id-ID-ArdiNeural", "+4%", "-3Hz"),
    "ardi_berat": ("id-ID-ArdiNeural", "-10%", "-6Hz"),
    "ardi_jahil": ("id-ID-ArdiNeural", "+8%", "+6Hz"),
    "gadis_santai": ("id-ID-GadisNeural", "+0%", "+0Hz"),
    "gadis_ceria": ("id-ID-GadisNeural", "+9%", "+4Hz"),
    "gadis_tenang": ("id-ID-GadisNeural", "-6%", "-2Hz"),
    "gadis_dramatis": ("id-ID-GadisNeural", "-4%", "-5Hz"),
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
    if preset_name == "kuliner_nusantara" or any(k in t for k in ("sate", "soto", "bakso", "mie", "nasgor", "bumbu", "kopi")):
        return "koki_gerobak"
    if preset_name == "misteri_kota" or preset_name == "sejarah_kilat":
        return "detektif_malam"
    if preset_name == "health_talk" or any(k in t for k in ("tidur", "gula", "lambung", "jantung", "obat")):
        return "dokter_santai"
    if any(k in t for k in ("minimarket", "kasir", "warung", "toko", "indomaret", "alfamart")):
        return "penjaga_toko"
    if any(k in t for k in ("paket", "ojol", "kurir", "jalan", "macet", "hujan")):
        return "kurir_kota"
    if any(k in t for k in ("kucing", "hewan", "gang")):
        return "kucing_kampung"
    if any(k in t for k in ("tulang", "skeleton", "otot", "sendi")):
        return "skeleton_lucu"
    if preset_name in ("edukasi", "psikologi_harian"):
        return "pelajar_kepo"
    return "tanpa_karakter"


preset_key = pick("PRESET", PRESETS, "fakta_unik")
style_key = pick("VISUAL_STYLE", VISUAL_STYLES, "diorama_3d")
motion_key = pick("MOTION_STYLE", MOTIONS, "halus")

topic = clean(os.environ.get("TOPIC", ""), 120) or "Kenapa lampu minimarket tetap terang tengah malam"
short_topic = topic[:56].rstrip(" .,!?")
raw_char = os.environ.get("CHARACTER_TYPE", "auto").strip().lower()
char_key = resolve_character(raw_char, preset_key, topic)

raw_voice = os.environ.get("TTS_VOICE", "auto").strip().lower()
voice_key = raw_voice if raw_voice in VOICES else CHARACTERS[char_key]["voice"]

extra_lock = clean(os.environ.get("CHAR_LOCK", ""), 200)
setting_lock = PRESETS[preset_key]["setting"]
style_bible = ", ".join(
    x for x in [VISUAL_STYLES[style_key], setting_lock, CHARACTERS[char_key]["desc"], extra_lock, "no text"] if x
)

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
{"vo": "Yang bikin beda justru kebiasaan di baliknya.", "visual": "side angle showing quiet routine"},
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
f"Alur: {PRESETS[preset_key]['rule']} "
f"Latar utama: {setting_lock}. Karakter: {char_key}. "
f"Tiap objek wajib punya key 'vo' (bahasa Indonesia lisan santai, 8-13 kata, tanpa emoji) "
f"dan 'visual' (bahasa Inggris, 1 adegan konkret di latar itu, sudut kamera jelas, tanpa teks di gambar). "
f"Balas JSON array murni saja."
)
payload = post_json(
f"{API_BASE}/{TEXT_MODEL}:generateContent",
{"contents": [{"parts": [{"text": prompt}]}]},
timeout=40,
)
raw = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
raw = re.sub(r"^(?:json)?|$", "", raw, flags=re.MULTILINE).strip()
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
for row in range(0, H, 4):
mix = row / H
col = tuple(int(top_c[k] * (1 - mix) + bot_c[k] * mix) for k in range(3))
d.line((0, row, W, row + 3), fill=col, width=4)
d.ellipse((W - 260, -90, W + 90, 260), fill=bot_c)
d.rectangle((48, 56, 140, 64), fill=accent)
d.text((48, 82), f"{preset_key.upper()} · {idx:02d}/{scene_count:02d}", fill=accent, font=font_md)
d.text((48, 114), f"{char_key} · {voice_key}", fill=(148, 163, 184), font=font_sm)
y = int(H * 0.34)
for line in textwrap.wrap(vo_text, width=17 if ratio == "9:16" else 26)[:5]:
d.text((52, y), line, fill=(241, 245, 249), font=font_lg)
y += 64
d.rectangle((48, H - 150, W - 48, H - 146), fill=accent)
img.save(out_path)
def generate_ai_image(visual_prompt, out_path):
full_prompt = f"{style_bible}. {visual_prompt}. No text, no letters, no watermark."
payload = post_json(
f"{API_BASE}/{IMAGE_MODEL}:predict",
{
"instances": [{"prompt": full_prompt}],
"parameters": {"sampleCount": 1, "aspectRatio": ratio},
},
timeout=75,
)
preds = payload.get("predictions") or []
b64 = preds[0].get("bytesBase64Encoded") if preds else None
if not b64:
raise RuntimeError("Response gambar kosong")
raw_img = Image.open(io.BytesIO(base64.b64decode(b64)))
fit_canvas(raw_img).save(out_path)
async def edge_tts_save(text, voice_spec, out_mp3):
import edge_tts
voice_name, rate, pitch = voice_spec
await edge_tts.Communicate(text, voice_name, rate=rate, pitch=pitch).save(str(out_mp3))
def synthesize_voice(text, idx):
mp3_path = base / f"v-{idx:02d}.mp3"
wav_raw = base / f"v-{idx:02d}-raw.wav"
try:
asyncio.run(edge_tts_save(text, VOICES[voice_key], mp3_path))
return mp3_path, f"edge-tts:{voice_key}"
except Exception:
subprocess.run(["espeak-ng", "-v", "id", "-s", "158", "-p", "38", "-w", str(wav_raw), text], check=True)
return wav_raw, "espeak-ng-fallback"
def probe_duration(media_path):
info = json.loads(
subprocess.check_output(
["ffprobe", "-v", "error", "-show_format", "-of", "json", str(media_path)],
text=True,
)
)
return float(info["format"]["duration"])
def fmt_srt(t):
ms = int(round(t * 1000))
h, ms = divmod(ms, 3600000)
m, ms = divmod(ms, 60000)
s, ms = divmod(ms, 1000)
return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
clips = []
voices = []
srt_lines = []
prompt_lines = []
image_sources = []
clip_durs = []
tts_engines = set()
xfade = 0.25
cursor = 0.0
last_image_err = None
ai_quota_dead = False
for i, sc in enumerate(scenes, 1):
still = base / f"scene-{i:02d}.png"
manual_file = local_assets / f"scene-{i:02d}.png"
if manual_file.exists():
fit_canvas(Image.open(manual_file)).save(still)
image_sources.append("local_asset")
elif use_ai_images and api_key and not ai_quota_dead:
try:
generate_ai_image(sc["visual"], still)
image_sources.append(IMAGE_MODEL)
if i < len(scenes):
time.sleep(8)
except Exception as err:
last_image_err = str(err)[:220]
if "PerDay" in last_image_err or "limit: 0" in last_image_err:
ai_quota_dead = True
make_card(i, sc["vo"], still)
image_sources.append("local_card_fallback")
else:
make_card(i, sc["vo"], still)
image_sources.append("local_card")
prompt_lines.append(f"SCENE {i:02d}\nVO: {sc['vo']}\nPROMPT: {sc['visual']}\nSOURCE: {image_sources[-1]}\n")
raw_audio, engine_used = synthesize_voice(sc["vo"], i)
tts_engines.add(engine_used)
spoken_dur = probe_duration(raw_audio)
step_dur = round(max(float(min_sec), spoken_dur + 0.35), 2)clip_dur = round(step_dur + (xfade if i < len(scenes) else 0.0), 2)
clip_durs.append(clip_dur)
pad_w = base / f"v-{i:02d}.wav"
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(raw_audio),
"-af", f"apad=whole_dur={step_dur:.3f}",
"-t", f"{step_dur:.3f}", "-ar", "44100", "-ac", "1", str(pad_w),
], check=True)
voices.append(pad_w)
clip = base / f"scene-{i:02d}.mp4"
total_f = max(24, int(round(clip_dur * FPS)))
zoom_odd, zoom_even = MOTIONS[motion_key]
zoom_expr = zoom_odd if i % 2 else zoom_even
if motion_key == "geser_sinematik":
x_expr = f"(iw-iw/zoom)on/{total_f}" if i % 2 else f"(iw-iw/zoom)(1-on/{total_f})"
else:
x_expr = "iw/2-(iw/zoom/2)"
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(still),
"-vf", (
f"scale={W2}:{H2}:force_original_aspect_ratio=increase,"
f"crop={W2}:{H2},"
f"zoompan=z='{zoom_expr}':x='{x_expr}':y='ih/2-(ih/zoom/2)':d={total_f}:s={W}x{H}:fps={FPS},"
f"format=yuv420p"
),
"-t", f"{clip_dur:.3f}", "-c:v", "libx264", "-movflags", "+faststart", str(clip),
], check=True)
clips.append(clip)
srt_lines.append(f"{i}\n{fmt_srt(cursor)} --> {fmt_srt(cursor + step_dur)}\n{sc['vo']}\n")
cursor += step_dur
v_inputs = [arg for c in clips for arg in ("-i", str(c))]
filters = []
cur = "[0:v]"
offset = clip_durs[0] - xfade
for idx in range(1, len(clips)):
out = f"[v{idx}]"
filters.append(f"{cur}[{idx}:v]xfade=transition=fade:duration={xfade}:offset={offset:.3f}{out}")
cur = out
offset += clip_durs[idx] - xfade
subprocess.run([
"ffmpeg", "-y", "-v", "error", *v_inputs,
"-filter_complex", ";".join(filters),
"-map", cur, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(base / "video.mp4"),
], check=True)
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
"recipe": {
"preset": preset_key,
"setting": setting_lock,
"visual_style": style_key,
"character": char_key,
"motion": motion_key,
"voice": voice_key,
},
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

