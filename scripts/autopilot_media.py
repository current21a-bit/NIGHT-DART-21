def generate_ai_image(url, prompt, ratio, api_key, w, h, out_path):
    body = {
        "contents": [{"parts": [{"text": f"{prompt} Aspect ratio {ratio}."} ]}],
        "generationConfig": {"responseModalities": ["IMAGE"]},
    }
    data = post_json(url, body, api_key, 75)
    b64 = None
    for cand in data.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                b64 = inline["data"]
                break
        if b64:
            break
    if not b64:
        raise RuntimeError("Response gambar kosong")
    with Image.open(io.BytesIO(base64.b64decode(b64))) as raw_img:
        fit_canvas(raw_img, w, h).save(out_path)
