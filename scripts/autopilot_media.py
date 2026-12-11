import asyncio
import base64
import io
import json
import random
import re
import subprocess
import textwrap
import time
import urllib.error
import urllib.request
from PIL import Image, ImageDraw, ImageFont

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
PALETTES = [
    ((11, 18, 36), (22, 42, 74), (34, 211, 238)),
    ((15, 23, 42), (34, 48, 78), (251, 191, 36)),
    ((17, 24, 39), (38, 44, 68), (52, 211, 153)),
    ((22, 26, 48), (52, 58, 86), (244, 114, 182)),
]

def read_err(err):
    if isinstance(err, urllib.error.HTTPError):
        body = err.read().decode("utf-8", errors="ignore")
        return f"HTTP {err.code}: {body[:240]}"
    return str(err)[:240]

def _retry_wait(msg, default_wait):
    match = re.search(r"retryDelay[^0-9]*([0-9]+(?:\.[0-9]+)?)", msg)
    if match:
        return min(30.0, max(default_wait, float(match.group(1))))
    return default_wait + random.uniform(0.5, 2.0)

def post_json(url, payload, api_key, timeout):
    delays = [2.0, 5.0, 12.0]
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    for attempt, delay in enumerate(delays):
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as err:
            msg = read_err(err)
            if "PerDay" in msg or "limit: 0" in msg:
                raise RuntimeError(msg) from err
            if any(code in msg for code in ("HTTP 400", "HTTP 401", "HTTP 403", "HTTP 404")):
                raise RuntimeError(msg) from err
            retryable = any(t in msg for t in ("HTTP 429", "HTTP 503", "HTTP 504", "RESOURCE_EXHAUSTED", "timed out"))
            if not retryable or attempt == len(delays) - 1:
                raise RuntimeError(msg) from err
            time.sleep(_retry_wait(msg, delay))

def fit_canvas(img, w, h):
    scale = max(w / img.width, h / img.height)
    resized = img.resize((int(round(img.width * scale)), int(round(img.height * scale))), Image.LANCZOS)
    left, top = (resized.width - w) // 2, (resized.height - h) // 2
    return resized.crop((left, top, left + w, top + h)).convert("RGB")

def make_card(idx, total, header, sub, vo_text, w, h, ratio, out_path):
    top_c, bot_c, accent = PALETTES[(idx - 1) % len(PALETTES)]
    img = Image.new("RGB", (w, h), top_c)
    d = ImageDraw.Draw(img)
    for row in range(0, h, 4):
        mix = row / h
        col = tuple(int(top_c[k] * (1 - mix) + bot_c[k] * mix) for k in range(3))
        d.line((0, row, w, row + 3), fill=col, width=4)
    d.ellipse((w - 260, -90, w + 90, 260), fill=bot_c)
    d.rectangle((48, 56, 140, 64), fill=accent)
    d.text((48, 82), f"{header} · {idx:02d}/{total:02d}", fill=accent, font=ImageFont.truetype(FONT_BOLD, 22))
    d.text((48, 114), sub, fill=(148, 163, 184), font=ImageFont.truetype(FONT_REG, 19))
    y = int(h * 0.34)
    f_lg = ImageFont.truetype(FONT_BOLD, 44 if ratio == "9:16" else 50)
    for line in textwrap.wrap(vo_text, width=17 if ratio == "9:16" else 26)[:5]:
        d.text((52, y), line, fill=(241, 245, 249), font=f_lg)
        y += 64
    d.rectangle((48, h - 150, w - 48, h - 146), fill=accent)
    img.save(out_path)

def generate_ai_image(url, prompt, ratio, api_key, w, h, out_path):
    body = {
        "contents": [{"parts": [{"text": f"{prompt} Aspect ratio {ratio}."}]}],
        "generationConfig": {"responseModalities": ["IMAGE"]},
    }
    data = post_json(url, body, api_key, 75)
    b64 = None
    for cand in data.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                b64 = inline["data"]
                break
        if b64:
            break
    if not b64:
        raise RuntimeError("Response gambar kosong")
    with Image.open(io.BytesIO(base64.b64decode(b64))) as raw_img:
        fit_canvas(raw_img, w, h).save(out_path)

async def _edge_save(text, spec, out_mp3):
    import edge_tts
    await edge_tts.Communicate(text, spec[0], rate=spec[1], pitch=spec[2]).save(str(out_mp3))

def synthesize_voice(text, voice_key, spec, base, idx):
    mp3_path = base / f"v-{idx:02d}.mp3"
    wav_raw = base / f"v-{idx:02d}-raw.wav"
    try:
        asyncio.run(_edge_save(text, spec, mp3_path))
        if mp3_path.exists() and mp3_path.stat().st_size > 512:
            return mp3_path, f"edge-tts:{voice_key}"
    except Exception:
        pass
    subprocess.run(["espeak-ng", "-v", "id", "-s", "158", "-p", "38", "-w", str(wav_raw), text], check=True)
    return wav_raw, "espeak-ng-fallback"

def probe_json(path, show_streams=False):
    cmd = ["ffprobe", "-v", "error", "-show_format"]
    if show_streams:
        cmd.append("-show_streams")
    cmd.extend(["-of", "json", str(path)])
    return json.loads(subprocess.check_output(cmd, text=True))

def fmt_srt(t):
    h, ms = divmod(int(round(t * 1000)), 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def escape_sub_path(path):
    return path.as_posix().replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
