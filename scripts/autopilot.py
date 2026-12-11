import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

import autopilot_assets as assets
import autopilot_render as render

TEXT_MODEL = os.getenv("GEMINI_TEXT_MODEL", "gemini-2.5-flash")
TOPIC = os.getenv("VIDEO_TOPIC", "kejadian absurd sehari-hari di Indonesia")
TARGET_SECONDS = int(os.getenv("TARGET_SECONDS", "40"))
VOICE = os.getenv("EDGE_TTS_VOICE", "id-ID-ArdiNeural")
OUT_DIR = Path(os.getenv("OUT_DIR", "output"))


def extract_json(raw: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"Respons model bukan JSON valid:\n{raw[:400]}")
    return json.loads(cleaned[start : end + 1])


def generate_script(client: genai.Client) -> dict[str, Any]:
    prompt = f"""
Buat naskah video vertikal 9:16 yang kocak, punchy, dan natural dalam bahasa Indonesia.
Topik: {TOPIC}
Target total durasi: {TARGET_SECONDS} detik.

Balas HANYA JSON valid dengan struktur:
{{
  "title": "judul singkat",
  "caption": "caption singkat + 3 hashtag",
  "scenes": [
    {{
      "narration": "kalimat pendek natural untuk dibacakan TTS",
      "visual_prompt": "deskripsi visual spesifik, ekspresif, tanpa teks di gambar",
      "duration": 5.0
    }}
  ]
}}

Aturan:
- 7 sampai 8 scene.
- Scene 1 wajib hook kuat di 3 detik pertama.
- Scene terakhir wajib punchline atau plot twist.
- Bahasa lisan santai, hindari bahasa iklan kaku.
- Total duration mendekati {TARGET_SECONDS} detik.
""".strip()

    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            resp = client.models.generate_content(
                model=TEXT_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.9,
                    response_mime_type="application/json",
                ),
            )
            data = extract_json(resp.text or "")
            if not data.get("scenes"):
                raise ValueError("Field 'scenes' kosong.")
            return data
        except Exception as exc:
            last_err = exc
            if attempt == 3:
                break
    raise RuntimeError(f"Gagal generate naskah: {last_err}")


async def call_maybe_async(fn, *args, **kwargs):
    res = fn(*args, **kwargs)
    if asyncio.iscoroutine(res):
        return await res
    return res


def pick_fn(mod: Any, names: list[str]):
    for name in names:
        fn = getattr(mod, name, None)
        if callable(fn):
            return fn
    raise AttributeError(f"Fungsi {names} tidak ditemukan di {mod.__name__}")


async def main() -> None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY belum diset.")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    work_dir = OUT_DIR / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    client = genai.Client(api_key=api_key)
    script = generate_script(client)
    (OUT_DIR / "script.json").write_text(
        json.dumps(script, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    build_assets = pick_fn(assets, ["build_assets", "prepare_assets", "generate_assets"])
    render_video = pick_fn(render, ["render_video", "build_video", "compose_video"])

    manifest = await call_maybe_async(
        build_assets,
        scenes=script["scenes"],
        work_dir=work_dir,
        voice=VOICE,
        client=client,
    )

    final_video = OUT_DIR / "final.mp4"
    await call_maybe_async(
        render_video,
        manifest=manifest,
        output_path=final_video,
    )

    if not final_video.exists() or final_video.stat().st_size == 0:
        raise RuntimeError(f"Output video tidak terbentuk: {final_video}")

    print(f"Selesai: {final_video} ({final_video.stat().st_size} bytes)")


if __name__ == "__main__":
    asyncio.run(main())
