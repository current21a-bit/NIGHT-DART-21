import asyncio
import base64
import io
import json
import random
import re
import subprocess
import time
import urllib.error
import urllib.request
from PIL import Image

MOOD_PROSODY = {
    "hook": (6, 3),
    "penasaran": (-3, 2),
    "jelas": (0, 0),
    "tegang": (-8, -4),
    "lucu": (8, 5),
    "hangat": (-5, -1),
    "punch": (-4, -2),
}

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

def _parse_delta(val):
    m = re.search(r"([+-]?\d+)", str(val))
    return int(m.group(1)) if m else 0

def _tune_prosody(spec, mood):
    dr, dp = MOOD_PROSODY.get(str(mood or "jelas").strip().lower(), (0, 0))
    rate = max(-25, min(25, _parse_delta(spec[1]) + dr))
    pitch = max(-12, min(12, _parse_delta(spec[2]) + dp))
    return spec[0], f"{rate:+d}%", f"{pitch:+d}Hz"

async def _edge_save(text, spec, out_mp3):
    import edge_tts
    await edge_tts.Communicate(text, spec[0], rate=spec[1], pitch=spec[2]).save(str(out_mp3))

def synthesize_voice(text, voice_key, spec, base, idx, mood="jelas"):
    mp3_path = base / f"v-{idx:02d}.mp3"
    wav_raw = base / f"v-{idx:02d}-raw.wav"
    tuned = _tune_prosody(spec, mood)
    try:
        asyncio.run(_edge_save(text, tuned, mp3_path))
        if mp3_path.exists() and mp3_path.stat().st_size > 512:
            return mp3_path, f"edge-tts:{voice_key}:{mood}"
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

def escape_sub_path(path):
    return path.as_posix().replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
