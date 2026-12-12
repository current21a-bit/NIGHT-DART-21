import math
import shutil
import struct
import subprocess
import wave
import zlib
from pathlib import Path


def _write_png_solid(path, w, h, rgba):
    r, g, b, a = rgba

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    raw_rows = []
    row_bytes = bytes([r, g, b, a]) * w
    for _ in range(h):
        raw_rows.append(b"\x00" + row_bytes)
    compressed = zlib.compress(b"".join(raw_rows), level=6)

    ihdr = struct.pack("!IIBBBBB", w, h, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", compressed)
        + chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def find_character_rig(char_key):
    if not char_key or str(char_key).strip().lower() in ("none", "tanpa_karakter", "off"):
        return None
    slug = str(char_key).strip().lower()
    base_dirs = [
        Path("assets/characters") / slug,
        Path("assets/rigs") / slug,
    ]
    for d in base_dirs:
        idle_p = d / "idle.png"
        talk_p = d / "talk.png"
        blink_p = d / "blink.png"
        if idle_p.exists() and talk_p.exists() and blink_p.exists():
            return {"idle": idle_p, "talk": talk_p, "blink": blink_p}
    return None


def ensure_character_rig(char_key, work_dir):
    rig = find_character_rig(char_key)
    if rig:
        return rig
    return None


def ensure_music_bed(work_dir, duration_sec=75.0, sample_rate=22050):
    out_wav = Path(work_dir) / "bgm-bed.wav"
    total_samples = max(sample_rate, int(duration_sec * sample_rate))
    freqs = (110.0, 164.81, 220.0)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        chunk_size = 4096
        for start in range(0, total_samples, chunk_size):
            end = min(total_samples, start + chunk_size)
            frames = bytearray()
            for i in range(start, end):
                t = i / sample_rate
                env = min(1.0, t / 2.0) * min(1.0, max(0.0, (duration_sec - t) / 2.0))
                val = 0.0
                for idx_f, freq in enumerate(freqs):
                    lfo = 0.7 + 0.3 * math.sin(2.0 * math.pi * (0.07 + idx_f * 0.03) * t)
                    val += math.sin(2.0 * math.pi * freq * t) * (0.035 / (idx_f + 1)) * lfo
                sample_int = int(max(-32767, min(32767, val * env * 32767)))
                frames.extend(struct.pack("<h", sample_int))
            wf.writeframes(frames)

    return out_wav


def mix_bgm(voice_wav, bgm_wav, out_wav, dur=None, bgm_volume=0.12):
    voice_p = Path(voice_wav)
    out_p = Path(out_wav)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    if not bgm_wav or not Path(bgm_wav).exists():
        shutil.copyfile(voice_p, out_p)
        return out_p

    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(voice_p),
        "-stream_loop",
        "-1",
        "-i",
        str(bgm_wav),
        "-filter_complex",
        f"[1:a]volume={bgm_volume}[bgm];[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
        "-map",
        "[aout]",
    ]
    if dur and float(dur) > 0:
        cmd.extend(["-t", str(float(dur))])
    cmd.extend(["-ar", "44100", "-ac", "2", str(out_p)])

    try:
        subprocess.run(cmd, check=True)
        return out_p
    except Exception:
        shutil.copyfile(voice_p, out_p)
        return out_p


def write_contact_sheet(video_path, out_png, cols=3, rows=2):
    out_p = Path(out_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_p.parent / "_cs_frames"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    count = max(1, cols * rows)
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-i",
                str(video_path),
                "-vf",
                f"fps=1/{max(1, 60 // count)},scale=320:-1",
                "-frames:v",
                str(count),
                str(tmp_dir / "f-%02d.png"),
            ],
            check=True,
        )
        frames = sorted(tmp_dir.glob("f-*.png"))
        if frames:
            tile_filter = (
                f"tile={cols}x{rows}:padding=8:margin=8:color=#0f172a"
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-v",
                    "error",
                    "-pattern_type",
                    "glob",
                    "-i",
                    str(tmp_dir / "f-*.png"),
                    "-vf",
                    tile_filter,
                    str(out_p),
                ],
                check=True,
            )
            if out_p.exists() and out_p.stat().st_size > 0:
                return out_p
    except Exception:
        pass
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    _write_png_solid(out_p, cols * 160, rows * 280, (15, 23, 42, 255))
    return out_p


def build_i2v_kit(out_dir, scenes):
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    lines = []
    for idx, sc in enumerate(scenes or [], start=1):
        vo = str((sc or {}).get("vo") or "").strip()
        vis = str((sc or {}).get("visual") or "").strip()
        mood = str((sc or {}).get("mood") or "jelas").strip()
        shot = str((sc or {}).get("shot") or "medium").strip()
        lines.append(f"=== SCENE {idx:02d} ({shot} | {mood}) ===")
        if vo:
            lines.append(f"VO: {vo}")
        if vis:
            lines.append(
                f"I2V Prompt: {vis}, subtle camera motion, smooth animation, no text, no watermark"
            )
        lines.append("")
    (out_path / "i2v-prompts.txt").write_text(
        "\n".join(lines).strip() + "\n", encoding="utf-8"
    )
