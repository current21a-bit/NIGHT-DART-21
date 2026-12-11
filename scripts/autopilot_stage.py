import math
import subprocess
import wave
from PIL import Image, ImageDraw, ImageFilter

PALETTES = {
    "fakta_unik": ((18, 28, 52), (42, 66, 108), (251, 191, 36)),
    "health_talk": ((15, 46, 54), (32, 88, 96), (110, 231, 183)),
    "objek_berbicara": ((34, 22, 56), (74, 42, 104), (244, 114, 182)),
    "cerita_mini": ((16, 24, 42), (46, 58, 88), (56, 189, 248)),
    "edukasi": ((22, 32, 52), (48, 68, 102), (163, 230, 53)),
    "komedi": ((52, 24, 24), (108, 48, 38), (253, 224, 71)),
    "misteri_kota": ((11, 15, 28), (30, 38, 62), (245, 158, 11)),
    "sejarah_kilat": ((44, 30, 20), (88, 62, 40), (251, 191, 36)),
    "kuliner_nusantara": ((52, 22, 16), (112, 46, 28), (253, 186, 116)),
    "psikologi_harian": ((24, 32, 48), (56, 68, 94), (196, 181, 253)),
}

BODY_COLORS = {
    "maskot_benda": (244, 114, 182),
    "kurir_kota": (250, 204, 21),
    "penjaga_toko": (52, 211, 153),
    "dokter_santai": (226, 232, 240),
    "pelajar_kepo": (96, 165, 250),
    "kucing_kampung": (251, 146, 60),
    "skeleton_lucu": (241, 245, 249),
    "koki_gerobak": (248, 250, 252),
    "detektif_malam": (148, 163, 184),
    "tanpa_karakter": (56, 189, 248),
}

STYLE_TO_MODE = {
    "diorama_3d": "3d_shaded",
    "pixar_clean": "3d_shaded",
    "anime_malam": "anime_cel",
    "dokumenter_hangat": "stopmotion_paper",
    "komik_tegas": "komik_halftone",
}

_clamp = lambda v: max(0, min(255, int(v)))
_shade = lambda c, f: tuple(_clamp(x * f) for x in c)

def _envelope(wav_path, frames, fps):
    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
        rate = wf.getframerate()
    step = max(1, int(rate / fps))
    vals, prev = [], 0.0
    for f in range(frames):
        chunk = raw[f * step * 2:(f + 1) * step * 2]
        if not chunk:
            cur = 0.0
        else:
            samples = [int.from_bytes(chunk[j:j + 2], "little", signed=True) for j in range(0, len(chunk) - 1, 2)]
            cur = min(1.0, (sum(abs(s) for s in samples) / max(1, len(samples))) / 6200.0)
        prev = prev * 0.45 + cur * 0.55
        vals.append(prev)
    return vals

def _build_backdrop(w, h, top_c, bot_c, accent, mode):
    bg = Image.new("RGB", (w, h), top_c)
    d = ImageDraw.Draw(bg)
    for y in range(0, h, 6):
        m = y / h
        c = tuple(int(top_c[k] * (1 - m) + bot_c[k] * m) for k in range(3))
        d.rectangle((0, y, w, y + 6), fill=c)
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((int(w * 0.12), int(h * 0.10), int(w * 0.88), int(h * 0.56)), fill=(*accent, 52))
    for bx, by, br in ((0.18, 0.24, 42), (0.82, 0.20, 56), (0.76, 0.42, 34), (0.22, 0.46, 28)):
        gd.ellipse((int(w * bx) - br, int(h * by) - br, int(w * bx) + br, int(h * by) + br), fill=(*accent, 42))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=28))
    bg = Image.alpha_composite(bg.convert("RGBA"), glow).convert("RGB")
    d = ImageDraw.Draw(bg)
    if mode == "komik_halftone":
        dot_c = _shade(bot_c, 1.24)
        for yy in range(44, int(h * 0.70), 38):
            for xx in range(32, w, 38):
                d.ellipse((xx - 4, yy - 4, xx + 4, yy + 4), fill=dot_c)
    for k in range(4):
        bx = int(k * w * 0.27) - 30
        bw, bh = int(w * 0.24), int(h * (0.19 + (k % 3) * 0.06))
        y0, y1 = int(h * 0.72) - bh, int(h * 0.72)
        if mode == "stopmotion_paper":
            d.rectangle((bx + 12, y0 + 12, bx + bw + 12, y1 + 12), fill=(6, 9, 16))
        d.rectangle((bx, y0, bx + bw, y1), fill=_shade(top_c, 0.92), outline=(12, 16, 26) if mode in ("komik_halftone", "anime_cel") else None, width=4)
        d.rectangle((bx + 22, y0 + 26, bx + 56, y0 + 60), fill=accent)
    d.rectangle((0, int(h * 0.72), w, h), fill=(10, 14, 24))
    d.rectangle((0, int(h * 0.72), w, int(h * 0.72) + 5), fill=_shade(accent, 0.65))
    return bg

def render_actor_clip(preset_key, style_key, char_key, idx, dur, w, h, fps, wav_path, out_mp4):
    mode = STYLE_TO_MODE.get(style_key, "2d_flat")
    top_c, bot_c, accent = PALETTES.get(preset_key, PALETTES["fakta_unik"])
    body = BODY_COLORS.get(char_key, (56, 189, 248))
    sw, sh = int(w * 1.5), int(h * 1.5)
    frames = max(12, int(round(dur * fps)))
    step_hold = 3 if mode == "stopmotion_paper" else 1
    levels = _envelope(wav_path, frames, fps)
    outline = (15, 23, 42) if mode in ("komik_halftone", "anime_cel") else None
    bg_base = _build_backdrop(sw, sh, top_c, bot_c, accent, mode)

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
        "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for f in range(frames):
            sf = (f // step_hold) * step_hold
            t = sf / fps
            amp = levels[sf]
            img = bg_base.copy()
            d = ImageDraw.Draw(img)

            cx = int(sw * 0.5 + math.sin(t * 1.9 + idx) * 20)
            bob = int(math.sin(t * 3.8) * 11 + amp * 10)
            cy = int(sh * 0.49) + bob
            arm_lift = int(amp * 34 + math.sin(t * 3.2 + idx) * 12)

            d.ellipse((cx - 175, int(sh * 0.73), cx + 175, int(sh * 0.77)), fill=(4, 6, 12))
            if mode == "stopmotion_paper":
                d.rounded_rectangle((cx - 148, cy + 96, cx + 182, cy + 388), radius=70, fill=(5, 8, 14))
                d.ellipse((cx - 126, cy - 156, cx + 160, cy + 130), fill=(5, 8, 14))

            d.rounded_rectangle((cx - 215, cy + 115 - arm_lift, cx - 135, cy + 285 - arm_lift // 2), radius=36, fill=_shade(body, 0.80), outline=outline, width=5)
            d.rounded_rectangle((cx + 135, cy + 115 - arm_lift // 2, cx + 215, cy + 285), radius=36, fill=_shade(body, 0.80), outline=outline, width=5)

            d.rounded_rectangle((cx - 165, cy + 82, cx + 165, cy + 372), radius=72, fill=_shade(body, 0.88), outline=outline, width=6)
            d.ellipse((cx - 142, cy - 172, cx + 142, cy + 112), fill=body, outline=outline, width=6)

            if mode == "3d_shaded":
                d.arc((cx - 132, cy - 162, cx + 132, cy + 102), 30, 195, fill=_shade(body, 0.70), width=20)
                d.arc((cx - 136, cy - 166, cx + 136, cy + 106), 215, 325, fill=accent, width=9)
                d.ellipse((cx - 88, cy - 138, cx - 18, cy - 82), fill=_shade(body, 1.24))
            elif mode == "anime_cel":
                d.arc((cx - 135, cy - 165, cx + 135, cy + 105), 210, 325, fill=accent, width=11)

            if char_key == "kucing_kampung":
                d.polygon([(cx - 122, cy - 112), (cx - 78, cy - 232), (cx - 28, cy - 146)], fill=body, outline=outline)
                d.polygon([(cx + 122, cy - 112), (cx + 78, cy - 232), (cx + 28, cy - 146)], fill=body, outline=outline)
            elif char_key in ("kurir_kota", "koki_gerobak"):
                d.pieslice((cx - 152, cy - 202, cx + 152, cy - 38), 180, 360, fill=accent, outline=outline, width=6)
            elif char_key == "detektif_malam":
                d.rectangle((cx - 182, cy - 128, cx + 182, cy - 100), fill=(30, 41, 59))
                d.rectangle((cx - 108, cy - 220, cx + 108, cy - 122), fill=(30, 41, 59))

            blink = (sf % 72) in (0, 1, 2)
            eye_y = cy - 42
            for ex in (cx - 52, cx + 52):
                if blink:
                    d.line((ex - 24, eye_y, ex + 24, eye_y), fill=(15, 23, 42), width=9)
                else:
                    d.ellipse((ex - 24, eye_y - 27, ex + 24, eye_y + 27), fill=(255, 255, 255), outline=outline, width=4)
                    px = ex + int(math.sin(t * 1.5) * 8)
                    d.ellipse((px - 12, eye_y - 12, px + 12, eye_y + 12), fill=(15, 23, 42))
                    d.ellipse((px - 6, eye_y - 9, px, eye_y - 3), fill=(255, 255, 255))
                    if char_key == "pelajar_kepo":
                        d.ellipse((ex - 36, eye_y - 36, ex + 36, eye_y + 36), outline=(15, 23, 42), width=7)

            talk = 8 + int(amp * 36)
            d.rounded_rectangle((cx - 38, cy + 30, cx + 38, cy + 30 + talk), radius=14, fill=(30, 20, 32))
            frame = img.resize((w, h), Image.LANCZOS)
            proc.stdin.write(frame.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("Render karakter gagal")
