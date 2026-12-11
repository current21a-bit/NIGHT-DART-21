PRESETS = {
    "fakta_unik": {
        "rule": "Buka dengan fakta mengejutkan, bongkar sebab tersembunyi, beri contoh visual kontras, tutup dengan pengamatan ringan.",
        "setting": "bustling Indonesian street corner at dusk, warm practical lamps, lived-in props",
    },
    "health_talk": {
        "rule": "Buka dengan kebiasaan harian, jelaskan efek umum di tubuh, tunjukkan tanda yang sering lewat, tutup dengan langkah aman tanpa klaim diagnosis.",
        "setting": "bright clean consultation room, soft daylight, wooden desk, calm teal accents",
    },
    "objek_berbicara": {
        "rule": "Sudut pandang orang pertama ('aku') dari benda utama. Keluhan lucu, rahasia kerja, salah kaprah, celetukan akhir.",
        "setting": "macro tabletop world from tiny object eye level, dramatic bokeh background",
    },
    "cerita_mini": {
        "rule": "Situasi awal akrab, gangguan kecil, titik balik, akhir yang nempel.",
        "setting": "rain-slicked neighborhood alley with warm warung glow and wet asphalt reflections",
    },
    "edukasi": {
        "rule": "Masalah nyata, konsep inti sederhana, contoh harian, 1 kalimat pegangan.",
        "setting": "tidy creative study desk, warm lamp, notebooks, clean visual metaphors",
    },
    "komedi": {
        "rule": "Setup wajar, ekspektasi tinggi, realita receh, punchline singkat.",
        "setting": "cramped everyday hangout spot, exaggerated props, punchy warm lighting",
    },
    "misteri_kota": {
        "rule": "Detail ganjil di tempat biasa, petunjuk kedua, penjelasan masuk akal tapi bikin mikir, penutup menggantung.",
        "setting": "quiet midnight city overpass, sodium streetlights, mist, long shadows",
    },
    "sejarah_kilat": {
        "rule": "Momen pemicu, kondisi zaman itu, dampak yang masih terasa hari ini, penutup singkat.",
        "setting": "tactile historical diorama, aged paper, brass tools, warm museum spotlight",
    },
    "kuliner_nusantara": {
        "rule": "Aroma/bunyi pembuka, rahasia bumbu atau teknik, kesalahan umum, alasan bikin nagih.",
        "setting": "steaming Indonesian street food cart at night, glowing charcoal, rich food texture",
    },
    "psikologi_harian": {
        "rule": "Kebiasaan kecil yang sering dilakukan, mekanisme pikiran secara umum, contoh situasi, cara menyikapi ringan.",
        "setting": "quiet coffee shop window seat, soft afternoon light, subtle reflections",
    },
}

VISUAL_STYLES = {
    "animasi_2d": "clean 2D TV animation, crisp linework, expressive silhouette, readable staging",
    "animasi_3d": "stylized 3D miniature diorama, warm rim light, shallow depth of field, rich materials",
    "cinema_3d_depth": "dramatic 3D camera depth, foreground-midground-background parallax, volumetric light, 35mm lens",
    "anime_malam": "modern Japanese anime background art, glowing signage, atmospheric reflections",
    "komik_tegas": "bold graphic novel illustration, clean ink lines, high-contrast cel shading",
    "stopmotion_kertas": "layered cut-paper stop-motion craft, physical shadow gaps, warm tabletop lamp",
    "claymation": "handcrafted matte claymation, subtle fingerprints, soft studio key light",
    "voxel_3d": "crisp 3D voxel diorama, clean cubic geometry, soft global illumination",
    "pixel_art": "detailed 16-bit pixel art scene, disciplined palette, crisp clusters, no blur",
    "cat_air": "storybook watercolor and gouache, cold-press paper grain, soft pigment edges",
    "wayang_siluet": "Indonesian shadow-puppet inspired silhouette theater, warm golden backlight, carved motifs",
}

CHARACTERS = {
    "tanpa_karakter": {"desc": "no recurring main character, focus on environment and key props", "voice": "ardi_santai"},
    "maskot_benda": {"desc": "same cute 3D everyday object mascot with big expressive eyes and tiny limbs in every scene", "voice": "gadis_ceria"},
    "kurir_kota": {"desc": "same young Indonesian courier in dark navy jacket and yellow helmet in every scene", "voice": "ardi_cepat"},
    "penjaga_toko": {"desc": "same friendly night-shift store clerk in dark apron and rolled sleeves in every scene", "voice": "ardi_kalem"},
    "dokter_santai": {"desc": "same friendly presenter in neat casual coat, warm expression, consistent face and hair", "voice": "gadis_tenang"},
    "pelajar_kepo": {"desc": "same curious young Indonesian student with glasses and canvas tote bag in every scene", "voice": "gadis_ceria"},
    "kucing_kampung": {"desc": "same clever ginger-and-white street cat with a notched ear in every scene", "voice": "ardi_jahil"},
    "skeleton_lucu": {"desc": "same stylized cartoon 3D skeleton wearing sneakers and hoodie, playful posture, consistent design", "voice": "ardi_jahil"},
    "koki_gerobak": {"desc": "same cheerful Indonesian street chef with headband and towel over shoulder in every scene", "voice": "ardi_tegas"},
    "detektif_malam": {"desc": "same observant storyteller in dark trench jacket holding a small flashlight in every scene", "voice": "ardi_berat"},
}

VOICES = {
    "ardi_santai": ("id-ID-ArdiNeural", "+0%", "+0Hz"),
    "ardi_cepat": ("id-ID-ArdiNeural", "+10%", "+2Hz"),
    "ardi_kalem": ("id-ID-ArdiNeural", "-6%", "-2Hz"),
    "ardi_tegas": ("id-ID-ArdiNeural", "+4%", "-3Hz"),
    "ardi_berat": ("id-ID-ArdiNeural", "-10%", "-6Hz"),
    "ardi_jahil": ("id-ID-ArdiNeural", "+8%", "+6Hz"),
    "gadis_santai": ("id-ID-GadisNeural", "+0%", "+0Hz"),
    "gadis_ceria": ("id-ID-GadisNeural", "+9%", "+4Hz"),
    "gadis_tenang": ("id-ID-GadisNeural", "-6%", "-2Hz"),
    "gadis_dramatis": ("id-ID-GadisNeural", "-4%", "-5Hz"),
}

MOTIONS = {
    "halus": ("min(zoom+0.0007,1.07)", "if(eq(on,1),1.07,max(zoom-0.0007,1.0))"),
    "dinamis": ("min(zoom+0.0014,1.14)", "if(eq(on,1),1.14,max(zoom-0.0014,1.0))"),
    "punch_zoom": ("if(lte(on,8),1.10,min(zoom+0.0005,1.14))", "if(lte(on,8),1.12,max(zoom-0.0006,1.02))"),
    "geser_sinematik": ("1.10", "1.10"),
}

def resolve_character(choice, preset_name, topic_text):
    if choice in CHARACTERS:
        return choice
    t = topic_text.lower()
    if preset_name == "objek_berbicara":
        return "maskot_benda"
    if preset_name == "kuliner_nusantara" or any(k in t for k in ("sate", "soto", "bakso", "mie", "nasgor", "bumbu", "kopi", "angkringan")):
        return "koki_gerobak"
    if preset_name in ("misteri_kota", "sejarah_kilat"):
        return "detektif_malam"
    if preset_name == "health_talk" or any(k in t for k in ("tidur", "gula", "lambung", "jantung", "obat")):
        return "dokter_santai"
    if any(k in t for k in ("minimarket", "kasir", "warung", "toko", "indomaret", "alfamart")):
        return "penjaga_toko"
    if any(k in t for k in ("paket", "ojol", "kurir", "jalan", "macet", "hujan")):
        return "kurir_kota"
    if any(k in t for k in ("kucing", "hewan", "gang")):
        return "kucing_kampung"
    if any(k in t for k in ("tulang", "skeleton", "otot", "sendi")):
        return "skeleton_lucu"
    if preset_name in ("edukasi", "psikologi_harian"):
        return "pelajar_kepo"
    return "tanpa_karakter"
