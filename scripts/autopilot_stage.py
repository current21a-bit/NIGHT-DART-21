import base64
import html as html_lib
import math
import subprocess
import wave
from autopilot_assets import find_character_rig

THEMES = {
    "fakta_unik": ("#0f1c38", "#27477a", "#fbbf24", "street"),
    "health_talk": ("#0d2b34", "#1f5a66", "#6ee7b7", "desk"),
    "objek_berbicara": ("#1b1233", "#47276b", "#f472b6", "chiller"),
    "cerita_mini": ("#0d172b", "#283b5e", "#38bdf8", "street"),
    "edukasi": ("#142034", "#2e466c", "#a3e635", "desk"),
    "komedi": ("#311515", "#692e24", "#fde047", "street"),
    "misteri_kota": ("#090e1a", "#1d2742", "#f59e0b", "street"),
    "sejarah_kilat": ("#271a11", "#543a24", "#fbbf24", "desk"),
    "kuliner_nusantara": ("#30140e", "#6b2c19", "#fdba74", "cart"),
    "psikologi_harian": ("#161d2e", "#354361", "#c4b5fd", "desk"),
}

FUR = {
    "kucing_kampung": ("#ea7824", "#fed7aa"),
    "maskot_benda": ("#db4d94", "#fbcfe8"),
    "kurir_kota": ("#d99b16", "#1e3a8a"),
    "penjaga_toko": ("#148a63", "#d1fae5"),
    "dokter_santai": ("#cbd5e1", "#0f766e"),
    "pelajar_kepo": ("#4b8fe2", "#dbeafe"),
    "skeleton_lucu": ("#e2e8f0", "#334155"),
    "koki_gerobak": ("#e2e8f0", "#d95d1e"),
    "detektif_malam": ("#7c8ea6", "#1e293b"),
    "tanpa_karakter": ("#3b82f6", "#bae6fd"),
}

STYLE_MODES = {
    "animasi_2d": ("outline", 1, 1.0),
    "animasi_3d": ("glow", 1, 1.0),
    "cinema_3d_depth": ("depth", 1, 1.4),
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


def _short_badge(idx, mood, vo_text):
    words = [w.strip(".,!?\"'") for w in (vo_text or "").split() if len(w.strip(".,!?\"'")) > 3]
    key_words = " · ".join(words[:3]).upper() if words else mood.upper()
    return f"ADEGAN {idx:02d} | {key_words[:34]}"


def _props_svg(kind, accent, vw=720, vh=1280, t=0.0):
    sx = vw / 720.0
    sy = vh / 1280.0
    lamp_glow = 0.22 + 0.08 * math.sin(t * 2.4)
    passer_x = ((t * 58 * sx) % (vw + 160 * sx)) - 80 * sx
    passer_y = vh * 0.63

    if kind == "chiller":
        return (
            f'<rect x="{44*sx:.1f}" y="{140*sy:.1f}" width="{632*sx:.1f}" height="{740*sy:.1f}" rx="20" fill="#0b1324" stroke="#334155" stroke-width="5"/>'
            f'<rect x="{74*sx:.1f}" y="{175*sy:.1f}" width="{270*sx:.1f}" height="{665*sy:.1f}" rx="12" fill="#162238" stroke="{accent}" stroke-opacity="0.45" stroke-width="2"/>'
            f'<rect x="{376*sx:.1f}" y="{175*sy:.1f}" width="{270*sx:.1f}" height="{665*sy:.1f}" rx="12" fill="#162238" stroke="{accent}" stroke-opacity="0.45" stroke-width="2"/>'
            f'<line x1="{74*sx:.1f}" y1="{350*sy:.1f}" x2="{646*sx:.1f}" y2="{350*sy:.1f}" stroke="#64748b" stroke-opacity="0.45" stroke-width="5"/>'
            f'<line x1="{74*sx:.1f}" y1="{530*sy:.1f}" x2="{646*sx:.1f}" y2="{530*sy:.1f}" stroke="#64748b" stroke-opacity="0.45" stroke-width="5"/>'
            f'<rect x="{104*sx:.1f}" y="{270*sy:.1f}" width="{44*sx:.1f}" height="{76*sy:.1f}" rx="8" fill="{accent}" fill-opacity="0.82"/>'
            f'<rect x="{160*sx:.1f}" y="{282*sy:.1f}" width="{42*sx:.1f}" height="{64*sy:.1f}" rx="8" fill="#e2e8f0" fill-opacity="0.85"/>'
            f'<rect x="{214*sx:.1f}" y="{276*sy:.1f}" width="{46*sx:.1f}" height="{70*sy:.1f}" rx="8" fill="#38bdf8" fill-opacity="0.75"/>'
            f'<rect x="{405*sx:.1f}" y="{455*sy:.1f}" width="{48*sx:.1f}" height="{72*sy:.1f}" rx="8" fill="#fbbf24" fill-opacity="0.78"/>'
            f'<rect x="{465*sx:.1f}" y="{462*sy:.1f}" width="{44*sx:.1f}" height="{65*sy:.1f}" rx="8" fill="#f87171" fill-opacity="0.75"/>'
        )
    if kind == "desk":
        return (
            f'<line x1="{360*sx:.1f}" y1="0" x2="{360*sx:.1f}" y2="{150*sy:.1f}" stroke="#64748b" stroke-width="4"/>'
            f'<polygon points="{320*sx:.1f},{150*sy:.1f} {400*sx:.1f},{150*sy:.1f} {455*sx:.1f},{210*sy:.1f} {265*sx:.1f},{210*sy:.1f}" fill="#334155" stroke="{accent}" stroke-width="2"/>'
            f'<ellipse cx="{360*sx:.1f}" cy="{320*sy:.1f}" rx="{220*sx:.1f}" ry="{160*sy:.1f}" fill="{accent}" fill-opacity="{lamp_glow:.2f}"/>'
            f'<rect x="{24*sx:.1f}" y="{835*sy:.1f}" width="{672*sx:.1f}" height="{255*sy:.1f}" rx="18" fill="#292018" stroke="#443527" stroke-width="3"/>'
            f'<rect x="{95*sx:.1f}" y="{755*sy:.1f}" width="{135*sx:.1f}" height="{80*sy:.1f}" rx="8" fill="#f8fafc" fill-opacity="0.9"/>'
            f'<rect x="{485*sx:.1f}" y="{735*sy:.1f}" width="{82*sx:.1f}" height="{100*sy:.1f}" rx="12" fill="#e2e8f0" stroke="#94a3b8" stroke-width="2"/>'
        )
    if kind == "cart":
        return (
            f'<path d="M{55*sx:.1f},{230*sy:.1f} L{665*sx:.1f},{230*sy:.1f} L{640*sx:.1f},{315*sy:.1f} L{80*sx:.1f},{315*sy:.1f} Z" fill="{accent}" fill-opacity="0.86"/>'
            f'<rect x="{92*sx:.1f}" y="{315*sy:.1f}" width="{14*sx:.1f}" height="{570*sy:.1f}" fill="#475569"/>'
            f'<rect x="{614*sx:.1f}" y="{315*sy:.1f}" width="{14*sx:.1f}" height="{570*sy:.1f}" fill="#475569"/>'
            f'<line x1="{520*sx:.1f}" y1="{230*sy:.1f}" x2="{520*sx:.1f}" y2="{275*sy:.1f}" stroke="#cbd5e1" stroke-width="3"/>'
            f'<circle cx="{520*sx:.1f}" cy="{292*sy:.1f}" r="{18*min(sx,sy):.1f}" fill="#fef08a" fill-opacity="{lamp_glow + 0.35:.2f}"/>'
            f'<circle cx="{520*sx:.1f}" cy="{292*sy:.1f}" r="{68*min(sx,sy):.1f}" fill="#fde047" fill-opacity="{lamp_glow * 0.6:.2f}"/>'
            f'<rect x="{52*sx:.1f}" y="{830*sy:.1f}" width="{616*sx:.1f}" height="{230*sy:.1f}" rx="18" fill="#292524" stroke="#57534e" stroke-width="3"/>'
        )
    return (
        f'<rect x="{42*sx:.1f}" y="{180*sy:.1f}" width="{636*sx:.1f}" height="{690*sy:.1f}" rx="16" fill="#0f1b2e" stroke="#475569" stroke-width="4"/>'
        f'<line x1="{360*sx:.1f}" y1="{180*sy:.1f}" x2="{360*sx:.1f}" y2="{870*sy:.1f}" stroke="#334155" stroke-width="5"/>'
        f'<line x1="{42*sx:.1f}" y1="{430*sy:.1f}" x2="{678*sx:.1f}" y2="{430*sy:.1f}" stroke="#334155" stroke-width="4"/>'
        f'<circle cx="{145*sx:.1f}" cy="{265*sy:.1f}" r="{22*min(sx,sy):.1f}" fill="#fef08a" fill-opacity="{lamp_glow + 0.35:.2f}"/>'
        f'<circle cx="{145*sx:.1f}" cy="{265*sy:.1f}" r="{85*min(sx,sy):.1f}" fill="#fde047" fill-opacity="{lamp_glow * 0.55:.2f}"/>'
        f'<circle cx="{575*sx:.1f}" cy="{265*sy:.1f}" r="{22*min(sx,sy):.1f}" fill="#fef08a" fill-opacity="{lamp_glow + 0.35:.2f}"/>'
        f'<circle cx="{575*sx:.1f}" cy="{265*sy:.1f}" r="{85*min(sx,sy):.1f}" fill="#fde047" fill-opacity="{lamp_glow * 0.55:.2f}"/>'
        f'<g transform="translate({passer_x:.1f},{passer_y:.1f})" opacity="0.34">'
        f'<circle cx="0" cy="-42" r="11" fill="#94a3b8"/>'
        f'<path d="M-13,-26 L13,-26 L17,22 L-17,22 Z" fill="#64748b"/>'
        f'</g>'
        f'<rect x="{58*sx:.1f}" y="{755*sy:.1f}" width="{165*sx:.1f}" height="{115*sy:.1f}" rx="8" fill="#1e293b" stroke="{accent}" stroke-opacity="0.35" stroke-width="2"/>'
        f'<rect x="{495*sx:.1f}" y="{755*sy:.1f}" width="{165*sx:.1f}" height="{115*sy:.1f}" rx="8" fill="#1e293b" stroke="{accent}" stroke-opacity="0.35" stroke-width="2"/>'
    )


def _actor_svg(char_key, accent, amp, blink, t, mood="jelas"):
    skin, shirt = FUR.get(char_key, ("#e2c7a8", "#3b82f6"))
    mouth_h = 5 + int(amp * 24)
    mouth_w = 26 + int(amp * 16)
    eye_scale = 0.10 if blink else 1.0
    px = round(math.sin(t * 2.0) * 4.5, 1)
    py = round(math.cos(t * 1.4) * 2.5, 1)

    arm_l_rot = round(-14 + math.sin(t * 2.6 + amp * 3.0) * 12, 1)
    arm_r_rot = round(16 - math.cos(t * 2.8 + amp * 3.2) * 15, 1)

    brow_l = -42
    brow_r = -42
    brow_tilt = 0
    if mood in ("tegang", "punch"):
        brow_tilt = 9
    elif mood in ("penasaran", "hook"):
        brow_l = -47
        brow_r = -41

    if char_key == "kucing_kampung":
        accessory = (
            f'<polygon points="-82,-76 -54,-154 -16,-98" fill="{skin}"/>'
            f'<polygon points="82,-76 54,-154 16,-98" fill="{skin}"/>'
            f'<line x1="-102" y1="-4" x2="-54" y2="2" stroke="#f8fafc" stroke-width="3" stroke-linecap="round"/>'
            f'<line x1="102" y1="-4" x2="54" y2="2" stroke="#f8fafc" stroke-width="3" stroke-linecap="round"/>'
        )
    elif char_key == "penjaga_toko":
        accessory = (
            f'<path d="M-66,94 L66,94 L56,262 L-56,262 Z" fill="#1e293b" stroke="{accent}" stroke-opacity="0.7" stroke-width="2.5"/>'
            f'<path d="M-92,-48 C-92,-104 92,-104 92,-48 L92,-24 L-92,-24 Z" fill="#1e293b"/>'
        )
    elif char_key == "dokter_santai":
        accessory = (
            f'<path d="M-104,76 L-22,262 L22,262 L104,76 Z" fill="#f8fafc" fill-opacity="0.95"/>'
            f'<path d="M-38,112 C-38,152 38,152 38,112" fill="none" stroke="#334155" stroke-width="4.5"/>'
        )
    elif char_key == "pelajar_kepo":
        accessory = (
            f'<rect x="-62" y="-42" width="44" height="32" rx="7" fill="rgba(255,255,255,0.14)" stroke="#f8fafc" stroke-width="3.5"/>'
            f'<rect x="18" y="-42" width="44" height="32" rx="7" fill="rgba(255,255,255,0.14)" stroke="#f8fafc" stroke-width="3.5"/>'
            f'<line x1="-18" y1="-26" x2="18" y2="-26" stroke="#f8fafc" stroke-width="3.5"/>'
            f'<path d="M-92,-48 C-92,-106 92,-106 92,-48 L92,-22 L-92,-22 Z" fill="#1e293b"/>'
        )
    elif char_key == "koki_gerobak":
        accessory = (
            f'<ellipse cx="0" cy="-124" rx="68" ry="34" fill="#ffffff" stroke="#cbd5e1" stroke-width="3"/>'
            f'<rect x="-58" y="-102" width="116" height="18" rx="6" fill="#f8fafc"/>'
        )
    elif char_key == "detektif_malam":
        accessory = (
            f'<polygon points="-92,-86 0,-132 92,-86" fill="#1e293b" stroke="{accent}" stroke-width="2.5"/>'
            f'<rect x="-100" y="-90" width="200" height="13" rx="6" fill="#0f172a"/>'
        )
    elif char_key == "kurir_kota":
        accessory = (
            f'<path d="M-94,-24 A94,90 0 0,1 94,-24 Z" fill="#eab308" stroke="#0f172a" stroke-width="3.5"/>'
            f'<rect x="-82" y="-28" width="164" height="13" rx="6" fill="#0f172a"/>'
        )
    else:
        accessory = (
            f'<path d="M-90,-48 C-90,-102 90,-102 90,-48 L90,-24 L-90,-24 Z" fill="#1e293b"/>'
        )

    return f"""
    <svg viewBox="-240 -220 480 560" width="480" height="560">
      <defs>
        <radialGradient id="skinGrad" cx="38%" cy="30%" r="72%">
          <stop offset="0%" stop-color="{skin}"/>
          <stop offset="100%" stop-color="#b8926a"/>
        </radialGradient>
        <radialGradient id="shirtGrad" cx="40%" cy="25%" r="75%">
          <stop offset="0%" stop-color="{shirt}"/>
          <stop offset="100%" stop-color="#0f172a"/>
        </radialGradient>
      </defs>
      <ellipse cx="0" cy="296" rx="130" ry="22" fill="#020617" fill-opacity="0.65"/>
      <g transform="translate(-104,116) rotate({arm_l_rot})">
        <rect x="-18" y="0" width="36" height="114" rx="18" fill="url(#shirtGrad)"/>
        <circle cx="0" cy="118" r="15" fill="url(#skinGrad)"/>
      </g>
      <g transform="translate(104,116) rotate({arm_r_rot})">
        <rect x="-18" y="0" width="36" height="114" rx="18" fill="url(#shirtGrad)"/>
        <circle cx="0" cy="118" r="15" fill="url(#skinGrad)"/>
      </g>
      <path d="M-104,274 L-94,112 C-94,82 -42,72 0,72 C42,72 94,82 94,112 L104,274 Z" fill="url(#shirtGrad)" stroke="{accent}" stroke-opacity="0.35" stroke-width="2.5"/>
      <rect x="-24" y="54" width="48" height="32" rx="12" fill="url(#skinGrad)"/>
      <ellipse cx="0" cy="-12" rx="88" ry="92" fill="url(#skinGrad)" stroke="#0f172a" stroke-opacity="0.25" stroke-width="2"/>
      <ellipse cx="-88" cy="-10" rx="13" ry="22" fill="url(#skinGrad)"/>
      <ellipse cx="88" cy="-10" rx="13" ry="22" fill="url(#skinGrad)"/>
      {accessory}
      <line x1="-54" y1="{brow_l}" x2="-18" y2="{brow_l + brow_tilt}" stroke="#1e293b" stroke-width="4.5" stroke-linecap="round"/>
      <line x1="54" y1="{brow_l}" x2="18" y2="{brow_r + brow_tilt}" stroke="#1e293b" stroke-width="4.5" stroke-linecap="round"/>
      <g transform="translate(-34,-22) scale(1,{eye_scale})">
        <ellipse cx="0" cy="0" rx="17" ry="18" fill="#ffffff"/>
        <circle cx="{px}" cy="{py}" r="8.5" fill="#0f172a"/>
        <circle cx="{px - 2.5}" cy="{py - 3}" r="3" fill="#ffffff"/>
      </g>
      <g transform="translate(34,-22) scale(1,{eye_scale})">
        <ellipse cx="0" cy="0" rx="17" ry="18" fill="#ffffff"/>
        <circle cx="{px}" cy="{py}" r="8.5" fill="#0f172a"/>
        <circle cx="{px - 2.5}" cy="{py - 3}" r="3" fill="#ffffff"/>
      </g>
      <path d="M0,-12 L-5,8 L4,10" fill="none" stroke="#8a6544" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
      <rect x="{-mouth_w / 2:.1f}" y="24" width="{mouth_w:.1f}" height="{mouth_h}" rx="10" fill="#4c1d24" stroke="#fda4af" stroke-opacity="0.3" stroke-width="1.5"/>
    </svg>"""


def _shot_transform(shot, idx):
    s = str(shot).lower()
    if "extreme" in s:
        return 1.18, -2, 4
    if "close" in s:
        return 1.11, -2.5 if idx % 2 else 2.5, 2.5
    if "over" in s:
        return 1.07, -5 if idx % 2 else 5, 1.5
    if "wide" in s:
        return 0.97, 4 if idx % 2 else -4, -1
    return 1.02, 2.5 if idx % 2 else -2.5, 0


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
    look, step_hold, drift_mult = STYLE_MODES.get(style_key, ("glow", 1, 1.0))
    fx = {
        "pixel": "image-rendering:pixelated;filter:contrast(1.15) saturate(1.12);",
        "silhouette": "filter:contrast(1.22) brightness(0.94);",
        "soft": "filter:saturate(0.88) contrast(0.96);",
        "halftone": "filter:contrast(1.18);",
    }.get(look, "")
    actor_fx = f"filter:brightness(0.28) drop-shadow(0 0 22px {accent});" if look == "silhouette" else ""

    frames = max(12, int(round(dur * fps)))
    levels = _envelope(wav_path, frames, fps)
    rig = find_character_rig(char_key)
    rig_b64 = {k: _b64(v) for k, v in rig.items()} if rig else None
    scale, tx, ty = _shot_transform(shot, idx)
    actor_w = int(min(w, h) * 0.52)
    badge_txt = html_lib.escape(_short_badge(idx, mood, vo_text))

    html = f"""<!doctype html><html><body style="margin:0;overflow:hidden;background:{top_c};font-family:'DejaVu Sans',sans-serif">
    <div id="cam" style="position:relative;width:{w}px;height:{h}px;transform-origin:50% 42%;{fx}
      background:radial-gradient(circle at 50% 26%, {bot_c}, {top_c} 72%, #060a12)">
      <div id="props-wrap" style="position:absolute;inset:0;width:100%;height:100%"></div>
      <div style="position:absolute;left:0;right:0;bottom:0;height:26%;background:linear-gradient(180deg,#111827,#060913);border-top:2.5px solid {accent}55"></div>
      <div id="actor" style="position:absolute;left:50%;top:43%;transform:translate(-50%,-50%);{actor_fx}"></div>
      <div style="position:absolute;top:40px;left:50%;transform:translateX(-50%);padding:7px 16px;border-radius:999px;
        background:rgba(15,23,42,0.74);border:1.5px solid {accent}88;color:#f8fafc;font-size:17px;font-weight:700;letter-spacing:0.5px;white-space:nowrap">
        {badge_txt}
      </div>
      <div style="position:absolute;inset:0;pointer-events:none;background:radial-gradient(circle,transparent 58%,rgba(2,6,14,.50) 100%)"></div>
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
                bob = round(math.sin(t * 2.8) * 5 - amp * 7, 1)
                tilt = round(math.sin(t * 1.7 + idx) * 1.6, 2)
                drift = round((t / max(0.1, dur) - 0.5) * 2.2 * drift_mult, 2)
                props_svg = f'<svg viewBox="0 0 {w} {h}" style="width:100%;height:100%">{_props_svg(prop_kind, accent, w, h, t)}</svg>'
                if rig_b64:
                    src = rig_b64["blink"] if blink else (rig_b64["talk"] if amp > 0.16 else rig_b64["idle"])
                    body_html = f'<img src="{src}" style="width:{actor_w}px;filter:drop-shadow(0 24px 28px rgba(0,0,0,.55))"/>'
                else:
                    body_html = _actor_svg(char_key, accent, amp, blink, t, mood)
                page.evaluate(
                    """([propsHtml, bodyHtml, tx, ty, sc, bob, tilt]) => {
                      document.getElementById('props-wrap').innerHTML = propsHtml;
                      document.getElementById('cam').style.transform = `translate(${tx}%, ${ty}%) scale(${sc})`;
                      const a = document.getElementById('actor');
                      a.innerHTML = bodyHtml;
                      a.style.transform = `translate(-50%, calc(-50% + ${bob}px)) rotate(${tilt}deg)`;
                    }""",
                    [props_svg, body_html, tx + drift, ty, scale, bob, tilt],
                )
                proc.stdin.write(page.screenshot(type="png"))
            browser.close()
    finally:
        if proc.stdin:
            proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("Render panggung Chromium gagal")
