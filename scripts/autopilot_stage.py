import base64
import html as html_lib
import math
import subprocess
import wave
from autopilot_assets import find_character_rig

THEMES = {
    "fakta_unik": ("#0b152b", "#1e3a66", "#fbbf24", "street"),
    "health_talk": ("#0b262e", "#194d57", "#6ee7b7", "desk"),
    "objek_berbicara": ("#170e2b", "#3b1f5c", "#f472b6", "chiller"),
    "cerita_mini": ("#0a1222", "#1e3152", "#38bdf8", "street"),
    "edukasi": ("#101a2b", "#243b5e", "#a3e635", "desk"),
    "komedi": ("#291111", "#59241b", "#fde047", "street"),
    "misteri_kota": ("#070b14", "#151e36", "#f59e0b", "street"),
    "sejarah_kilat": ("#21150d", "#47301d", "#fbbf24", "desk"),
    "kuliner_nusantara": ("#29100b", "#592214", "#fdba74", "cart"),
    "psikologi_harian": ("#121726", "#29354f", "#c4b5fd", "desk"),
}

STYLE_MODES = {
    "animasi_2d": ("outline", 1, 1.0),
    "animasi_3d": ("glow", 1, 1.15),
    "cinema_3d_depth": ("depth", 1, 1.4),
    "anime_malam": ("outline", 1, 1.2),
    "komik_tegas": ("halftone", 1, 1.1),
    "stopmotion_kertas": ("paper", 3, 1.0),
    "claymation": ("glow", 2, 1.0),
    "voxel_3d": ("grid", 2, 1.1),
    "pixel_art": ("pixel", 2, 1.0),
    "cat_air": ("soft", 1, 0.9),
    "wayang_siluet": ("silhouette", 2, 1.0),
}


def _envelope(wav_path, frames, fps):
    with wave.open(str(wav_path), "rb") as wf:
        raw, rate = wf.readframes(wf.getnframes()), wf.getframerate()
    step = max(1, int(rate / fps))
    vals, prev = [], 0.0
    for f in range(frames):
        chunk = raw[f * step * 2 : (f + 1) * step * 2]
        samples = [
            int.from_bytes(chunk[j : j + 2], "little", signed=True)
            for j in range(0, len(chunk) - 1, 2)
        ]
        avg = (sum(abs(s) for s in samples) / max(1, len(samples))) if samples else 0.0
        cur = min(1.0, max(0.0, (avg - 380.0) / 5200.0)) if avg > 420 else 0.0
        prev = prev * 0.25 + cur * 0.75
        vals.append(prev)
    return vals


def _b64(path):
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _short_badge(idx, mood, vo_text):
    words = [w.strip(".,!?\"'") for w in (vo_text or "").split() if len(w.strip(".,!?\"'")) > 3]
    key_words = " · ".join(words[:3]).upper() if words else mood.upper()
    return f"ADEGAN {idx:02d} | {key_words[:34]}"


def _environment_svg(kind, accent, vw, vh, t, idx=1):
    sx = vw / 720.0
    sy = vh / 1280.0
    glow = 0.25 + 0.08 * math.sin(t * 2.2 + idx)
    shift_x = math.sin(t * 0.9 + idx) * 18 * sx

    # Latar diorama kota/minimarket/jalanan malam berlapis yang jauh lebih kaya dan tidak memakai boneka kaku
    buildings = []
    for b_i in range(5):
        bx = (b_i * 150 - 30) * sx + shift_x * 0.4
        bw = 135 * sx
        bh = (320 + ((b_i * 67 + idx * 41) % 190)) * sy
        by = 860 * sy - bh
        buildings.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="10" '
            f'fill="#0f172a" stroke="#334155" stroke-width="2"/>'
        )
        # Jendela bercahaya acak per gedung
        for row in range(4):
            for col in range(3):
                if (b_i + row + col + idx) % 2 == 0:
                    wx = bx + (18 + col * 34) * sx
                    wy = by + (26 + row * 46) * sy
                    buildings.append(
                        f'<rect x="{wx:.1f}" y="{wy:.1f}" width="{18*sx:.1f}" height="{24*sy:.1f}" rx="3" '
                        f'fill="{accent}" fill-opacity="{0.25 + 0.15 * ((row + col) % 3):.2f}"/>'
                    )

    # Etalase minimarket bercahaya di tengah bawah-tengah
    shop_x = 120 * sx + shift_x * 0.7
    shop_y = 430 * sy
    shop_w = 480 * sx
    shop_h = 330 * sy
    shop_block = (
        f'<rect x="{shop_x:.1f}" y="{shop_y:.1f}" width="{shop_w:.1f}" height="{shop_h:.1f}" rx="18" '
        f'fill="#111c33" stroke="{accent}" stroke-width="3"/>'
        f'<rect x="{shop_x + 24*sx:.1f}" y="{shop_y + 24*sy:.1f}" width="{shop_w - 48*sx:.1f}" height="{56*sy:.1f}" rx="10" '
        f'fill="{accent}" fill-opacity="{0.75 + 0.15 * math.sin(t*3):.2f}"/>'
        f'<rect x="{shop_x + 32*sx:.1f}" y="{shop_y + 104*sy:.1f}" width="{shop_w - 64*sx:.1f}" height="{185*sy:.1f}" rx="12" '
        f'fill="#1e293b" stroke="#64748b" stroke-width="2"/>'
        f'<ellipse cx="{shop_x + shop_w/2:.1f}" cy="{shop_y + shop_h + 70*sy:.1f}" rx="{260*sx:.1f}" ry="{42*sy:.1f}" '
        f'fill="{accent}" fill-opacity="{glow:.2f}"/>'
    )

    # Garis jalan & marka
    road_block = (
        f'<rect x="0" y="{830*sy:.1f}" width="{vw}" height="{450*sy:.1f}" fill="#070b14"/>'
        f'<line x1="0" y1="{830*sy:.1f}" x2="{vw}" y2="{830*sy:.1f}" stroke="{accent}" stroke-opacity="0.5" stroke-width="3"/>'
        f'<line x1="{60*sx:.1f}" y1="{960*sy:.1f}" x2="{660*sx:.1f}" y2="{960*sy:.1f}" '
        f'stroke="#94a3b8" stroke-opacity="0.35" stroke-width="6" stroke-dasharray="28,24"/>'
    )

    return "".join(buildings) + shop_block + road_block


def render_actor_clip(
    preset_key,
    style_key,
    char_key,
    idx,
    dur,
    w,
    h,
    fps,
    wav_path,
    out_mp4,
    shot="medium",
    mood="jelas",
    vo_text="",
):
    from playwright.sync_api import sync_playwright

    top_c, bot_c, accent, prop_kind = THEMES.get(preset_key, THEMES["fakta_unik"])
    look, step_hold, drift_mult = STYLE_MODES.get(style_key, ("glow", 1, 1.1))
    fx = {
        "pixel": "image-rendering:pixelated;filter:contrast(1.15) saturate(1.12);",
        "silhouette": "filter:contrast(1.22) brightness(0.94);",
        "soft": "filter:saturate(0.88) contrast(0.96);",
        "halftone": "filter:contrast(1.18);",
    }.get(look, "")

    frames = max(12, int(round(dur * fps)))
    levels = _envelope(wav_path, frames, fps)
    rig = find_character_rig(char_key)
    rig_b64 = {k: _b64(v) for k, v in rig.items()} if rig else None
    actor_w = int(min(w, h) * 0.42)
    badge_txt = html_lib.escape(_short_badge(idx, mood, vo_text))

    html = f"""<!doctype html><html><body style="margin:0;overflow:hidden;background:{top_c};font-family:'DejaVu Sans',sans-serif">
    <div id="cam" style="position:relative;width:{w}px;height:{h}px;transform-origin:50% 45%;{fx}
      background:linear-gradient(180deg,{top_c} 0%,{bot_c} 68%,#050811 100%)">
      <div id="scene-wrap" style="position:absolute;inset:0;width:100%;height:100%"></div>
      <div id="rig-wrap" style="position:absolute;left:50%;top:55%;transform:translate(-50%,-50%)"></div>
      <div style="position:absolute;top:40px;left:50%;transform:translateX(-50%);padding:7px 16px;border-radius:999px;
        background:rgba(15,23,42,0.78);border:1.5px solid {accent}88;color:#f8fafc;font-size:17px;font-weight:700;letter-spacing:0.5px;white-space:nowrap">
        {badge_txt}
      </div>
      <div style="position:absolute;inset:0;pointer-events:none;background:radial-gradient(circle,transparent 56%,rgba(2,6,14,.52) 100%)"></div>
    </div></body></html>"""

    cmd = [
        "ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-vcodec", "png", "-r", str(fps),
        "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
            page.set_content(html)
            for f in range(frames):
                sf = (f // step_hold) * step_hold
                t, amp = sf / fps, levels[min(sf, len(levels) - 1)]
                blink = (sf % 76) in (0, 1, 2)
                zoom = round(1.02 + 0.05 * ((sf % max(1, frames)) / max(1, frames)), 3)
                pan_x = round(math.sin(t * 0.8 + idx) * 2.2, 2)
                scene_svg = f'<svg viewBox="0 0 {w} {h}" style="width:100%;height:100%">{_environment_svg(prop_kind, accent, w, h, t, idx)}</svg>'
                if rig_b64 and char_key != "tanpa_karakter":
                    src = rig_b64["blink"] if blink else (rig_b64["talk"] if amp > 0.14 else rig_b64["idle"])
                    rig_html = f'<img src="{src}" style="width:{actor_w}px;filter:drop-shadow(0 20px 24px rgba(0,0,0,.6))"/>'
                else:
                    rig_html = ""
                page.evaluate(
                    """([sceneHtml, rigHtml, panX, sc]) => {
                      document.getElementById('scene-wrap').innerHTML = sceneHtml;
                      document.getElementById('rig-wrap').innerHTML = rigHtml;
                      document.getElementById('cam').style.transform = `translate(${panX}%, 0%) scale(${sc})`;
                    }""",
                    [scene_svg, rig_html, pan_x, zoom],
                )
                proc.stdin.write(page.screenshot(type="png"))
            browser.close()
    finally:
        if proc.stdin:
            proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("Render panggung Chromium gagal")
