import shutil
import subprocess
from pathlib import Path

from autopilot_assets import mix_bgm
from autopilot_media import escape_sub_path, probe_json


def probe_duration(media_path):
    p = Path(media_path)
    if not p.exists():
        return 0.0
    try:
        info = probe_json(p, show_streams=True)
        fmt_dur = info.get("format", {}).get("duration")
        if fmt_dur is not None:
            val = float(fmt_dur)
            if val > 0:
                return val
        for st in info.get("streams") or []:
            st_dur = st.get("duration")
            if st_dur is not None:
                val = float(st_dur)
                if val > 0:
                    return val
    except Exception:
        pass
    return 0.0


def fit_audio_to_duration(src_audio, target_dur, dst_wav):
    src_p = Path(src_audio)
    dst_p = Path(dst_wav)
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    dur = max(0.5, float(target_dur or 1.0))

    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(src_p),
        "-af",
        f"apad=pad_dur={dur + 0.5},atrim=0:{dur},asetpts=PTS-STARTPTS",
        "-ar",
        "44100",
        "-ac",
        "1",
        str(dst_p),
    ]
    subprocess.run(cmd, check=True)
    return dst_p


def mix_voice_and_bgm(video_in, voice_wav, bgm_wav, dur, out_mp4):
    vid_p = Path(video_in)
    out_p = Path(out_mp4)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    target_dur = max(0.5, float(dur or probe_duration(voice_wav) or 1.0))

    mixed_wav = out_p.with_suffix(".mixed.wav")
    mix_bgm(voice_wav, bgm_wav, mixed_wav, dur=target_dur, bgm_volume=0.10)

    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(vid_p),
        "-i",
        str(mixed_wav),
        "-t",
        str(target_dur),
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        str(out_p),
    ]
    try:
        subprocess.run(cmd, check=True)
    finally:
        mixed_wav.unlink(missing_ok=True)
    return out_p


def pan_zoom_still(
    img_path,
    dur,
    w,
    h,
    fps,
    out_mp4,
    z_start=1.0,
    z_end=1.08,
    pan_x=0.0,
    pan_y=0.0,
    motion_name="zoom_in",
):
    out_p = Path(out_mp4)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    d = max(0.4, float(dur or 1.0))
    frames = max(6, int(round(d * fps)))

    # Gerak halus via scale + crop dinamis agar tidak bergetar seperti zoompan lama
    scale_w = int(w * 1.25)
    scale_h = int(h * 1.25)
    max_dx = max(0, (scale_w - w) // 2)
    max_dy = max(0, (scale_h - h) // 2)

    cx = max_dx + int(max_dx * max(-0.8, min(0.8, pan_x)))
    cy = max_dy + int(max_dy * max(-0.8, min(0.8, pan_y)))

    if motion_name == "pan_right":
        x_expr = f"max(0,min({scale_w - w},{max(0, cx - max_dx // 2)} + ({max_dx})*t/{d}))"
        y_expr = f"{cy}"
    elif motion_name == "pan_left":
        x_expr = f"max(0,min({scale_w - w},{min(scale_w - w, cx + max_dx // 2)} - ({max_dx})*t/{d}))"
        y_expr = f"{cy}"
    else:
        x_expr = f"{max(0, min(scale_w - w, cx - w // 2))}"
        y_expr = f"{max(0, min(scale_h - h, cy - h // 2))}"

    zf = f"if(eq(on,0),{z_start},{z_start}+({z_end - z_start})*on/{max(1, frames - 1)})"
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h},setsar=1,"
        f"scale={scale_w}:{scale_h}:flags=lanczos,"
        f"crop={w}:{h}:x='{x_expr}':y='{y_expr}',"
        f"zoompan=z='{zf}':d=1:s={w}x{h}:fps={fps},setsar=1"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-loop",
        "1",
        "-i",
        str(img_path),
        "-t",
        str(d),
        "-vf",
        vf,
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-movflags",
        "+faststart",
        str(out_p),
    ]
    subprocess.run(cmd, check=True)
    return out_p


def normalize_video_clip(src_mp4, dur, w, h, fps, dst_mp4):
    dst_p = Path(dst_mp4)
    dst_p.parent.mkdir(parents=True, exist_ok=True)
    d = max(0.4, float(dur or probe_duration(src_mp4) or 1.0))

    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=#071022,"
        f"fps={fps},format=yuv420p,setsar=1"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(src_mp4),
        "-t",
        str(d),
        "-vf",
        vf,
        "-an",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(dst_p),
    ]
    subprocess.run(cmd, check=True)
    return dst_p


def concat_video_list(clip_paths, out_mp4):
    out_p = Path(out_mp4)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    valid = [Path(p) for p in (clip_paths or []) if Path(p).exists()]
    if not valid:
        raise RuntimeError("Tidak ada klip video untuk digabungkan")

    list_file = out_p.with_suffix(".txt")
    lines = [f"file '{p.resolve().as_posix()}'" for p in valid]
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_file),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(out_p),
    ]
    try:
        subprocess.run(cmd, check=True)
    except Exception:
        re_cmd = [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(out_p),
        ]
        subprocess.run(re_cmd, check=True)
    finally:
        list_file.unlink(missing_ok=True)

    return out_p


def _fmt_srt_time(sec):
    ms = max(0, int(round(float(sec) * 1000.0)))
    hours = ms // 3_600_000
    rem = ms % 3_600_000
    mins = rem // 60_000
    rem = rem % 60_000
    secs = rem // 1000
    millis = rem % 1000
    return f"{hours:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def _wrap_caption_chunks(text, max_chars=34):
    words = [w for w in str(text or "").strip().split() if w]
    if not words:
        return [""]
    chunks = []
    cur = []
    cur_len = 0
    for w in words:
        add_len = len(w) + (1 if cur else 0)
        if cur and cur_len + add_len > max_chars:
            chunks.append(" ".join(cur))
            cur = [w]
            cur_len = len(w)
        else:
            cur.append(w)
            cur_len += add_len
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def build_srt(entries, out_srt):
    out_p = Path(out_srt)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    idx_counter = 1

    for start_s, end_s, text in entries or []:
        t0 = max(0.0, float(start_s))
        t1 = max(t0 + 0.3, float(end_s))
        chunks = _wrap_caption_chunks(text, max_chars=34)
        step = (t1 - t0) / max(1, len(chunks))
        for c_i, ch in enumerate(chunks):
            cs = t0 + c_i * step
            ce = t1 if c_i == len(chunks) - 1 else (t0 + (c_i + 1) * step)
            blocks.append(
                f"{idx_counter}\n{_fmt_srt_time(cs)} --> {_fmt_srt_time(ce)}\n{ch}\n"
            )
            idx_counter += 1

    out_p.write_text("\n".join(blocks).strip() + "\n", encoding="utf-8")
    return out_p


def burn_subtitles(in_mp4, srt_path, out_mp4, w=720, h=1280):
    in_p = Path(in_mp4)
    srt_p = Path(srt_path)
    out_p = Path(out_mp4)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    if not srt_p.exists() or srt_p.stat().st_size == 0:
        shutil.copyfile(in_p, out_p)
        return out_p

    escaped = escape_sub_path(srt_p)
    font_size = 11 if h >= w else 10
    margin_v = int(h * 0.12)
    style = (
        f"FontName=DejaVu Sans,FontSize={font_size},PrimaryColour=&H00FFFFFF,"
        f"OutlineColour=&H00090D16,BackColour=&H80000000,BorderStyle=1,"
        f"Outline=2,Shadow=1,Alignment=2,MarginV={margin_v}"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(in_p),
        "-vf",
        f"subtitles='{escaped}':force_style='{style}'",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(out_p),
    ]
    try:
        subprocess.run(cmd, check=True)
    except Exception:
        shutil.copyfile(in_p, out_p)
    return out_p
