import base64
import json
import os
import re
import subprocess
import textwrap
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

clean = lambda s, n: re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,!?()&'=:_-]", "", str(s))).strip()[:n]
topic = clean(os.environ.get("TOPIC", ""), 120) or "NIGHT DART 21"
short_topic = topic[:56].rstrip(" .,!?")
char_lock = clean(os.environ.get("CHAR_LOCK", ""), 220)
ratio = os.environ.get("RATIO", "9:16")
sec = int(os.environ.get("SEC", "5"))
use_ai_images = os.environ.get("USE_AI_IMAGES", "true") == "true"
api_key = os.environ.get("GEMINI_API_KEY", "").strip()

W, H = (720, 1280) if ratio == "9:16" else (1280, 720)
FPS = 24
API_HOST = "generativelanguage" + ".googleapis.com"
API_BASE = "https://" + API_HOST + "/v1beta/models"
TEXT_MODEL = "gemini-3.5-flash-lite"
IMAGE_MODEL = "gemini-3.1-flash-image"

def read_err(err):
    if isinstance(err, urllib.error.HTTPError):
        body = err.read().decode("utf-8", errors="ignore")
        return f"HTTP {err.code}: {body[:180]}"
    return str(err)[:180]

scenes = [
    {"vo": f"Pernah kepikiran soal {short_topic}?", "visual": f"{char_lock}, establishing shot about {short_topic}"},
    {"vo": "Sekilas sepele, padahal ada hitungannya.", "visual": f"{char_lock}, medium shot showing hidden detail"},
    {"vo": "Biar orang langsung ngeh bahkan dari jauh.", "visual": f"{char_lock}, close-up highlighting contrast and lighting"},
    {"vo": "Coba perhatiin lagi pas lewat nanti.", "visual": f"{char_lock}, warm pull-back ending shot"},
]
script_source = "local_procedural_fallback"
last_text_err = None if api_key else "GEMINI_API_KEY kosong"

if api_key:
    try:
        url = f"{API_BASE}/{TEXT_MODEL}:generateContent"
        prompt = (
            f"Buat JSON array berisi tepat 4 objek untuk video pendek tentang: {topic}. "
            f"Tiap objek wajib punya key 'vo' (bahasa Indonesia santai maksimal 10 kata) "
            f"dan 'visual' (bahasa Inggris, tanpa teks di gambar, memakai gaya: {char_lock}). "
            f"Balas JSON murni saja."
        )
        body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        raw = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == 4:
            cand = [{"vo": clean(x.get("vo", ""), 110), "visual": clean(x.get("visual", ""), 260)} for x in parsed]
            if all(c["vo"] and c["visual"] for c in cand):
                scenes = cand
                script_source = TEXT_MODEL
    except Exception as err:
        last_text_err = read_err(err)

last_img_err = None if api_key else "GEMINI_API_KEY kosong"

def try_gemini_image(prompt_text, out_path):
    global last_img_err
    if not (api_key and use_ai_images):
        return False
    try:
        url = f"{API_BASE}/{IMAGE_MODEL}:generateContent"
        body = json.dumps({
            "contents": [{"parts": [{"text": f"{prompt_text}. No text, no watermark."}]}],
            "generationConfig": {
                "responseModalities": ["IMAGE"],
                "imageConfig": {"aspectRatio": ratio},
            },
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        parts = payload.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        for part in parts:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                out_path.write_bytes(base64.b64decode(inline["data"]))
                return out_path.exists() and out_path.stat().st_size > 0
        last_img_err = "Respons tidak berisi inlineData gambar"
        return False
    except Exception as err:
        last_img_err = read_err(err)
        return False

base = Path("output/autopilot")
base.mkdir(parents=True, exist_ok=True)
font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44 if ratio == "9:16" else 50)
font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)

def make_fallback_card(idx, vo_text, out_path):
    img = Image.new("RGB", (W, H), (12, 18, 34))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, 10), fill=(34, 211, 238))
    d.text((48, 42), f"NIGHT DART 21 | Scene {idx}/4", fill=(148, 163, 184), font=font_sm)
    y = int(H * 0.34)
    for line in textwrap.wrap(vo_text, width=18 if ratio == "9:16" else 28)[:5]:
        d.text((52, y), line, fill=(241, 245, 249), font=font_lg)
        y += 62
    img.save(out_path)

def fmt_srt(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

clips, voices, srt_lines, visual_sources = [], [], [], []
cursor = 0.0

for i, sc in enumerate(scenes, 1):
    still = base / f"scene-{i:02d}.png"
    if try_gemini_image(sc["visual"], still):
        visual_sources.append(IMAGE_MODEL)
    else:
        make_fallback_card(i, sc["vo"], still)
        visual_sources.append("local_procedural_fallback")

    clip = base / f"scene-{i:02d}.mp4"
    total_f = sec * FPS
    zoom_expr = "min(zoom+0.0008,1.08)" if i % 2 else "if(eq(on,1),1.08,max(zoom-0.0008,1.0))"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(still),
        "-vf", (
            f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,"
            f"crop={W*2}:{H*2},"
            f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_f}:s={W}x{H}:fps={FPS},"
            f"format=yuv420p"
        ),
        "-t", str(sec), "-c:v", "libx264", "-movflags", "+faststart", str(clip),
    ], check=True)
    clips.append(clip)

    raw_w, pad_w = base / f"v-{i:02d}-raw.wav", base / f"v-{i:02d}.wav"
    subprocess.run(["espeak-ng", "-v", "id", "-s", "158", "-p", "38", "-w", str(raw_w), sc["vo"]], check=True)
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-i", str(raw_w),
        "-af", f"highpass=f=120,lowpass=f=3200,apad=whole_dur={sec}",
        "-t", str(sec), "-ar", "44100", "-ac", "1", str(pad_w),
    ], check=True)
    voices.append(pad_w)
    srt_lines.append(f"{i}\n{fmt_srt(cursor)} --> {fmt_srt(cursor + sec)}\n{sc['vo']}\n")
    cursor += sec

(base / "concat-v.txt").write_text("".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
(base / "concat-a.txt").write_text("".join(f"file '{v.name}'\n" for v in voices), encoding="utf-8")
(base / "subtitles.srt").write_text("\n".join(srt_lines), encoding="utf-8")

total_dur = sec * len(scenes)
fade_start = max(0.0, total_dur - 0.6)
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(base / "concat-v.txt"), "-c", "copy", str(base / "video.mp4")], check=True)
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(base / "concat-a.txt"), "-c", "copy", str(base / "voice.wav")], check=True)
subprocess.run([
    "ffmpeg", "-y", "-v", "error", "-i", str(base / "video.mp4"), "-i", str(base / "voice.wav"),
    "-f", "lavfi", "-i", "sine=frequency=146.83:sample_rate=44100",
    "-filter_complex", f"[2:a]lowpass=f=360,volume=0.025[bed];[1:a][bed]amix=inputs=2:duration=first,afade=t=out:st={fade_start:.2f}:d=0.6[aout]",
    "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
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
    "resolution": f"{v_stream['width']}x{v_stream['height']}" if v_stream else None,
    "frame_rate": v_stream.get("avg_frame_rate") if v_stream else None,
    "duration_seconds": probe.get("format", {}).get("duration"),
    "scene_count": len(scenes),
    "sample_frame_count": len(scenes),
    "contact_sheet_status": "PASS" if (base / "contact-sheet.jpg").exists() else "FAIL",
    "audio_status": "PASS" if a_stream else "NO_AUDIO_TRACK",
    "gemini_key_present": bool(api_key),
    "api_base": API_BASE,
    "script_source": script_source,
    "visual_sources": visual_sources,
    "last_text_error": last_text_err,
    "last_image_error": last_img_err,
    "warnings": ["Suara masih espeak-ng; ganti dengan rekaman HP bila perlu."],
    "failures": failures,
    "conclusion": "FAIL" if failures else "WARNING",
}
(base / "storyboard.json").write_text(json.dumps({"topic": topic, "scenes": scenes}, indent=2, ensure_ascii=False), encoding="utf-8")
(base / "visual-qc-report.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
if failures:
    raise SystemExit("; ".join(failures))
