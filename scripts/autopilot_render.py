import json
import subprocess
from autopilot_media import escape_sub_path, probe_json


def _run(cmd):
    subprocess.run(cmd, check=True)


def mux_and_qc(base, clips, voices, srt_lines, prompt_lines, image_sources, clip_durs, ctx):
    xfade = 0.25
    video_path = base / "video.mp4"
    if len(clips) == 1:
        _run(["ffmpeg", "-y", "-v", "error", "-i", str(clips[0]), "-c", "copy", str(video_path)])
    else:
        filters, cur, offset = [], "[0:v]", clip_durs[0] - xfade
        for idx in range(1, len(clips)):
            filters.append(f"{cur}[{idx}:v]xfade=transition=fade:duration={xfade}:offset={offset:.3f}[v{idx}]")
            cur, offset = f"[v{idx}]", offset + clip_durs[idx] - xfade
        _run([
            "ffmpeg", "-y", "-v", "error",
            *[a for c in clips for a in ("-i", str(c))],
            "-filter_complex", ";".join(filters),
            "-map", cur, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video_path),
        ])

    srt_path = base / "subtitles.srt"
    concat_path = base / "concat-a.txt"
    voice_path = base / "voice.wav"
    concat_path.write_text("".join(f"file '{v.name}'\n" for v in voices), encoding="utf-8")
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    (base / "prompts.txt").write_text("\n".join(prompt_lines), encoding="utf-8")
    _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c", "copy", str(voice_path)])

    total_dur = max(0.5, float(probe_json(video_path)["format"]["duration"]))
    burn_sub = all(src not in ("local_card", "local_card_fallback") for src in image_sources)
    sub_style = "FontName=DejaVu Sans,FontSize=15,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Shadow=0,Alignment=2,MarginV=52"
    video_args = (
        ["-vf", f"subtitles='{escape_sub_path(srt_path)}':force_style='{sub_style}'", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
        if burn_sub
        else ["-c:v", "copy"]
    )
    final_path = base / "final.mp4"
    _run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(video_path), "-i", str(voice_path),
        "-af", f"afade=t=out:st={max(0.0, total_dur - 0.5):.2f}:d=0.5",
        "-map", "0:v", "-map", "1:a", *video_args,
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
    v_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
    failures = [m for ok, m in [(bool(v_stream), "video stream hilang"), (bool(a_stream), "audio stream hilang")] if not ok]
    qc = {
        "video_file": "final.mp4",
        "recipe": ctx["recipe"],
        "resolution": f"{v_stream['width']}x{v_stream['height']}" if v_stream else None,
        "frame_rate": v_stream.get("avg_frame_rate") if v_stream else None,
        "duration_seconds": probe.get("format", {}).get("duration"),
        "scene_count": count,
        "subtitle_burned": burn_sub,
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
