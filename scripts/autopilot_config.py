DEFAULT_TEXT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_IMAGE_MODEL = "gemini-3.1-flash-lite-image"

MOOD_SHOTS = {
    "hook": ("close", "dynamic"),
    "penasaran": ("medium", "slow_push"),
    "jelas": ("medium", "steady"),
    "tegang": ("close", "tense_zoom"),
    "lucu": ("medium", "bobby"),
    "hangat": ("medium", "gentle_pan"),
    "punch": ("close", "snap_push"),
}

PRESETS = {
    "fakta_unik": {
        "label": "Fakta Unik",
        "desc": "Fakta menarik & insight cepat yang bikin penonton bertahan.",
    },
    "health_talk": {
        "label": "Health Talk",
        "desc": "Edukasi kesehatan sehari-hari dengan bahasa santai.",
    },
    "objek_berbicara": {
        "label": "Objek Berbicara",
        "desc": "Sudut pandang benda sehari-hari yang bercerita.",
    },
    "cerita_mini": {
        "label": "Cerita Mini",
        "desc": "Kisah pendek bernuansa emosional atau slice-of-life.",
    },
    "edukasi": {
        "label": "Edukasi",
        "desc": "Penjelasan konsep praktis langkah demi langkah.",
    },
    "komedi": {
        "label": "Komedi",
        "desc": "Observasi lucu & punchline ringan.",
    },
    "misteri_kota": {
        "label": "Misteri Kota",
        "desc": "Suasana malam, lorong, dan rasa penasaran.",
    },
    "sejarah_kilat": {
        "label": "Sejarah Kilat",
        "desc": "Kilas balik peristiwa atau asal-usul unik.",
    },
    "kuliner_nusantara": {
        "label": "Kuliner Nusantara",
        "desc": "Cerita makanan, angkringan, dan cita rasa lokal.",
    },
    "psikologi_harian": {
        "label": "Psikologi Harian",
        "desc": "Kebiasaan otak manusia dan perilaku sehari-hari.",
    },
}

STYLES = {
    "animasi_3d": {
        "label": "Animasi 3D",
        "prompt": "stylized 3D miniature diorama, warm rim light, shallow depth of field, rich materials",
    },
    "animasi_2d": {
        "label": "Animasi 2D",
        "prompt": "clean 2D editorial illustration, expressive lighting, rich colors, cinematic composition",
    },
    "cinema_3d_depth": {
        "label": "Cinema 3D Depth",
        "prompt": "cinematic 3D render, volumetric lighting, deep atmospheric depth, crisp textures",
    },
    "anime_malam": {
        "label": "Anime Malam",
        "prompt": "night anime background art, glowing street lamps, rain reflections, moody atmosphere",
    },
    "komik_tegas": {
        "label": "Komik Tegas",
        "prompt": "bold ink comic art, strong contrast, dramatic shadows, vibrant accent lighting",
    },
    "stopmotion_kertas": {
        "label": "Stopmotion Kertas",
        "prompt": "layered paper craft diorama, tactile paper textures, soft directional studio light",
    },
    "claymation": {
        "label": "Claymation",
        "prompt": "handcrafted clay miniature scene, soft matte clay textures, warm practical lights",
    },
    "voxel_3d": {
        "label": "Voxel 3D",
        "prompt": "stylized 3D voxel diorama, crisp geometric blocks, warm glowing windows at night",
    },
    "pixel_art": {
        "label": "Pixel Art",
        "prompt": "detailed pixel art scene, atmospheric night lighting, rich color palette",
    },
    "cat_air": {
        "label": "Cat Air",
        "prompt": "expressive watercolor illustration, soft pigment washes, warm highlights",
    },
    "wayang_siluet": {
        "label": "Wayang Siluet",
        "prompt": "dramatic shadow puppet silhouette art, warm golden backlight, theatrical depth",
    },
}

VOICES = {
    "ardi_kalem": ("id-ID-ArdiNeural", "+0%", "+0Hz"),
    "ardi_tegas": ("id-ID-ArdiNeural", "+4%", "+2Hz"),
    "gadis_lembut": ("id-ID-GadisNeural", "-2%", "+1Hz"),
    "gadis_ceria": ("id-ID-GadisNeural", "+6%", "+4Hz"),
}


def _normalize_key(raw_val, mapping, default_key):
    if not raw_val:
        return default_key
    cleaned = str(raw_val).strip().lower().replace("-", "_").replace(" ", "_")
    if cleaned in mapping:
        return cleaned
    for k in mapping:
        if k in cleaned or cleaned in k:
            return k
    return default_key


def normalize_preset_key(val):
    return _normalize_key(val, PRESETS, "fakta_unik")


def normalize_style_key(val):
    return _normalize_key(val, STYLES, "animasi_3d")


def normalize_voice_key(val):
    return _normalize_key(val, VOICES, "ardi_kalem")


def format_preset_catalog():
    lines = ["=== PRESET ==="]
    for k, v in PRESETS.items():
        lines.append(f"- {k}: {v['label']} ({v['desc']})")
    return "\n".join(lines)


def format_style_catalog():
    lines = ["=== STYLE ==="]
    for k, v in STYLES.items():
        lines.append(f"- {k}: {v['label']}")
    return "\n".join(lines)


def format_voice_catalog():
    lines = ["=== VOICE ==="]
    for k, v in VOICES.items():
        lines.append(f"- {k}: {v[0]} (rate={v[1]}, pitch={v[2]})")
    return "\n".join(lines)
