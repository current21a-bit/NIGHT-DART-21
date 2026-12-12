import json
import subprocess
from autopilot_assets import mix_bgm
from autopilot_media import escape_sub_path, probe_json


def _run(cmd):
    subprocess.run(cmd, check=True)


def _fmt(t):
    h, ms = divmod(int(round(t * 1000)), 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _chunk_srt(scenes, clip_durs, xfade=0.25):
    lines = []
    cursor = 0.0
    idx = 1
    for i, (sc, cdur) in enumerate(zip(scenes, clip_durs)):
        step = max(0.6, cdur - (xfade if i < len(scenes) - 1 else 0.0))
        words = sc["vo"].split()
        chunks = [" ".join(words[j : j + 4]) for j in range(0, len(words), 4)] or [sc["vo"]]
        per = step / len(chunks)
        for k, chunk in enumerate(chunks):
            lines.append(f"{idx}\n{_fmt(cursor + k * per)} --> {_fmt(cursor + (k + 1) * per)}\n{chunk}\n")
            idx += 1
        cursor += step
    return "\n".join(lines)


def _publish_pack(ctx):
    r = ctx["recipe"]
    hook = ctx["scenes"][0]["vo"]
    twist = ctx["scenes"][-1]["vo"]
    tag = f"#{r['preset'].replace('_', '')}"
    return "\n".join([
        f"TOPIK: {ctx['topic']} ({ctx.get('episode_tag', 'EP01')})",
        f"FORMAT: {ctx.get('video_format', 'semua')} | SERI: {r['preset']} | GAYA: {r['visual_style']} | KARAKTER: {r['character']}",
        "",
        "[YOUTUBE SHORTS]",
        f"Judul: {ctx['topic'][:72]}",
        f"Deskripsi: {hook} {twist}\n#Shorts {tag}",
        "",
        "[TIKTOK]",
        "Target 60+ detik bila mengejar program monetisasi; pakai 8-12+ adegan.",
        f"Caption: {hook} {tag}",
        "",
        "[INSTAGRAM REELS]",
        f"Caption: {hook}\n\n{twist}\n{tag}",
        "",
        "[CEK SEBELUM UPLOAD]",
        "- Ganti fakta meragukan dan tambah 1 sudut pandang sendiri.",
        "- Aktifkan label konten AI di platform bila visual tampak realistis.",
    ]) + "\n"


def _write_i2v_kit(base, clips, image_sources, clip_durs, ctx):
    kit = base / "i2v-kit"
    kit.mkdir(parents=True, exist_ok=True)
    shots = []
    for idx, (sc, cdur, src, clip_path) in enumerate(zip(ctx["scenes"], clip_durs, image_sources, clips), 1):
        still = base / f"scene-{idx:02d}.png"
        keyframe = f"scene-{idx:02d}.png"
        if still.exists():
            (kit / keyframe).write_bytes(still.read_bytes())
        else:
            keyframe = f"scene-{idx:02d}-frame.jpg"
            _run(["ffmpeg", "-y", "-v", "error", "-i", str(clip_path), "-frames:v", "1", "-q:v", "2", str(kit / keyframe)])
        shots.append({
            "scene": idx,
            "episode": ctx.get("episode_tag") or "EP01",
            "shot": sc.get("shot", "medium"),
            "mood": sc.get("mood", "jelas"),
            "target_seconds": round(cdur, 2),
            "keyframe": keyframe,
            "source": src,
            "i2v_prompt": f"{sc['visual']}, {sc.get('shot', 'medium')} shot, subtle natural motion, keep character consistent, no text",
            "vo": sc["vo"],
        })
    (kit / "shot-list.json").write_text(json.dumps(shots, indent=2, ensure_ascii=False), encoding="utf-8")


def _voice_rel_path(base, v):
    try:
        return v.relative_to(base).as_posix()
    except ValueError:
        return v.resolve().as_posix()


def mux_and_qc(base, clips, voices, prompt_lines, image_sources, clip_durs, ctx):
    xfade = 0.25
    video_path = base / "video.mp4"
    if len(clips) == 1:
        _run(["ffmpeg", "-y", "-v", "error", "-i", str(clips[0]), "-c", "copy", str(video_path)])
    else:
        filters = []
        cur = "[0:v]"
        offset = max(0.35, clip_durs[0] - xfade)
        for idx in range(1, len(clips)):
            filters.append(f"{cur}[{idx}:v]xfade=transition=fade:duration={xfade}:offset={offset:.3f}[v{idx}]")
            cur = f"[v{idx}]"
            offset += max(0.35, clip_durs[idx] - xfade)
        _run([
            "ffmpeg", "-y", "-v", "error",
            *[a for c in clips for a in ("-i", str(c))],
            "-filter_complex", ";".join(filters),
            "-map", cur, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video_path),
        ])

    srt_path = base / "subtitles.srt"
    concat_path = base / "concat-a.txt"
    voice_path = base / "voice.wav"
    concat_path.write_text(
        "".join(f"file '{_voice_rel_path(base, v)}'\n" for v in voices),
        encoding="utf-8",
    )
    srt_path.write_text(_chunk_srt(ctx["scenes"], clip_durs, xfade), encoding="utf-8")
    (base / "prompts.txt").write_text("\n".join(prompt_lines), encoding="utf-8")
    if ctx.get("video_format", "semua") in ("episodik", "semua"):
        _write_i2v_kit(base, clips, image_sources, clip_durs, ctx)
    (base / "publish-pack.txt").write_text(_publish_pack(ctx), encoding="utf-8")
    _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c", "copy", str(voice_path)])

    total_dur = max(0.5, float(probe_json(video_path)["format"]["duration"]))
    mix_audio, bgm_used = mix_bgm(voice_path, base / "voice-mix.wav", total_dur)
    sub_style = "FontName=DejaVu Sans,FontSize=15,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Shadow=0,Alignment=2,MarginV=28"
    final_path = base / "final.mp4"
    _run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(video_path), "-i", str(mix_audio),
        "-af", f"afade=t=out:st={max(0.0, total_dur - 0.5):.2f}:d=0.5",
        "-map", "0:v", "-map", "1:a",
        "-vf", f"subtitles='{escape_sub_path(srt_path)}':force_style='{sub_style}'",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(final_path),
    ])

    count = len(ctx["scenes"])
    sheet_path = base / "contact-sheet.jpg"
    _run([
        "ffmpeg", "-y", "-v", "error", "-i", str(final_path),
        "-vf", f"fps={count}/{total_dur:.3f},scale=320:-1,tile={count}x1",
        "-frames:v", "1", str(sheet_path),
    ])

    probe = probe_json(final_path, show_streams=True)
    streams = probe.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    failures = [m for ok, m in [(bool(v_stream), "video stream hilang"), (bool(a_stream), "audio stream hilang")] if not ok]
    qc = {
        "video_file": "final.mp4",
        "video_format": ctx.get("video_format", "semua"),
        "episode_tag": ctx.get("episode_tag", "EP01"),
        "recipe": ctx["recipe"],
        "resolution": f"{v_stream['width']}x{v_stream['height']}" if v_stream else None,
        "frame_rate": v_stream.get("avg_frame_rate") if v_stream else None,
        "duration_seconds": probe.get("format", {}).get("duration"),
        "scene_count": count,
        "subtitle_burned": True,
        "bgm": bgm_used,
        "contact_sheet_status": "PASS" if sheet_path.exists() else "FAIL",
        "audio_status": "PASS" if a_stream else "NO_AUDIO_TRACK",
        "gemini_key_present": ctx["gemini_key_present"],
        "use_ai_images_requested": ctx["use_ai_images"],
        "script_source": ctx["script_source"],
        "image_sources": image_sources,
        "tts_engines": sorted(ctx["tts_engines"]),
        "last_text_error": ctx["last_text_err"],
        "last_image_error": ctx["last_image_err"],
        "failures": failures,
        "conclusion": "FAIL" if failures else "PASS",
    }
    (base / "storyboard.json").write_text(json.dumps({"recipe": ctx["recipe"], "topic": ctx["topic"], "scenes": ctx["scenes"]}, indent=2, ensure_ascii=False), encoding="utf-8")
    (base / "visual-qc-report.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
    if failures:
        raise SystemExit("; ".join(failures))
