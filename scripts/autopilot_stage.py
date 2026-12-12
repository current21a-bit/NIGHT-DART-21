import base64
import html as html_lib
import math
import subprocess
import wave
from autopilot_assets import find_character_rig

THEMES = {
    "fakta_unik": ("#071022", "#172d52", "#fbbf24", "street"),
    "health_talk": ("#071e26", "#133d47", "#6ee7b7", "desk"),
    "objek_berbicara": ("#120a24", "#2e184a", "#f472b6", "chiller"),
    "cerita_mini": ("#070e1c", "#162642", "#38bdf8", "street"),
    "edukasi": ("#0c1424", "#1b2e4a", "#a3e635", "desk"),
    "komedi": ("#210d0d", "#471c15", "#fde047", "street"),
    "misteri_kota": ("#050811", "#10182b", "#f59e0b", "street"),
    "sejarah_kilat": ("#1a100a", "#382516", "#fbbf24", "desk"),
    "kuliner_nusantara": ("#210c08", "#471a10", "#fdba74", "cart"),
    "psikologi_harian": ("#0e121f", "#202a40", "#c4b5fd", "desk"),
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


def _cinematic_backdrop_svg(accent, vw, vh, t, idx):
    sx = vw / 720.0
    sy = vh / 1280.0
    parts = []
    # Cahaya bokeh lembut & garis horizon dinamis tanpa kotak kosong yang kaku
    for i in range(7):
        bx = ((i * 125 + idx * 70 + math.sin(t * 0.6 + i) * 35) % (vw + 160 * sx)) - 80 * sx
        by = (220 + ((i * 137 + idx * 83) % 680)) * sy + math.cos(t * 0.8 + i) * 18 * sy
        br = (26 + (i % 4) * 18) * min(sx, sy)
        op = 0.08 + 0.06 * math.sin(t * 1.5 + i)
        parts.append(
            f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{br:.1f}" fill="{accent}" fill-opacity="{op:.3f}"/>'
        )
    # Siluet kota berlapis halus di bagian bawah
    parts.append(
        f'<path d="M0,{860*sy:.1f} L{140*sx:.1f},{760*sy:.1f} L{260*sx:.1f},{810*sy:.1f} '
        f'L{420*sx:.1f},{720*sy:.1f} L{580*sx:.1f},{790*sy:.1f} L{720*sx:.1f},{745*sy:.1f} '
        f'L{720*sx:.1f},{1280*sy:.1f} L0,{1280*sy:.1f} Z" fill="#050914" fill-opacity="0.88"/>'
    )
    parts.append(
        f'<line x1="0" y1="{980*sy:.1f}" x2="{vw}" y2="{980*sy:.1f}" '
        f'stroke="{accent}" stroke-opacity="0.35" stroke-width="2"/>'
    )
    return "".join(parts)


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

    top_c, bot_c, accent, _ = THEMES.get(preset_key, THEMES["fakta_unik"])
    frames = max(12, int(round(dur * fps)))
    levels = _envelope(wav_path, frames, fps)
    rig = find_character_rig(char_key)
    rig_b64 = {k: _b64(v) for k, v in rig.items()} if rig else None
    actor_w = int(min(w, h) * 0.40)
    badge_txt = html_lib.escape(_short_badge(idx, mood, vo_text))

    html = f"""<!doctype html><html><body style="margin:0;overflow:hidden;background:{top_c};font-family:'DejaVu Sans',sans-serif">
    <div id="cam" style="position:relative;width:{w}px;height:{h}px;transform-origin:50% 50%;
      background:radial-gradient(circle at 50% 34%, {bot_c}, {top_c} 75%, #03060c 100%)">
      <div id="scene-wrap" style="position:absolute;inset:0;width:100%;height:100%"></div>
      <div id="rig-wrap" style="position:absolute;left:50%;top:54%;transform:translate(-50%,-50%)"></div>
      <div style="position:absolute;top:40px;left:50%;transform:translateX(-50%);padding:7px 16px;border-radius:999px;
        background:rgba(15,23,42,0.78);border:1.5px solid {accent}88;color:#f8fafc;font-size:17px;font-weight:700;letter-spacing:0.5px;white-space:nowrap">
        {badge_txt}
      </div>
      <div style="position:absolute;inset:0;pointer-events:none;background:radial-gradient(circle,transparent 54%,rgba(2,6,14,.58) 100%)"></div>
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
                t = f / fps
                amp = levels[min(f, len(levels) - 1)]
                blink = (f % 76) in (0, 1, 2)
                zoom = round(1.02 + 0.06 * (f / max(1, frames - 1)), 3)
                pan_x = round(math.sin(t * 0.7 + idx) * 2.5, 2)
                scene_svg = f'<svg viewBox="0 0 {w} {h}" style="width:100%;height:100%">{_cinematic_backdrop_svg(accent, w, h, t, idx)}</svg>'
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
