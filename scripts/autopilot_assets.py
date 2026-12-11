import subprocess
from pathlib import Path
from PIL import Image
from autopilot_media import fit_canvas

ASSETS_ROOT = Path("assets")
CLIP_EXTS = (".mp4", ".mov", ".webm")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
BGM_CANDIDATES = ("bgm.mp3", "bgm.wav", "bgm.m4a")

def find_scene_clip(idx, root=ASSETS_ROOT):
    folder = root / "clips"
    for ext in CLIP_EXTS:
        path = folder / f"scene-{idx:02d}{ext}"
        if path.exists() and path.stat().st_size > 1024:
            return path
    return None

def find_scene_image(idx, root=ASSETS_ROOT):
    folder = root / "scenes"
    for ext in IMAGE_EXTS:
        path = folder / f"scene-{idx:02d}{ext}"
        if path.exists() and path.stat().st_size > 512:
            return path
    return None

def find_bgm(root=ASSETS_ROOT):
    folder = root / "audio"
    for name in BGM_CANDIDATES:
        path = folder / name
        if path.exists() and path.stat().st_size > 1024:
            return path
    return None

def find_character_rig(char_key, root=ASSETS_ROOT):
    folder = root / "characters" / char_key
    idle = folder / "idle.png"
    if not idle.exists() or idle.stat().st_size < 512:
        return None
    talk = folder / "talk.png"
    blink = folder / "blink.png"
    return {
        "idle": idle,
        "talk": talk if talk.exists() and talk.stat().st_size > 512 else idle,
        "blink": blink if blink.exists() and blink.stat().st_size > 512 else idle,
    }

def prepare_clip(src_path, dur, w, h, fps, out_mp4):
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h},fps={fps},setsar=1,format=yuv420p"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-stream_loop", "-1", "-i", str(src_path),
            "-t", f"{dur:.3f}", "-an", "-vf", vf,
            "-c:v", "libx264", "-movflags", "+faststart", str(out_mp4),
        ],
        check=True,
    )

def prepare_image(src_path, w, h, out_png):
    with Image.open(src_path) as img:
        fit_canvas(img, w, h).save(out_png)

def mix_bgm(voice_wav, out_wav, dur, root=ASSETS_ROOT):
    bgm = find_bgm(root)
    if not bgm:
        return voice_wav, None
    fc = (
        f"[1:a]volume=0.20,apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}[bg];"
        "[0:a]asplit=2[vo][sc];"
        "[bg][sc]sidechaincompress=threshold=0.03:ratio=6:attack=25:release=250[duck];"
        "[vo][duck]amix=inputs=2:duration=first:normalize=0[mix]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(voice_wav),
            "-stream_loop", "-1", "-i", str(bgm),
            "-filter_complex", fc, "-map", "[mix]",
            "-t", f"{dur:.3f}", "-ar", "44100", "-ac", "1", str(out_wav),
        ],
        check=True,
    )
    return out_wav, bgm.name
