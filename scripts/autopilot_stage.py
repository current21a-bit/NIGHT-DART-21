import base64
import math
import subprocess
import wave
from autopilot_assets import find_character_rig

THEMES = {
    "fakta_unik": ("#13203d", "#2c4a7c", "#fbbf24", "street"),
    "health_talk": ("#0e2f38", "#205d68", "#6ee7b7", "desk"),
    "objek_berbicara": ("#1f1438", "#4d2b73", "#f472b6", "chiller"),
    "cerita_mini": ("#101a2e", "#2d3f63", "#38bdf8", "street"),
    "edukasi": ("#162238", "#314970", "#a3e635", "desk"),
    "komedi": ("#361717", "#6f3126", "#fde047", "street"),
    "misteri_kota": ("#0b101d", "#202b47", "#f59e0b", "street"),
    "sejarah_kilat": ("#2b1d13", "#5c4028", "#fbbf24", "desk"),
    "kuliner_nusantara": ("#361610", "#73301c", "#fdba74", "cart"),
    "psikologi_harian": ("#182032", "#3a4866", "#c4b5fd", "desk"),
}

FUR = {
    "kucing_kampung": ("#f97316", "#fed7aa"),
    "maskot_benda": ("#ec4899", "#fbcfe8"),
    "kurir_kota": ("#eab308", "#1e3a8a"),
    "penjaga_toko": ("#10b981", "#d1fae5"),
    "dokter_santai": ("#e2e8f0", "#0f766e"),
    "pelajar_kepo": ("#60a5fa", "#dbeafe"),
    "skeleton_lucu": ("#f1f5f9", "#334155"),
    "koki_gerobak": ("#f8fafc", "#ea580c"),
    "detektif_malam": ("#94a3b8", "#1e293b"),
    "tanpa_karakter": ("#38bdf8", "#bae6fd"),
}

STYLE_MODES = {
    "animasi_2d": ("outline", 1, 1.0),
    "animasi_3d": ("glow", 1, 1.0),
    "cinema_3d_depth": ("depth", 1, 1.5),
    "anime_malam": ("outline", 1, 1.15),
    "komik_tegas": ("halftone", 1, 1.0),
    "stopmotion_kertas": ("paper", 3, 1.0),
    "claymation": ("glow", 2, 1.0),
    "voxel_3d": ("grid", 2, 1.0),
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
        cur = (
            min(1.0, (sum(abs(s) for s in samples) / max(1, len(samples))) / 6000.0)
            if samples
            else 0.0
        )
        prev = prev * 0.45 + cur * 0.55
        vals.append(prev)
    return vals


def _b64(path):
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _props_svg(kind, accent, vw=720, vh=1280):
    sx = vw / 720.0
    sy = vh / 1280.0
    if kind == "chiller":
        return (
            f'<rect x="{52*sx:.1f}" y="{170*sy:.1f}" width="{616*sx:.1f}" height="{710*sy:.1f}" rx="28" fill="#0f172a" stroke="{accent}" stroke-opacity="0.45" stroke-width="4"/>'
            f'<rect x="{86*sx:.1f}" y="{210*sy:.1f}" width="{262*sx:.1f}" height="{630*sy:.1f}" rx="16" fill="#1e293b" fill-opacity="0.85"/>'
            f'<rect x="{372*sx:.1f}" y="{210*sy:.1f}" width="{262*sx:.1f}" height="{630*sy:.1f}" rx="16" fill="#1e293b" fill-opacity="0.85"/>'
            f'<line x1="{86*sx:.1f}" y1="{390*sy:.1f}" x2="{634*sx:.1f}" y2="{390*sy:.1f}" stroke="#94a3b8" stroke-opacity="0.35" stroke-width="6"/>'
            f'<line x1="{86*sx:.1f}" y1="{570*sy:.1f}" x2="{634*sx:.1f}" y2="{570*sy:.1f}" stroke="#94a3b8" stroke-opacity="0.35" stroke-width="6"/>'
            f'<rect x="{115*sx:.1f}" y="{305*sy:.1f}" width="{52*sx:.1f}" height="{82*sy:.1f}" rx="10" fill="{accent}" fill-opacity="0.75"/>'
            f'<rect x="{182*sx:.1f}" y="{320*sy:.1f}" width="{48*sx:.1f}" height="{67*sy:.1f}" rx="10" fill="#e2e8f0" fill-opacity="0.8"/>'
        )
    if kind == "desk":
        return (
            f'<ellipse cx="{540*sx:.1f}" cy="{280*sy:.1f}" rx="{160*sx:.1f}" ry="{120*sy:.1f}" fill="{accent}" fill-opacity="0.22"/>'
            f'<rect x="{40*sx:.1f}" y="{840*sy:.1f}" width="{640*sx:.1f}" height="{240*sy:.1f}" rx="22" fill="#1e1b18"/>'
            f'<rect x="{470*sx:.1f}" y="{690*sy:.1f}" width="{130*sx:.1f}" height="{150*sy:.1f}" rx="14" fill="#334155" stroke="{accent}" stroke-width="3"/>'
        )
    if kind == "cart":
        return (
            f'<rect x="{70*sx:.1f}" y="{220*sy:.1f}" width="{580*sx:.1f}" height="{88*sy:.1f}" rx="18" fill="{accent}" fill-opacity="0.82"/>'
            f'<rect x="{95*sx:.1f}" y="{308*sy:.1f}" width="{16*sx:.1f}" height="{580*sy:.1f}" fill="#475569"/>'
            f'<rect x="{609*sx:.1f}" y="{308*sy:.1f}" width="{16*sx:.1f}" height="{580*sy:.1f}" fill="#475569"/>'
            f'<rect x="{60*sx:.1f}" y="{830*sy:.1f}" width="{600*sx:.1f}" height="{220*sy:.1f}" rx="20" fill="#292524"/>'
        )
    return (
        f'<circle cx="{150*sx:.1f}" cy="{260*sy:.1f}" r="{95*min(sx,sy):.1f}" fill="{accent}" fill-opacity="0.20"/>'
        f'<circle cx="{575*sx:.1f}" cy="{340*sy:.1f}" r="{120*min(sx,sy):.1f}" fill="{accent}" fill-opacity="0.16"/>'
        f'<rect x="{48*sx:.1f}" y="{420*sy:.1f}" width="{175*sx:.1f}" height="{470*sy:.1f}" rx="14" fill="#0f172a" fill-opacity="0.82"/>'
        f'<rect x="{495*sx:.1f}" y="{370*sy:.1f}" width="{180*sx:.1f}" height="{520*sy:.1f}" rx="14" fill="#0f172a" fill-opacity="0.82"/>'
    )


def _actor_svg(char_key, accent, amp, blink, t):
    main, sub = FUR.get(char_key, ("#38bdf8", "#bae6fd"))
    mouth_h = 8 + int(amp * 34)
    eye_scale = 0.12 if blink else 1.0
    px = round(math.sin(t * 1.6) * 5, 1)
    ears = (
        f'<polygon points="-86,-78 -56,-162 -16,-102" fill="{main}"/>'
        f'<polygon points="86,-78 56,-162 16,-102" fill="{main}"/>'
        if char_key == "kucing_kampung"
        else ""
    )
    return f"""
    <svg viewBox="-220 -200 440 520" width="440" height="520">
      <defs>
        <radialGradient id="fur" cx="35%" cy="28%" r="72%">
          <stop offset="0%" stop-color="{sub}"/>
          <stop offset="55%" stop-color="{main}"/>
          <stop offset="100%" stop-color="#0f172a"/>
        </radialGradient>
      </defs>
      <ellipse cx="0" cy="282" rx="126" ry="22" fill="#020617" fill-opacity="0.62"/>
      <rect x="-112" y="64" width="224" height="205" rx="76" fill="url(#fur)" stroke="{accent}" stroke-opacity="0.45" stroke-width="4"/>
      {ears}
      <ellipse cx="0" cy="-12" rx="104" ry="96" fill="url(#fur)" stroke="{accent}" stroke-opacity="0.55" stroke-width="4"/>
      <g transform="translate(-38,-24) scale(1,{eye_scale})">
        <ellipse cx="0" cy="0" rx="20" ry="22" fill="#fff"/>
        <circle cx="{px}" cy="1" r="10" fill="#0f172a"/>
        <circle cx="{px - 3}" cy="-4" r="3.5" fill="#fff"/>
      </g>
      <g transform="translate(38,-24) scale(1,{eye_scale})">
        <ellipse cx="0" cy="0" rx="20" ry="22" fill="#fff"/>
        <circle cx="{px}" cy="1" r="10" fill="#0f172a"/>
        <circle cx="{px - 3}" cy="-4" r="3.5" fill="#fff"/>
      </g>
      <rect x="-26" y="24" width="52" height="{mouth_h}" rx="12" fill="#1e101c"/>
    </svg>"""


def _shot_transform(shot, idx):
    s = str(shot).lower()
    if "extreme" in s:
        return 1.38, -2, 8
    if "close" in s:
        return 1.22, -4 if idx % 2 else 4, 4
    if "over" in s:
        return 1.14, -11 if idx % 2 else 11, 2
    if "wide" in s:
        return 0.94, 8 if idx % 2 else -8, -2
    return 1.05, 5 if idx % 2 else -5, 0


def render_actor_clip(preset_key, style_key, char_key, idx, dur, w, h, fps, wav_path, out_mp4, shot="medium"):
    from playwright.sync_api import sync_playwright

    top_c, bot_c, accent, prop_kind = THEMES.get(preset_key, THEMES["fakta_unik"])
    look, step_hold, drift_mult = STYLE_MODES.get(style_key, ("glow", 1, 1.0))
    fx = {
        "pixel": "image-rendering:pixelated;filter:contrast(1.18) saturate(1.15);",
        "silhouette": "filter:contrast(1.35) brightness(0.82);",
        "soft": "filter:saturate(0.82) contrast(0.94);",
        "halftone": "filter:contrast(1.22);",
    }.get(look, "")
    actor_fx = f"filter:brightness(0.12) drop-shadow(0 0 22px {accent});" if look == "silhouette" else ""

    frames = max(12, int(round(dur * fps)))
    levels = _envelope(wav_path, frames, fps)
    rig = find_character_rig(char_key)
    rig_b64 = {k: _b64(v) for k, v in rig.items()} if rig else None
    scale, tx, ty = _shot_transform(shot, idx)
    actor_w = int(min(w, h) * 0.56)

    html = f"""<!doctype html><html><body style="margin:0;overflow:hidden;background:{top_c}">
    <div id="cam" style="position:relative;width:{w}px;height:{h}px;transform-origin:50% 42%;{fx}
      background:radial-gradient(circle at 50% 28%, {bot_c}, {top_c} 70%, #070b14)">
      <svg viewBox="0 0 {w} {h}" style="position:absolute;inset:0;width:100%;height:100%">{_props_svg(prop_kind, accent, w, h)}</svg>
      <div style="position:absolute;left:0;right:0;bottom:0;height:28%;background:linear-gradient(180deg,#0b1120,#050811);border-top:3px solid {accent}66"></div>
      <div id="actor" style="position:absolute;left:50%;top:44%;transform:translate(-50%,-50%);{actor_fx}"></div>
      <div style="position:absolute;inset:0;pointer-events:none;background:radial-gradient(circle,transparent 52%,rgba(2,6,14,.62) 100%)"></div>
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
                blink = (sf % 72) in (0, 1, 2)
                bob = round(math.sin(t * 3.6) * 8 - amp * 10, 1)
                tilt = round(math.sin(t * 2.1 + idx) * 2.2, 2)
                drift = round((t / max(0.1, dur) - 0.5) * 4.0 * drift_mult, 2)
                if rig_b64:
                    src = rig_b64["blink"] if blink else (rig_b64["talk"] if amp > 0.16 else rig_b64["idle"])
                    body_html = f'<img src="{src}" style="width:{actor_w}px;filter:drop-shadow(0 24px 28px rgba(0,0,0,.55))"/>'
                else:
                    body_html = _actor_svg(char_key, accent, amp, blink, t)
                page.evaluate(
                    """([html, tx, ty, sc, bob, tilt]) => {
                      document.getElementById('cam').style.transform = `translate(${tx}%, ${ty}%) scale(${sc})`;
                      const a = document.getElementById('actor');
                      a.innerHTML = html;
                      a.style.transform = `translate(-50%, calc(-50% + ${bob}px)) rotate(${tilt}deg)`;
                    }""",
                    [body_html, tx + drift, ty, scale, bob, tilt],
                )
                proc.stdin.write(page.screenshot(type="png"))
            browser.close()
    finally:
        if proc.stdin:
            proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("Render panggung Chromium gagal")
