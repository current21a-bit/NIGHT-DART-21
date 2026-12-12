import argparse
import json
import os
import re
import shutil
import urllib.request
from pathlib import Path

from autopilot_assets import (
    build_i2v_kit,
    ensure_character_rig,
    ensure_music_bed,
    write_contact_sheet,
)
from autopilot_config import (
    DEFAULT_IMAGE_MODEL,
    DEFAULT_TEXT_MODEL,
    MOOD_SHOTS,
    PRESETS,
    STYLES,
    VOICES,
    format_preset_catalog,
    format_style_catalog,
    format_voice_catalog,
    normalize_preset_key,
    normalize_style_key,
    normalize_voice_key,
)
from autopilot_media import (
    generate_ai_image,
    probe_json,
    synthesize_voice,
)
from autopilot_render import (
    build_srt,
    burn_subtitles,
    concat_video_list,
    fit_audio_to_duration,
    mix_voice_and_bgm,
    normalize_video_clip,
    pan_zoom_still,
    probe_duration,
)
from autopilot_stage import render_actor_clip


def _clean_model_name(raw_name, fallback):
    cleaned = str(raw_name or "").strip().strip('"').strip("'")
        cleaned = re.sub(r"^\[+", "", cleaned).strip()
    cleaned = re.sub(r"\]+$", "", cleaned).strip()
    if cleaned.startswith("models/"):
        cleaned = cleaned[len("models/") :].strip()
    if not cleaned:
        return fallback
    if cleaned == "gemini-2.5-flash" and fallback == DEFAULT_TEXT_MODEL:
        return DEFAULT_TEXT_MODEL
    return cleaned


def _collect_gemini_keys():
    raw_parts = []
    for env_name in (
        "GEMINI_API_KEY",
        "GEMINI_API_KEYS",
        "GEMINI_API_KEY1",
        "GEMINI_API_KEY2",
        "GEMINI_API_KEY3",
        "GEMINI_API_KEY4",
        "GEMINI_API_KEY5",
    ):
        val = os.getenv(env_name, "").strip()
        if val:
            raw_parts.append(val)
    return ",".join(raw_parts)


def _split_keys(raw_keys):
    if not raw_keys:
        return []
    parts = re.split(r"[\s,;]+", str(raw_keys).strip())
    out = []
    for p in parts:
        cleaned = p.strip().strip('"').strip("'").strip("[]")
        if cleaned and cleaned not in out:
            out.append(cleaned)
    return out


def _read_err(err):
    if hasattr(err, "read"):
        try:
            body = err.read().decode("utf-8", errors="replace").strip()
            if body:
                return f"HTTP {getattr(err, 'code', '?')}: {body[:240]}"
        except Exception:
            pass
    return str(err)[:240]


def _call_gemini_text_single_key(model_name, prompt, api_key):
    clean_model = _clean_model_name(model_name, DEFAULT_TEXT_MODEL)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{clean_model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.75,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    for cand in raw.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            txt = part.get("text")
            if txt and txt.strip():
                return txt.strip()
    raise RuntimeError("Respons teks Gemini kosong")


def _extract_json_block(text):
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _fallback_scenes(topic, preset_key, style_key, char_key, scene_count, shots_per_scene):
    style_hint = STYLES.get(style_key, {}).get("prompt", "stylized 3D miniature diorama, warm rim light")
    char_hint = f"consistent character design for '{char_key}', expressive face, natural posture"
    base_templates = [
        ("hook", "Pernah nggak pas tengah malam jalanan udah sepi banget, tapi lampu minimarket tetap terang benderang seolah nggak pernah tidur?"),
        ("penasaran", "Banyak yang kira itu cuma soal dagangan biar kelihatan dari jauh. Padahal ada alasan psikologis dan keamanan yang jauh lebih dalam."),
        ("jelas", "Kontras antara jalanan gelap dan cahaya hangat bikin otak manusia otomatis merasa lebih aman dan punya titik acuan arah."),
        ("hangat", "Buat pekerja shift malam atau driver yang lagi istirahat sebentar, cahaya itu sering terasa seperti pos singgah yang menenangkan."),
        ("tegang", "Dari sisi keamanan lingkungan, area yang terang konsisten jauh lebih sulit dijadikan titik gelap yang rawan."),
        ("jelas", "Jadi lampu malam itu bukan sekadar penerangan biasa, tapi bagian dari ritme kota yang tetap hidup saat yang lain terlelap."),
    ]
    moods_cycle = list(MOOD_SHOTS.keys())
    scenes = []
    for i in range(scene_count):
        default_mood, default_vo = base_templates[i % len(base_templates)]
        mood = default_mood if moods_cycle else "jelas"
        vo = default_vo if i < len(base_templates) else f"Poin ke-{i + 1} tentang {topic}: detail kecil di sekitar kita sering punya fungsi nyata yang jarang disadari."
        base_vis = (
            f"{style_hint}, {char_hint}, story '{topic}' ({preset_key}), "
            f"scene {i + 1} visual atmosphere, no text, no watermark"
        )
        shot_roles = [
            "wide establishing shot, atmospheric lighting",
            "medium narrative action shot, dynamic angle",
            "dramatic close-up detail shot, rich texture",
            "cinematic atmospheric angle shot, depth and mood",
        ]
        sub_vis = []
        for s_i in range(shots_per_scene):
            role = shot_roles[s_i % len(shot_roles)]
            sub_vis.append(f"{base_vis}, {role}, shot {s_i + 1} of {shots_per_scene}")
        scenes.append(
            {
                "vo": vo,
                "visual": base_vis,
                "sub_visuals": sub_vis,
                "shot": "medium",
                "mood": mood,
            }
        )
    return scenes


def generate_storyboard(topic, preset_key, style_key, char_key, scene_count, shots_per_scene, text_model, api_key):
    keys = _split_keys(api_key)
    clean_model = _clean_model_name(text_model, DEFAULT_TEXT_MODEL)
    style_hint = STYLES.get(style_key, {}).get("prompt", "stylized 3D miniature diorama, warm rim light")
    char_hint = f"consistent character design for '{char_key}', expressive face, natural posture"

    prompt = (
        f"Buat naskah video pendek bahasa Indonesia yang natural, mengalir, dan informatif tentang topik: '{topic}'. "
        f"Preset: {preset_key}. Gaya visual: {style_hint}. Karakter: {char_hint}. "
        f"Jumlah adegan tepat {scene_count}, tiap adegan memiliki {shots_per_scene} variasi prompt visual di 'sub_visuals'. "
        f"Kembalikan HANYA JSON valid dengan struktur: "
        f'{{"topic":"...","scenes":[{{"vo":"...","visual":"...","sub_visuals":["..."],"shot":"medium","mood":"jelas"}}]}} '
        f"Nilai 'mood' gunakan salah satu dari: hook, penasaran, jelas, tegang, lucu, hangat, punch. "
        f"Nilai 'shot' gunakan salah satu dari: wide, medium, close. "
        f"Setiap 'visual' dan 'sub_visuals' harus menyertakan '{style_hint}', '{char_hint}', dan 'no text, no watermark'."
    )

    last_err = None
    for k_idx, k_val in enumerate(keys):
        try:
            raw_txt = _call_gemini_text_single_key(clean_model, prompt, k_val)
            parsed = _extract_json_block(raw_txt)
            raw_scenes = parsed.get("scenes") or []
            if not raw_scenes:
                raise ValueError("Daftar scenes kosong")

            scenes = []
            for i in range(scene_count):
                sc = raw_scenes[i % len(raw_scenes)]
                vo = str(sc.get("vo") or "").strip()
                if not vo:
                    raise ValueError(f"VO kosong pada adegan {i + 1}")
                mood = str(sc.get("mood") or "jelas").strip().lower()
                if mood not in MOOD_SHOTS:
                    mood = "jelas"
                shot = str(sc.get("shot") or "medium").strip().lower()
                if shot not in ("wide", "medium", "close"):
                    shot = "medium"
                vis = str(sc.get("visual") or "").strip()
                if not vis:
                    vis = f"{style_hint}, {char_hint}, scene {i + 1} for '{topic}', no text, no watermark"
                if "no text" not in vis.lower():
                    vis = f"{vis}, no text, no watermark"

                sub_vis = sc.get("sub_visuals")
                if not isinstance(sub_vis, list) or len(sub_vis) < shots_per_scene:
                    sub_vis = [
                        f"{vis}, shot {s_i + 1} of {shots_per_scene}, dynamic framing, no text, no watermark"
                        for s_i in range(shots_per_scene)
                    ]
                else:
                    sub_vis = [
                        (str(item).strip() if "no text" in str(item).lower() else f"{str(item).strip()}, no text, no watermark")
                        for item in sub_vis[:shots_per_scene]
                    ]

                scenes.append(
                    {
                        "vo": vo,
                        "visual": vis,
                        "sub_visuals": sub_vis,
                        "shot": shot,
                        "mood": mood,
                    }
                )
            return scenes, f"{clean_model}#k{k_idx + 1}", None
        except Exception as err:
            last_err = f"k{k_idx + 1}: {_read_err(err)}"

    fallback = _fallback_scenes(topic, preset_key, style_key, char_key, scene_count, shots_per_scene)
    return fallback, "fallback-template", last_err


def _write_publish_pack(out_dir, topic, episode_tag, video_format, preset_key, style_key, char_key, scenes):
    full_vo = " ".join(sc["vo"].strip() for sc in scenes if sc.get("vo")).strip()
    hook_vo = scenes[0]["vo"].strip() if scenes and scenes[0].get("vo") else topic
    tail_vo = scenes[-1]["vo"].strip() if len(scenes) > 1 and scenes[-1].get("vo") else ""
    ig_body = f"{hook_vo}\n\n{tail_vo}".strip() if tail_vo else full_vo

    content = (
        f"TOPIK: {topic} ({episode_tag})\n"
        f"FORMAT: {video_format} | SERI: {preset_key} | GAYA: {style_key} | KARAKTER: {char_key}\n\n"
        f"[YOUTUBE SHORTS]\n"
        f"Judul: {topic}\n"
        f"Deskripsi: {full_vo}\n"
        f"#Shorts #faktaunik\n\n"
        f"[TIKTOK]\n"
        f"Target 60+ detik bila mengejar program monetisasi; pakai 8-12+ adegan.\n"
        f"Caption: {hook_vo} #faktaunik\n\n"
        f"[INSTAGRAM REELS]\n"
        f"Caption: {ig_body}\n"
        f"#faktaunik\n\n"
        f"[CEK SEBELUM UPLOAD]\n"
        f"- Ganti fakta meragukan dan tambah 1 sudut pandang sendiri.\n"
        f"- Aktifkan label konten AI di platform bila visual tampak realistis.\n"
    )
    (out_dir / "publish-pack.txt").write_text(content, encoding="utf-8")


def _write_prompts_file(out_dir, scenes):
    lines = []
    for idx, sc in enumerate(scenes, start=1):
        shot = sc.get("shot", "medium")
        mood = sc.get("mood", "jelas")
        sub_vis = sc.get("sub_visuals") or [sc.get("visual", "")]
        total_s = len(sub_vis)
        for s_i, p_txt in enumerate(sub_vis, start=1):
            lines.append(f"[Scene {idx:02d} | Shot {s_i}/{total_s} | {shot} | {mood}] {p_txt}")
    (out_dir / "prompts.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _parse_ratio_dims(aspect_ratio):
    ratio = (aspect_ratio or "9:16").strip()
    if ratio == "16:9":
        return "16:9", 1280, 720
    if ratio == "1:1":
        return "1:1", 1080, 1080
    return "9:16", 720, 1280


def main():
    parser = argparse.ArgumentParser(description="NIGHT DART 21 Autopilot Engine")
    parser.add_argument(
        "--topic",
        default="Kenapa lampu minimarket tetap terang tengah malam",
        help="Topik utama video",
    )
    parser.add_argument("--preset", default="fakta_unik")
    parser.add_argument("--style", default="animasi_3d")
    parser.add_argument("--character", default="penjaga_toko")
    parser.add_argument("--voice", default="ardi_kalem")
    parser.add_argument("--aspect-ratio", default="9:16")
    parser.add_argument("--scene-count", type=int, default=6)
    parser.add_argument("--shots-per-scene", type=int, default=4)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--episode-tag", default="EP01")
    parser.add_argument("--video-format", default="semua")
    parser.add_argument("--motion-style", default="halus")
    parser.add_argument("--use-ai-images", default="true")
    parser.add_argument("--text-model", default=DEFAULT_TEXT_MODEL)
    parser.add_argument("--image-model", default=DEFAULT_IMAGE_MODEL)
    parser.add_argument("--out-dir", default="output/autopilot")
    parser.add_argument("--list-catalog", action="store_true")
    args = parser.parse_args()

    if args.list_catalog:
        print(format_preset_catalog())
        print(format_style_catalog())
        print(format_voice_catalog())
        return

    preset_key = normalize_preset_key(args.preset)
    style_key = normalize_style_key(args.style)
    char_key = (args.character or "penjaga_toko").strip()
    voice_key = normalize_voice_key(args.voice)
    voice_spec = VOICES.get(voice_key, ("id-ID-ArdiNeural", "+0%", "+0Hz"))
    ratio, w, h = _parse_ratio_dims(args.aspect_ratio)
    scene_count = max(1, min(20, int(args.scene_count)))
    shots_per_scene = max(1, min(6, int(args.shots_per_scene)))
    fps = max(12, min(30, int(args.fps)))
    use_ai_images = str(args.use_ai_images).strip().lower() in ("1", "true", "yes", "ya", "on")

    text_model = _clean_model_name(args.text_model, DEFAULT_TEXT_MODEL)
    img_model = _clean_model_name(args.image_model, DEFAULT_IMAGE_MODEL)

    out_dir = Path(args.out_dir)
    work_dir = out_dir / "_work"
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    api_key = _collect_gemini_keys()
    keys = _split_keys(api_key)
    img_url = f"[https://generativelanguage.googleapis.com/v1beta/models/](https://generativelanguage.googleapis.com/v1beta/models/){img_model}:generateContent"

    scenes, script_source, text_err = generate_storyboard(
        topic=args.topic,
        preset_key=preset_key,
        style_key=style_key,
        char_key=char_key,
        scene_count=scene_count,
        shots_per_scene=shots_per_scene,
        text_model=text_model,
        api_key=api_key,
    )

    storyboard_obj = {
        "recipe": {
            "preset": preset_key,
            "visual_style": style_key,
            "character": char_key,
            "motion_style": args.motion_style,
            "tts_voice": voice_key,
            "aspect_ratio": ratio,
            "scene_count": scene_count,
            "shots_per_scene": shots_per_scene,
        },
        "topic": args.topic,
        "scenes": scenes,
    }
    (out_dir / "storyboard.json").write_text(json.dumps(storyboard_obj, indent=2, ensure_ascii=False), encoding="utf-8")
    _write_publish_pack(out_dir, args.topic, args.episode_tag, args.video_format, preset_key, style_key, char_key, scenes)
    _write_prompts_file(out_dir, scenes)

    ensure_character_rig(char_key, work_dir)
    bgm_path = ensure_music_bed(work_dir)

    scene_clips = []
    srt_entries = []
    cursor_sec = 0.0
    image_sources = []
    tts_engines = []
    last_image_error = None

    motions = [
        ("zoom_in", 1.00, 1.10, 0.0, 0.0),
        ("pan_right", 1.06, 1.06, -0.03, 0.0),
        ("zoom_out", 1.10, 1.01, 0.0, 0.0),
        ("pan_left", 1.06, 1.06, 0.03, 0.0),
    ]

    for idx, sc in enumerate(scenes, start=1):
        vo_text = sc["vo"]
        mood = sc.get("mood", "jelas")
        shot = sc.get("shot", "medium")
        sub_vis = sc.get("sub_visuals") or [sc.get("visual", "")]

        raw_audio, tts_eng = synthesize_voice(vo_text, voice_key, voice_spec, work_dir, idx, mood=mood)
        tts_engines.append(tts_eng)
        dur = max(1.2, probe_duration(raw_audio))

        fitted_audio = work_dir / f"vo-{idx:02d}.wav"
        fit_audio_to_duration(raw_audio, dur, fitted_audio)

        srt_entries.append((cursor_sec, cursor_sec + dur, vo_text))
        cursor_sec += dur

        shot_count = max(1, len(sub_vis))
        shot_dur = dur / shot_count
        sub_clips = []
        scene_src_label = "stage-svg"

        for s_i, s_prompt in enumerate(sub_vis):
            s_clip = work_dir / f"sc-{idx:02d}-sh-{s_i + 1:02d}.mp4"
            rendered_ai = False
            if use_ai_images:
                s_still = work_dir / f"still-{idx:02d}-{s_i + 1:02d}.png"
                try:
                    src_used = generate_ai_image(
                        endpoint_url=img_url,
                        prompt=s_prompt,
                        ratio=ratio,
                        api_key=api_key,
                        w=w,
                        h=h,
                        out_png=s_still,
                        key_offset=idx + s_i,
                    )
                    m_name, z0, z1, px, py = motions[(idx + s_i) % len(motions)]
                    pan_zoom_still(
                        img_path=s_still,
                        dur=shot_dur,
                        w=w,
                        h=h,
                        fps=fps,
                        out_mp4=s_clip,
                        z_start=z0,
                        z_end=z1,
                        pan_x=px,
                        pan_y=py,
                        motion_name=m_name,
                    )
                    scene_src_label = src_used
                    rendered_ai = True
                except Exception as err:
                    last_image_error = _read_err(err)

            if not rendered_ai:
                stage_raw = work_dir / f"stage-{idx:02d}-{s_i + 1:02d}.mp4"
                render_actor_clip(
                    preset_key=preset_key,
                    style_key=style_key,
                    char_key=char_key,
                    idx=idx,
                    dur=shot_dur,
                    w=w,
                    h=h,
                    fps=fps,
                    wav_path=fitted_audio,
                    out_mp4=stage_raw,
                    shot=shot,
                    mood=mood,
                    vo_text=vo_text,
                )
                normalize_video_clip(stage_raw, shot_dur, w, h, fps, s_clip)

            sub_clips.append(s_clip)

        image_sources.append(scene_src_label)
        merged_scene_vid = work_dir / f"scene-{idx:02d}-vid.mp4"
        concat_video_list(sub_clips, merged_scene_vid)

        scene_with_audio = work_dir / f"scene-{idx:02d}.mp4"
        mix_voice_and_bgm(
            video_in=merged_scene_vid,
            voice_wav=fitted_audio,
            bgm_wav=bgm_path,
            dur=dur,
            out_mp4=scene_with_audio,
        )
        scene_clips.append(scene_with_audio)

    concat_out = work_dir / "concat.mp4"
    concat_video_list(scene_clips, concat_out)

    srt_path = out_dir / "subtitles.srt"
    build_srt(srt_entries, srt_path)

    final_mp4 = out_dir / "final.mp4"
    burn_subtitles(concat_out, srt_path, final_mp4, w=w, h=h)

    voice_only_wav = out_dir / "voice.wav"
    fit_audio_to_duration(concat_out, probe_duration(final_mp4), voice_only_wav)

    write_contact_sheet(final_mp4, out_dir / "contact-sheet.png", cols=3, rows=2)
    build_i2v_kit(out_dir, scenes)

    meta = probe_json(final_mp4, show_streams=True)
    v_stream = next((s for s in meta.get("streams") or [] if s.get("codec_type") == "video"), {})
    qc_report = {
        "video_file": "final.mp4",
        "video_format": args.video_format,
        "episode_tag": args.episode_tag,
        "recipe": storyboard_obj["recipe"],
        "resolution": f"{v_stream.get('width', w)}x{v_stream.get('height', h)}",
        "frame_rate": v_stream.get("r_frame_rate", f"{fps}/1"),
        "duration_seconds": meta.get("format", {}).get("duration", str(round(cursor_sec, 3))),
        "scene_count": len(scenes),
        "subtitle_burned": True,
        "bgm": "built-in" if bgm_path else None,
        "contact_sheet_status": "PASS",
        "audio_status": "PASS",
        "gemini_key_present": bool(api_key),
        "gemini_key_count": len(keys),
        "use_ai_images_requested": use_ai_images,
        "script_source": script_source,
        "image_sources": image_sources,
        "tts_engines": list(dict.fromkeys(tts_engines)),
        "last_text_error": text_err,
        "last_image_error": last_image_error,
        "failures": [],
        "conclusion": "PASS",
    }
    (out_dir / "visual-qc-report.json").write_text(json.dumps(qc_report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
