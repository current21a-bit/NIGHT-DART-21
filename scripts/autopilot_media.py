import base64
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

MOOD_PROSODY = {
    "hook": ("+4%", "+2Hz"),
    "penasaran": ("+1%", "+2Hz"),
    "jelas": ("+0%", "+0Hz"),
    "tegang": ("-3%", "-2Hz"),
    "lucu": ("+5%", "+4Hz"),
    "hangat": ("-2%", "+1Hz"),
    "punch": ("+3%", "+2Hz"),
}


def parse_api_keys(raw_keys):
    if not raw_keys:
        return []
    parts = re.split(r"[\s,;]+", str(raw_keys).strip())
    keys = []
    for k in parts:
        cleaned = k.strip().strip('"').strip("'").strip("[]")
        if cleaned and cleaned not in keys:
            keys.append(cleaned)
    return keys


def _clean_url(raw_url):
    u = str(raw_url or "").strip().strip('"').strip("'")
    u = re.sub(r"^\[+", "", u).strip()
    u = re.sub(r"\]+$", "", u).strip()
    return u


def read_err(err):
    if hasattr(err, "read"):
        try:
            body = err.read().decode("utf-8", errors="replace").strip()
            if body:
                return f"HTTP {getattr(err, 'code', '?')}: {body[:240]}"
        except Exception:
            pass
    return str(err)[:240]


def probe_json(path, show_streams=False):
    cmd = ["ffprobe", "-v", "error", "-print_format", "json", "-show_format"]
    if show_streams:
        cmd.append("-show_streams")
    cmd.append(str(path))
    out = subprocess.check_output(cmd, text=True)
    return json.loads(out)


def escape_sub_path(path):
    s = Path(path).resolve().as_posix()
    return s.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def fit_canvas(src_path, w, h, dst_path):
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h},setsar=1,format=rgba"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src_path), "-vf", vf, str(dst_path)],
        check=True,
    )


def _download_binary(url, out_path, timeout=35):
    clean_u = _clean_url(url)
    if not (clean_u.startswith("http://") or clean_u.startswith("https://")):
        raise ValueError(f"URL tidak valid: {clean_u[:80]}")
    req = urllib.request.Request(
        clean_u,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "image/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    if not data or len(data) < 3500:
        raise ValueError("Data gambar kosong atau terlalu kecil")
    out_path.write_bytes(data)


def _extract_visual_keywords(prompt):
    low = (prompt or "").lower()
    if any(k in low for k in ("convenience store", "minimarket", "store", "shop", "counter", "neon")):
        return "night convenience store neon street lights city"
    if any(k in low for k in ("motorcycle", "ojek", "driver", "rider", "coffee", "cup")):
        return "night street city lights rain road bokeh"
    words = re.findall(r"[a-zA-Z]{4,}", low)
    stop = {"with", "from", "that", "this", "shot", "scene", "style", "stylized", "diorama", "light", "warm", "rich", "text", "watermark"}
    picked = [w for w in words if w not in stop][:5]
    return " ".join(picked) if picked else "cinematic night city lights atmospheric"


def _fetch_openverse_image(query, out_png, w, h):
    q = urllib.parse.quote(query)
    api_url = f"https://api.openverse.org/v1/images/?q={q}&page_size=8&aspect_ratio={'tall' if h > w else 'wide'}"
    req = urllib.request.Request(
        api_url,
        headers={"User-Agent": "NIGHT-DART-21/1.0 (contact@example.com)"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    results = payload.get("results") or []
    for item in results:
        img_url = _clean_url(item.get("url") or item.get("thumbnail"))
        if not img_url:
            continue
        try:
            raw_path = out_png.with_suffix(".ov.jpg")
            _download_binary(img_url, raw_path, timeout=25)
            fit_canvas(raw_path, w, h, out_png)
            raw_path.unlink(missing_ok=True)
            return "openverse-photo"
        except Exception:
            continue
    raise RuntimeError("Tidak ada foto Openverse yang berhasil diunduh")


def _try_gemini_image_single_key(endpoint_url, prompt, ratio, api_key, w, h, out_png):
    clean_ep = _clean_url(endpoint_url)
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["IMAGE", "TEXT"],
            "imageConfig": {"aspectRatio": ratio},
        },
    }
    req = urllib.request.Request(
        clean_ep,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    for cand in data.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                raw_path = out_png.with_suffix(".raw.img")
                raw_path.write_bytes(base64.b64decode(inline["data"]))
                fit_canvas(raw_path, w, h, out_png)
                raw_path.unlink(missing_ok=True)
                return True
    return False


def generate_ai_image(endpoint_url, prompt, ratio, api_key, w, h, out_png, key_offset=0, allow_external_fallback=False, allow_gemini_api=False):
    errors = []
    keys = parse_api_keys(api_key)

    if not allow_gemini_api:
        errors.append("Gemini Image API dinonaktifkan untuk mencegah biaya; Free Tier model gambar tidak tersedia")
    elif not keys:
        errors.append("GEMINI_API_KEY belum diatur")

    if allow_gemini_api and keys:
        n = len(keys)
        start = int(key_offset or 0) % n
        ordered = [((start + i) % n, keys[(start + i) % n]) for i in range(n)]
        for key_idx, k_val in ordered:
            try:
                ok = _try_gemini_image_single_key(endpoint_url, prompt, ratio, k_val, w, h, out_png)
                if ok:
                    return f"gemini-image#k{key_idx + 1}"
                errors.append(f"k{key_idx + 1}: kosong")
            except Exception as err:
                errors.append(f"k{key_idx + 1}: {read_err(err)}")

    if not allow_external_fallback:
        detail = " | ".join(errors[-3:]) if errors else "Gemini image tidak tersedia"
        raise RuntimeError(f"Gemini image tidak dijalankan; fallback eksternal dinonaktifkan. {detail}")

    encoded_prompt = urllib.parse.quote(prompt[:320])
    seed = abs(hash(prompt)) % 999999
    poll_url = (
        f"https://image.pollinations.ai/prompt/{encoded_prompt}"
        f"?width={w}&height={h}&model=flux&nologo=true&seed={seed}"
    )
    try:
        raw_path = out_png.with_suffix(".poll.jpg")
        _download_binary(poll_url, raw_path, timeout=25)
        fit_canvas(raw_path, w, h, out_png)
        raw_path.unlink(missing_ok=True)
        return "pollinations-flux"
    except Exception as err:
        errors.append(f"Pollinations: {read_err(err)}")

    try:
        kw = _extract_visual_keywords(prompt)
        return _fetch_openverse_image(kw, out_png, w, h)
    except Exception as err:
        errors.append(f"Openverse: {read_err(err)}")

    raise RuntimeError(" | ".join(errors) if errors else "Gagal membuat gambar AI")


def _extract_edge_voice(voice_spec):
    if isinstance(voice_spec, dict):
        val = voice_spec.get("edge") or voice_spec.get("voice") or "id-ID-ArdiNeural"
        return str(val).strip()
    if isinstance(voice_spec, (tuple, list)):
        for item in voice_spec:
            if isinstance(item, str) and "Neural" in item:
                return item.strip()
        if voice_spec and isinstance(voice_spec[0], str):
            return voice_spec[0].strip()
    if isinstance(voice_spec, str) and voice_spec.strip():
        return voice_spec.strip()
    return "id-ID-ArdiNeural"


def _normalize_prosody(val, default_val):
    s = str(val or "").strip()
    if not s:
        s = default_val
    if s[0].isdigit():
        s = f"+{s}"
    return s


def _run_edge_tts(text, voice_name, rate, pitch, out_mp3):
    clean_rate = _normalize_prosody(rate, "+0%")
    clean_pitch = _normalize_prosody(pitch, "+0Hz")
    cmd = [
        "edge-tts",
        f"--voice={voice_name}",
        f"--rate={clean_rate}",
        f"--pitch={clean_pitch}",
        f"--text={text}",
        f"--write-media={out_mp3}",
    ]
    subprocess.run(cmd, check=True, timeout=45)


def _run_espeak_fallback(text, out_wav):
    subprocess.run(
        ["espeak-ng", "-v", "id", "-s", "160", "-w", str(out_wav), text],
        check=True,
        timeout=30,
    )


def synthesize_voice(text, voice_key, voice_spec, work_dir, idx, mood="jelas"):
    rate_mod, pitch_mod = MOOD_PROSODY.get(mood, ("+0%", "+0Hz"))
    base_voice = _extract_edge_voice(voice_spec)
    mp3_path = work_dir / f"tts-{idx:02d}.mp3"
    candidates = []
    if "Neural" in base_voice:
        candidates.append(base_voice)
    for alt in ("id-ID-ArdiNeural", "id-ID-GadisNeural"):
        if alt not in candidates:
            candidates.append(alt)

    for v_name in candidates:
        for attempt in range(2):
            try:
                _run_edge_tts(text, v_name, rate_mod, pitch_mod, mp3_path)
                if mp3_path.exists() and mp3_path.stat().st_size > 500:
                    return mp3_path, f"edge-tts:{voice_key}:{mood}"
            except Exception:
                if attempt == 0:
                    time.sleep(0.8)
                continue

    wav_path = work_dir / f"tts-{idx:02d}.wav"
    _run_espeak_fallback(text, wav_path)
    return wav_path, f"espeak-ng:{mood}"
