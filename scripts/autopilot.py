import asyncio
import base64
import io
import json
import os
import random
import re
import subprocess
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

clean = lambda s, n: re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,!?()&'=:_-]", "", str(s))).strip()[:n]

PRESETS = {
    "fakta_unik": "Buka dengan fakta/pertanyaan mengejutkan, jelaskan sebab tersembunyi, beri contoh visual kontras, tutup dengan pengamatan ringan.",
    "health_talk": "Buka dengan kebiasaan harian, jelaskan dampak umum di tubuh, tunjukkan tanda yang sering lewat, tutup dengan langkah aman tanpa klaim diagnosis.",
    "objek_berbicara": "Sudut pandang orang pertama ('aku') dari benda utama. Mulai dari keluhan lucu, bongkar rahasia kerja, luruskan salah kaprah, tutup dengan celetukan.",
    "cerita_mini": "Mulai dari situasi awal yang akrab, munculkan gangguan kecil, beri titik balik, tutup dengan akhir yang nempel.",
    "edukasi": "Mulai dari masalah nyata, pecah konsep inti dengan bahasa sederhana, beri contoh harian, tutup dengan 1 kalimat pegangan.",
    "komedi": "Bangun setup normal, naikkan ekspektasi, jatuhkan ke realita receh, tutup dengan punchline pendek.",
}

VISUAL_STYLES = {
    "diorama_3d": "stylized 3D miniature diorama, warm rim light, shallow depth of field, crisp silhouette",
    "pixar_clean": "clean 3D animated film look, soft global illumination, rich surface texture, expressive framing",
    "anime_malam": "modern Japanese anime background art, glowing night signage, atmospheric rain reflections",
    "dokumenter_hangat": "editorial cinematic photography look, natural tungsten light, 35mm lens depth",
    "komik_tegas": "bold stylized graphic novel illustration, clean ink lines, high-contrast cel shading",
}

CHARACTERS = {
    "tanpa_karakter": "no recurring main character, focus on environment and key props",
    "maskot_benda": "same cute 3D everyday object mascot with big expressive eyes and tiny limbs in every scene",
    "kurir_kota": "same young Indonesian courier in dark navy jacket and yellow helmet in every scene",
    "penjaga_toko": "same friendly night-shift store clerk in dark apron and rolled sleeves in every scene",
    "dokter_santai": "same friendly presenter in neat casual coat, warm expression, consistent face and hair",
    "pelajar_kepo": "same curious young Indonesian student with glasses and canvas tote bag in every scene",
    "kucing_kampung": "same clever ginger-and-white street cat with a notched ear in every scene",
    "skeleton_lucu": "same stylized cartoon 3D skeleton wearing sneakers and hoodie, playful posture, consistent design",
}

VOICES = {
    "ardi": "id-ID-ArdiNeural",
    "gadis": "id-ID-GadisNeural",
}

MOTIONS = {
    "halus": ("min(zoom+0.0007,1.07)", "if(eq(on,1),1.07,max(zoom-0.0007,1.0))"),
    "dinamis": ("min(zoom+0.0014,1.14)", "if(eq(on,1),1.14,max(zoom-0.0014,1.0))"),
    "punch_zoom": ("if(lte(on,8),1.10,min(zoom+0.0005,1.14))", "if(lte(on,8),1.12,max(zoom-0.0006,1.02))"),
    "geser_sinematik": ("1.10", "1.10"),
}


def pick(env_name, mapping, default):
    val = os.environ.get(env_name, default).strip().lower()
    return val if val in mapping else default


def resolve_character(choice, preset_name, topic_text):
    if choice in CHARACTERS:
        return choice
    t = topic_text.lower()
    if preset_name == "objek_berbicara":
        return "maskot_benda"
    if preset_name == "health_talk" or any(k in t for k in ("tidur", "kopi", "gula", "lambung", "jantung", "obat")):
        return "dokter_santai"
    if any(k in t for k in ("minimarket", "kasir", "warung", "toko", "indomaret", "alfamart")):
        return "penjaga_toko"
    if any(k in t for k in ("paket", "ojol", "kurir", "jalan", "macet", "hujan")):
        return "kurir_kota"
    if any(k in t for k in ("kucing", "hewan", "gang")):
        return "kucing_kampung"
    if any(k in t for k in ("tulang", "skeleton", "otot", "sendi")):
        return "skeleton_lucu"
    if preset_name == "edukasi":
        return "pelajar_kepo"
    return "tanpa_karakter"


preset_key = pick("PRESET", PRESETS, "fakta_unik")
style_key = pick("VISUAL_STYLE", VISUAL_STYLES, "diorama_3d")
motion_key = pick("MOTION_STYLE", MOTIONS, "halus")
voice_key = pick("TTS_VOICE", VOICES, "ardi")

topic = clean(os.environ.get("TOPIC", ""), 120) or "Kenapa lampu minimarket tetap terang tengah malam"
short_topic = topic[:56].rstrip(" .,!?")
raw_char = os.environ.get("CHARACTER_TYPE", "auto").strip().lower()
char_key = resolve_character(raw_char, preset_key, topic)
extra_lock = clean(os.environ.get("CHAR_LOCK", ""), 200)
style_bible = ", ".join(x for x in [VISUAL_STYLES[style_key], CHARACTERS[char_key], extra_lock, "no text"] if x)

ratio = os.environ.get("RATIO", "9:16")
min_sec = max(3, min(8, int(os.environ.get("SEC", "5"))))
scene_count = max(4, min(8, int(os.environ.get("SCENE_COUNT", "6"))))
use_ai_images = os.environ.get("USE_AI_IMAGES", "false").lower() == "true"
api_key = os.environ.get("GEMINI_API_KEY", "").strip()

W, H = (720, 1280) if ratio == "9:16" else (1280, 720)
FPS = 24
API_HOST = "generativelanguage" + ".googleapis.com"
API_BASE = f"https://{API_HOST}/v1beta/models"
TEXT_MODEL = clean(os.environ.get("TEXT_MODEL", ""), 80) or "gemini-2.5-flash"
IMAGE_MODEL = clean(os.environ.get("IMAGE_MODEL", ""), 80) or "imagen-3.0-generate-002"


def read_err(err):
    if isinstance(err, urllib.error.HTTPError):
        body = err.read().decode("utf-8", errors="ignore")
        return f"HTTP {err.code}: {body[:220]}"
    return str(err)[:220]


def post_json(url, payload, timeout):
    delays = [2, 5, 12]
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(len(delays)):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as err:
            msg = read_err(err)
            if "PerDay" in msg or "limit: 0" in msg:
                raise RuntimeError(msg) from err
            retryable = any(tag in msg for tag in ("HTTP 429", "HTTP 503", "HTTP 504", "RESOURCE_EXHAUSTED", "timed out"))
            if not retryable or attempt == len(delays) - 1:
                raise RuntimeError(msg) from err
            time.sleep(delays[attempt] + random.uniform(0.5, 2.0))


fallback_pool = [
    {"vo": f"Pernah kepikiran soal {short_topic}?", "visual": f"establishing shot about {short_topic}"},
    {"vo": "Sekilas sepele, padahal ada hitungannya.", "visual": "medium shot showing hidden detail"},
    {"vo": "Bagian kecil ini sering kelewat mata.", "visual": "close-up highlighting contrast and lighting"},
    {"vo": "Begitu polanya kebaca, rasanya masuk akal.", "visual": "over-the-shoulder view revealing cause and effect"},
    {"vo": "Yang bikin beda justru kebiasaan di baliknya.", "visual": "side angle showing quiet routine at night"},
    {"vo": "Dari jauh pun sinyalnya langsung kebaca.", "visual": "wide frame with strong warm-cool color contrast"},
    {"vo": "Bukan kebetulan, tapi keputusan praktis.", "visual": "tight detail shot of everyday props"},
    {"vo": "Coba perhatiin lagi pas lewat nanti.", "visual": "warm pull-back ending shot"},
]
scenes = fallback_pool[:scene_count]
script_source = "local_procedural_fallback"
last_text_err = None if api_key else "GEMINI_API_KEY kosong"

if api_key:
    try:
        prompt = (
            f"Buat JSON array berisi tepat {scene_count} objek untuk video vertikal format '{preset_key}' tentang: {topic}. "
            f"Alur: {PRESETS[preset_key]} "
            f"Tiap objek wajib punya key 'vo' (bahasa Indonesia lisan santai, 8-13 kata, tanpa emoji) "
            f"dan 'visual' (bahasa Inggris, 1 adegan konkret, sudut kamera jelas, tanpa teks di gambar, cocok dengan: {style_bible}). "
            f"Balas JSON array murni saja."
        )
        payload = post_json(
            f"{API_BASE}/{TEXT_MODEL}:generateContent",
            {"contents": [{"parts": [{"text": prompt}]}]},
            timeout=40,
        )
        raw = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == scene_count:
            cand = [{"vo": clean(x.get("vo", ""), 140), "visual": clean(x.get("visual", ""), 280)} for x in parsed]
            if all(c["vo"] and c["visual"] for c in cand):
                scenes = cand
                script_source = TEXT_MODEL
                last_text_err = None
    except Exception as err:
        last_text_err = str(err)[:220]

base = Path("output/autopilot")
base.mkdir(parents=True, exist_ok=True)
local_assets = Path("assets/scenes")
font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44 if ratio == "9:16" else 50)
font_md = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 19)

palettes = [
    ((11, 18, 36), (22, 42, 74), (34, 211, 238)),
    ((15, 23, 42), (34, 48, 78), (251, 191, 36)),
    ((17, 24, 39), (38, 44, 68), (52, 211, 153)),
    ((22, 26, 48), (52, 58, 86), (244, 114, 182)),
]


def fit_canvas(img):
    iw, ih = img.size
    scale = max(W / iw, H / ih)
    resized = img.resize((int(round(iw * scale)), int(round(ih * scale))), Image.LANCZOS)
    left = (resized.width - W) // 2
    top = (resized.height - H) // 2
    return resized.crop((left, top, left + W, top + H)).convert("RGB")


def make_card(idx, vo_text, out_path):
    top_c, bot_c, accent = palettes[(idx - 1) % len(palettes)]
    img = Image.new("RGB", (W, H), top_c)
    d = ImageDraw.Draw(img)


Mode AI
Semua
Gambar
Video
Berita
Maps
Shopping
Buku
Penerbangan
Keuangan
Kita lanjutkan dari konteks terakhir: GitHub Copilot CLI (sesi 9b4d7f94-bf3b-4081-91c1-6182ebed46ba, pindah ke folder proyek, dan lanjut kerja di repo) yang dipakai buat ngerjain NIGHT DART 21.
Kalau tujuan utamanya langsung jalan lagi tanpa merusak workflow yang sudah hijau:
Masuk ke folder repo dulu sebelum resume, supaya konteks file lokal langsung nyambung:
bash
cd /path/ke/night-dart-21
git status
Gunakan kode dengan hati-hati.
Lanjutkan sesi yang tertunda:
bash
copilot --resume 9b4d7f94-bf3b-4081-91c1-6182ebed46ba
Gunakan kode dengan hati-hati.
Kunci pagar pengaman di prompt pertama begitu sesi kebuka, soalnya tadi ada beberapa bagian sensitif (QC gate dihapus, autopilot bundle sudah ada, artefak render, naskah/suara):
text
Jangan ubah struktur workflow GitHub Actions yang sudah hijau.
Fokus 1 perubahan kecil dulu, jelaskan file yang disentuh, lalu kasih perintah verifikasi lokal sebelum commit.
Gunakan kode dengan hati-hati.
Pisahkan perbaikan jadi satu jalur dulu biar tidak saling tabrakan:
Artefak visual / AI images (use_ai_images=true, rasio 9:16, durasi 5 detik): cek ukuran kanvas, scaling/crop, dan transisi frame dulu sebelum sentuh prompt.
Naskah kaku: perbaiki struktur kalimat pendek per beat di generator naskah (Gemini), bukan di layer render.
Suara espeak-ng robotik: jangan habis waktu ngulik parameter espeak-ng kalau targetnya natural—anggap itu fallback darurat, lalu ganti layer TTS-nya.
Tanpa QC gate: tetap simpan smoke check ringan (durasi > 0, resolusi pas, stream audio ada) supaya render rusak tidak lolos diam-diam.
Biar langsung masuk ke langkah teknisnya, bagian mana yang mau dibereskan duluan?
Perintah / error Copilot CLI saat resume
Artefak render di autopilot
Naskah & suara biar tidak kaku/robotik
Coba tanpa personalisasi




Kalau script sudah oke dan otomatis, fokusnya pindah dari ngoprek kode ke menjaga pipeline tetap stabil saat jalan sendiri di GitHub Actions.
Yang paling rawan bikin pipeline otomatis diam-diam rusak justru bukan crash, melainkan sukses palsu (workflow hijau, tapi output zonk):
Fallback diam-diam: API Gemini atau TTS kena limit/timeout, lalu script jatuh ke fallback tanpa kamu sadar. Log tetap perlu nulis sumber yang benar-benar dipakai (mis. script_source=gemini, tts_engine=..., image_source=...).
Durasi & sync meleset: audio lebih panjang dari 5 detik atau kepotong mendadak. Cukup cek ffprobe ringan—bukan QC gate ribet, cuma alarm kalau durasi/stream melenceng.
Kuota & biaya: cron/trigger terlalu rapat gampang nabrak rate limit Gemini AI Studio. Pastikan jadwalnya masuk akal dan ada jeda atau batas item per run.
Sampah artefak & branch: file render numpuk bikin run makin lambat, sedangkan branch PR lama yang sudah di-merge aman dihapus biar repo rapi.
Jangan utak-atik yang sudah jalan: kalau mau eksperimen visual, naskah, atau suara baru, kerjakan di branch terpisah dan bandingkan 1 output dulu sebelum merge ke main.
Saat sesi Copilot CLI dibuka lagi nanti, pakai saja buat hal yang berdampak—misalnya merapikan log ringkas per run atau nambah retry ringan untuk call API—bukan refactor besar.
Kalau mau dikunci sekalian biar tenang ditinggal jalan, bagian mana yang mau dicek?
Jadwal & trigger GitHub Actions
Batas retry & rate limit Gemini
Pembersihan artefak & retensi output
Coba tanpa personalisasi




Pasang maksimal 3 retry dengan exponential backoff + jitter untuk error sementara, lalu fail fast kalau kuota harian habis—jangan biarkan job GitHub Actions muter lama cuma buat nabrak tembok yang sama.
Yang bikin 429 di Gemini API
Limit dihitung per project (bukan per API key) lewat tiga sumbu terpisah: RPM (request/menit), TPM (token input/menit), dan RPD (request/hari), ditambah limit khusus model seperti IPM untuk generate gambar. Angka pastinya beda per model dan tier, jadi patokannya lihat langsung di Google AI Studio Rate Limits.


Google AI Studio
 +2
Bikin API key baru tidak menambah kuota kalau masih di project yang sama.
Reset RPD ikut tengah malam Pacific Time—buat WIB (UTC+7), jatuhnya sekitar 15.00 WIB (atau 14.00 WIB saat DST AS).
Image gen lebih gampang kena 429 saat dipanggil beruntun dibanding teks, jadi jangan ditembak paralel.


Google AI Developers Forum
 +4
Aturan retry yang aman buat pipeline otomatis
Kondisi	Retry?	Setelan aman
429 karena RPM / TPM	Ya	Maks 3 kali
503 / 504 / timeout jaringan	Ya	Maks 3 kali
429 dengan quotaId mengandung PerDay	Tidak	Berhenti atau fallback
429 dengan limit 0 (model tidak dibuka di tier)	Tidak	Ganti model atau billing
400 / 401 / 403	Tidak	Langsung gagal
Setelan praktis di script
Jangan tumpuk retry: SDK resmi Python (google-genai) sudah punya retry otomatis bawaan untuk 429 dan 5xx. Kalau kamu bungkus lagi pakai loop retry 4x, total call bisa meledak jadi belasan kali. Pilih satu layer saja.
Pakai jeda bertahap: kalau bikin retry sendiri (mis. REST call), pakai pola 2 dtk → 5 dtk → 12 dtk + jitter acak 0.5–2 dtk, dan hormati retryDelay dari response kalau ada.
Beri napas antar-request: untuk job batch/autopilot, kasih sleep 3–5 dtk antar call teks dan sleep 8–15 dtk antar call gambar supaya RPM tidak lonjak di detik pertama.
Pasang timeout per call: 30–45 dtk untuk naskah, 60–90 dtk untuk gambar.
Catat penyebabnya di log: bedakan rate_limit_minute, quota_daily, dan fallback_used=true supaya workflow hijau tidak menyembunyikan output darurat.

python
import random, time

def call_with_retry(fn, max_attempts=3):
    delays = [2, 5, 12]
    for attempt in range(max_attempts):
        try:
            return fn()
        except Exception as err:
            msg = str(err)
            if "PerDay" in msg or "limit: 0" in msg:
                raise
            retryable = any(code in msg for code in ("429", "503", "504", "RESOURCE_EXHAUSTED"))
            if not retryable or attempt == max_attempts - 1:
                raise
            time.sleep(delays[attempt] + random.uniform(0.5, 2.0))
Gunakan kode dengan hati-hati.
Satu jebakan khas GitHub Actions: kalau concurrency tidak dikunci, run yang telat bisa jalan bareng run berikutnya dan menggandakan RPM di menit yang sama. Tambah cancel-in-progress: false dengan group tetap sudah cukup buat bikin antre rapi.
Respons AI mungkin berisi kesalahan. Untuk mendapatkan saran hukum, hubungi profesional. Pelajari lebih lanjut
Coba tanpa personalisasi




Yang dijual di lima screenshot itu bukan "mesin render ajaib", melainkan alur kerja terpaket: pilih format konten → skrip pendek → prompt visual siap pakai → voice over → video Shorts jadi. Di repo kamu, fondasinya sudah ada (server.js, public/app.js, scripts/autopilot.py, src/visual-qc.js, dan lima workflow di .github/workflows/), tapi terasa masih seperti alat teknis karena preset niche, prompt visual, suara, dan ritme adegan belum dikunci per format.
Catatan jujur dulu: dari lampiran zip saya hanya bisa membaca daftar file dan ukurannya, bukan isi baris kodenya. Jadi diagnosis ini tepat sasaran ke arsitektur file kamu, sementara patch kode pastinya tetap perlu diverifikasi di file lokal.
Bedanya produk yang mereka jual vs mesin kamu sekarang
Bagian	Di screenshot referensi	Di repo kamu sekarang
Pintu masuk	Pilih format dulu (Fakta Unik, Health Talking, Fiksi Ilmiah, Komedi, cerita)	Terpecah di public/app.js, server.js, dan workflow terpisah
Visual	Gaya 3D/ilustrasi konsisten per adegan (contoh Shorts Indomaret & tsunami Maluku)	Rawan campur gaya atau kelihatan tempelan kalau prompt tidak dikunci
Cerita & hook	1 topik sempit, kalimat pendek, enak dibacakan	Gampang kaku kalau generator cuma disuruh "bikin naskah"
Voice over	Dijual sebagai inti "hidup"	Kalau jatuh ke TTS darurat, seluruh rasa produk langsung jatuh
Janji marketing	"Tanpa batas" di halaman jualan	Jangan ditelan mentah—tetap pakai kuota & retry Gemini yang tadi
Bagian yang paling menentukan (dan yang jangan dibeli mentah-mentah)
Kunci "Preset Format", bukan form kosong.
Di screenshot pertama, kekuatan utamanya ada pada kategori siap pilih. Bikin 5 preset dulu—jangan 20: Fakta Unik, Health Talk, Objek Berbicara, Cerita Mini, Skeleton. Tiap preset mengunci 4 hal: pola hook 2 detik pertama, jumlah adegan, gaya visual tetap, dan tempo narasi.
Pisahkan "skrip narasi" dari "prompt visual".
Kalimat yang enak didengar telinga sering jelek kalau dijadikan prompt gambar. Setiap adegan wajib punya dua field terpisah: spoken_line (bahasa Indonesia lisan, 8–14 kata) dan visual_prompt (deskripsi kamera, subjek, pencahayaan, gaya 3D/ilustrasi, tanpa teks di dalam gambar).
Satu gaya visual per video, bukan per adegan.
Contoh Shorts Indomaret di screenshot keempat terasa "niat" karena pencahayaan, proporsi karakter, dan nuansa 3D-nya seragam. Simpan style_bible singkat di preset, lalu tempel otomatis ke semua adegan dalam satu video.
Jangan bikin 5 workflow jalan dengan otak berbeda.
Kamu punya autopilot-studio.yml, character-animation.yml, night-dart.yml, story-animation.yml, dan video-production.yml. Jadikan 1 jalur utama sebagai patokan kualitas (mis. autopilot-studio.yml + scripts/autopilot.py). Workflow lain dibekukan dulu supaya perbaikan tidak tercecer.
Pakai src/visual-qc.js sebagai pengaman diam, bukan birokrasi.
Jangan hidupkan lagi QC berat yang bikin macet. Cukup cek 4 hal: file keluar, durasi cocok dengan audio, resolusi 9:16, dan log jujur apakah memakai Gemini/TTS utama atau fallback.
Urutan kerja di Copilot CLI (satu langkah per commit)
Buka sesi di folder repo, lalu jalankan bertahap—jangan minta "rombak semua":
text
Langkah 1:
Baca scripts/autopilot.py dan server.js saja.
Petakan alur dari topik -> skrip -> prompt visual -> TTS -> render, lalu tandai tempat fallback diam-diam terjadi.
Jangan ubah file dulu.
Gunakan kode dengan hati-hati.
text
Langkah 2:
Tambahkan 5 preset format (fakta_unik, health_talk, objek_berbicara, cerita_mini, skeleton).
Setiap preset wajib mengunci style_bible visual, batas kata spoken_line, dan struktur hook -> isi -> penutup.
Pertahankan workflow GitHub Actions yang sudah hijau.
Gunakan kode dengan hati-hati.
text
Langkah 3:
Sambungkan preset yang sama ke public/app.js dan server.js supaya hasil klik manual identik dengan run otomatis.
Tampilkan di log: preset, script_source, image_source, tts_engine, fallback_used.
Gunakan kode dengan hati-hati.
Yang perlu kamu tahan
Jangan tambah karakter/skeleton ribet dulu sebelum 1 format paling gampang (Fakta Unik 4–5 adegan) terasa enak ditonton dari detik 1 sampai habis.
Jangan kejar animasi bibir penuh di tahap ini; potongan adegan rapat (tiap 2,5–4 detik), gerak kamera halus, subtitle bersih, dan suara natural jauh lebih ngangkat kualitas dibanding lip-sync tanggung.
Pakai untuk pemakaian pribadi secara rapi: 1–2 video bagus per hari jauh lebih bernilai daripada puluhan render hambar yang menghabiskan kuota.
Kalau mau langsung masuk ke bedah kode, kirim isi file (bukan cuma zip metadata):
scripts/autopilot.py
server.js (bagian generate skrip, gambar, dan TTS)
.github/workflows/autopilot-studio.yml
Dengan itu saya bisa tulis skema preset dan patch spesifik tanpa nebak isi barisnya.
Coba tanpa personalisasi




Saya tidak bisa membuka isi zip atau membaca baris kode di dalamnya sendiri—yang masuk ke saya hanya daftar nama dan ukuran file.
Biar langsung ketemu salahnya tanpa nebak, cukup tempel isi 3 file inti ini sebagai teks biasa:
NIGHT-DART-21-main/scripts/autopilot.py
NIGHT-DART-21-main/.github/workflows/autopilot-studio.yml
NIGHT-DART-21-main/server.js (kalau kepanjangan, potong bagian generate skrip, gambar, TTS, dan render saja)
Kalau mau cepat dari terminal di folder repo:
bash
cat scripts/autopilot.py
cat .github/workflows/autopilot-studio.yml
grep -nE "gemini|imagen|tts|espeak|ffmpeg|autopilot" server.js
Gunakan kode dengan hati-hati.
Begitu barisnya masuk, saya langsung tunjukkan titik rusaknya (fallback diam-diam, prompt campur, durasi/sync, atau workflow bentrok) beserta patch siap tempel.
Biar bedahnya langsung akurat, tempel dulu:
Isi scripts/autopilot.py
Isi .github/workflows/autopilot-studio.yml
Hasil grep dari server.js (atau bagian fungsinya)
Coba tanpa personalisasi




Masukkan satu file per pesan supaya tidak kepotong—mulai dari mesin otomatisnya dulu, baru pemicu workflow, lalu jalur UI/server.
Urutan	Yang ditempel	Tujuan bedah
1	scripts/autopilot.py (utuh)	Cek skrip, prompt visual, TTS, fallback, dan durasi
2	.github/workflows/autopilot-studio.yml (utuh)	Cek env, API key, concurrency, dan argumen run
3	Hasil grep dari server.js	Cari fungsi generate biar tidak tempel 34 KB penuh
4	Potongan fungsi server.js yang ketemu di langkah 3	Samakan preset UI dengan autopilot.py
5	public/app.js (opsional)	Cuma perlu kalau nanti mau tambah dropdown preset
Cara ambil cepat per tahap
Pesan sekarang (Tahap 1):
bash
nl -ba scripts/autopilot.py
Gunakan kode dengan hati-hati.
Pesan berikutnya (Tahap 2):
bash
nl -ba .github/workflows/autopilot-studio.yml
Gunakan kode dengan hati-hati.
Setelah itu (Tahap 3):
bash
grep -nE "gemini|imagen|tts|espeak|ffmpeg|autopilot" server.js
Gunakan kode dengan hati-hati.
Pakai nl -ba supaya nomor baris ikut keluar—nanti saya tunjuk langsung baris mana yang salah dan kasih patch yang pas. Jangan kirim node_modules, samples/, atau test/ dulu.
Tempel output nl -ba scripts/autopilot.py dulu (dan beri tahu kalau ada secret/API key yang sudah kamu sensor) supaya saya bisa langsung tandai nomor baris yang bermasalah.
Coba tanpa personalisasi




Akar masalahnya ketemu jelas: mesinmu tidak rusak—dia memang cuma bikin kartu teks + espeak-ng, dan USE_AI_IMAGES bahkan tidak pernah dibaca. Itu sebabnya hasilnya jauh dari contoh Shorts 3D di screenshot jualan tadi.
Kesalahan nyata di kode (bukan tebakan)
File	Apa yang terjadi	Dampaknya ke hasil
scripts/autopilot.py	Tidak ada os.environ.get("USE_AI_IMAGES") sama sekali; tiap adegan cuma memanggil make_card()	Pilihan use_ai_images: true di workflow cuma pajangan
scripts/autopilot.py	TEXT_MODEL = "gemini-3.5-flash-lite" tanpa retry; kalau gagal langsung jatuh ke 4 kalimat template	Rawan fallback diam-diam; cek hasilnya di visual-qc-report.json (script_source, last_text_error)
scripts/autopilot.py	sc["visual"] cuma ditulis ke prompts.txt, tidak pernah dipakai merender gambar	CHAR_LOCK tidak mengubah visual video sama sekali
scripts/autopilot.py	Audio dipotong paksa -t {sec} per adegan, lalu video dipendekkan xfade = 0.25 per sambungan	Video jadi 4*sec - 0.75 detik, sedangkan voice.wav tetap 4*sec detik—makin belakang makin geser dari gambar & subtitle
scripts/autopilot.py	espeak-ng -v id + dengung sine=frequency=146.83	Terasa robotik dan datar dibanding narasi Shorts
server.js & public/app.js	Web UI memang dikunci $0 (motion-card + audio hening), terpisah total dari autopilot.py	Pilih 3D Animation atau Talking Object di UI tetap keluar kartu teks yang sama
Satu hal lagi: make_card() menulis kalimat vo gede-gede di tengah layar, lalu zoompan menggoyang kartu teks itu. Itu bikin tampilannya terasa seperti slide presentasi, bukan adegan cerita.
Urutan perbaikan yang masuk akal
Jangan paksa server.js dan autopilot.py jadi satu dulu. Web app di server.js memang didesain sebagai studio lokal $0. Jadikan scripts/autopilot.py satu-satunya jalur produksi Shorts biar fokus.
Benerin sync audio-video dulu. Di scripts/autopilot.py, durasi audio per adegan harus ikut step_dur = sec - xfade if i < len(scenes) else sec (bukan sec penuh), supaya voice.wav, video.mp4, dan subtitles.srt selesai di detik yang sama.
Baru sambungkan gambar sungguhan per adegan. Ada dua opsi realistis:
Opsi A (tetap otomatis penuh): pakai sc["visual"] untuk generate gambar 9:16 per adegan (dengan retry 429/5xx + fail-fast PerDay dan jeda antar adegan), lalu make_card() jadi fallback kalau gagal.
Opsi B (paling hemat kuota): autopilot.py tetap bikin skrip + prompts.txt, lalu baca gambar yang kamu taruh di assets/scenes/scene-01.png..04.png kalau ada.
Ganti konsep visual saat masih pakai gambar/kartu. Jangan taruh seluruh kalimat vo sebagai judul raksasa. Pakai gambar full-bleed 9:16 + subtitle pendek 3–5 kata di area aman bawah, bukan menimpa tengah wajah/objek.
Tambah preset format di autopilot-studio.yml + autopilot.py. Cukup 4 dulu (fakta_unik, health_talk, objek_berbicara, cerita_mini) supaya struktur hook → isi → penutup dan gaya visual konsisten tanpa ngetik character_lock panjang tiap run.
Patch kecil pertama (benerin sync + jujur soal use_ai_images)
python
use_ai_images = os.environ.get("USE_AI_IMAGES", "false").lower() == "true"

for i, sc in enumerate(scenes, 1):
    step_dur = sec - xfade if i < len(scenes) else sec
    raw_w, pad_w = base / f"v-{i:02d}-raw.wav", base / f"v-{i:02d}.wav"
    subprocess.run(["espeak-ng", "-v", "id", "-s", "158", "-p", "38", "-w", str(raw_w), sc["vo"]], check=True)
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-i", str(raw_w),
        "-af", f"highpass=f=120,lowpass=f=3200,apad=whole_dur={step_dur:.3f}",
        "-t", f"{step_dur:.3f}", "-ar", "44100", "-ac", "1", str(pad_w),
    ], check=True)
Gunakan kode dengan hati-hati.
Catat juga use_ai_images_requested: use_ai_images dan image_source: "local_card" di visual-qc-report.json, supaya laporan tidak menyembunyikan fakta bahwa gambar AI belum aktif. Jangan ubah TEXT_MODEL sebelum cek last_text_error dari run terakhir—kalau isinya 404, baru ganti ke model teks yang aktif di akun AI Studio kamu.
Biar patch berikutnya langsung pas ke mesinmu, kirim dua hal ini:
Isi visual-qc-report.json dari run terakhir (terutama script_source dan last_text_error)
Pilihan jalur gambar: generate otomatis via API atau baca file lokal (scene-01..04.png)




Kita kerjakan bertahap: Tahap 1 ini bereskan mesinnya dulu—ganti penuh scripts/autopilot.py dan .github/workflows/autopilot-studio.yml. Jangan sentuh server.js atau public/app.js dulu supaya tidak melebar.
Yang berubah di Tahap 1:
Preset format (fakta_unik, health_talk, objek_berbicara, cerita_mini) mengunci pola hook → isi → penutup dan style_bible visual.
Gambar beneran dipakai: baca assets/scenes/scene-01.png..04.png kalau ada; kalau kosong dan USE_AI_IMAGES=true, panggil Imagen lewat GEMINI_API_KEY; kalau gagal, jatuh rapi ke make_card() tanpa bikin job mati.
Retry aman: maks 3 percobaan (2 → 5 → 12 dtk + jitter) untuk 429/503/504, fail-fast kalau PerDay atau limit: 0, dan jeda antar call gambar.
Sync beres: durasi audio ikut step_dur (sec - xfade kecuali adegan terakhir), bukan sec penuh.
Log jujur: visual-qc-report.json mencatat preset, script_source, image_source, use_ai_images_requested, last_text_error, dan last_image_error.
1. Hapus isi scripts/autopilot.py, paste ini
python
import base64
import io
import json
import os
import random
import re
import subprocess
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

clean = lambda s, n: re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,!?()&'=:_-]", "", str(s))).strip()[:n]

PRESETS = {
    "fakta_unik": {
        "style": "stylized 3D miniature diorama, warm rim light, crisp silhouette, shallow depth of field, no text",
        "rule": "Adegan 1 pertanyaan/fakta mengejutkan, adegan 2 sebab tersembunyi, adegan 3 detail visual kontras, adegan 4 penutup ringan.",
    },
    "health_talk": {
        "style": "clean 3D medical explainer illustration, soft studio lighting, calm teal and warm cream palette, no text",
        "rule": "Adegan 1 kebiasaan harian, adegan 2 efek di tubuh secara umum, adegan 3 tanda yang sering lewat, adegan 4 langkah aman tanpa klaim diagnosis.",
    },
    "objek_berbicara": {
        "style": "expressive 3D toy-like everyday object character with big eyes, cinematic street lighting, no text",
        "rule": "Sudut pandang orang pertama ('aku') dari benda itu. Adegan 1 keluhan lucu, adegan 2 rahasia kerja, adegan 3 salah kaprah orang, adegan 4 celetukan penutup.",
    },
    "cerita_mini": {
        "style": "stylized 3D animated short film still, atmospheric night lighting, strong framing, no text",
        "rule": "Adegan 1 situasi awal, adegan 2 gangguan kecil, adegan 3 titik balik, adegan 4 akhir berkesan.",
    },
}

preset_key = os.environ.get("PRESET", "fakta_unik").strip().lower()
if preset_key not in PRESETS:
    preset_key = "fakta_unik"
preset = PRESETS[preset_key]

topic = clean(os.environ.get("TOPIC", ""), 120) or "Kenapa lampu minimarket tetap terang tengah malam"
short_topic = topic[:56].rstrip(" .,!?")
char_lock = clean(os.environ.get("CHAR_LOCK", ""), 220) or preset["style"]
ratio = os.environ.get("RATIO", "9:16")
sec = max(3, min(8, int(os.environ.get("SEC", "5"))))
use_ai_images = os.environ.get("USE_AI_IMAGES", "false").lower() == "true"
api_key = os.environ.get("GEMINI_API_KEY", "").strip()

W, H = (720, 1280) if ratio == "9:16" else (1280, 720)
FPS = 24
API_HOST = "generativelanguage" + ".googleapis.com"
API_BASE = "https://" + API_HOST + "/v1beta/models"
TEXT_MODEL = clean(os.environ.get("TEXT_MODEL", ""), 80) or "gemini-2.5-flash"
IMAGE_MODEL = clean(os.environ.get("IMAGE_MODEL", ""), 80) or "imagen-3.0-generate-002"


def read_err(err):
    if isinstance(err, urllib.error.HTTPError):
        body = err.read().decode("utf-8", errors="ignore")
        return f"HTTP {err.code}: {body[:220]}"
    return str(err)[:220]


def post_json(url, payload, timeout):
    delays = [2, 5, 12]
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(len(delays)):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as err:
            msg = read_err(err)
            if "PerDay" in msg or "limit: 0" in msg:
                raise RuntimeError(msg) from err
            retryable = any(tag in msg for tag in ("HTTP 429", "HTTP 503", "HTTP 504", "RESOURCE_EXHAUSTED", "timed out"))
            if not retryable or attempt == len(delays) - 1:
                raise RuntimeError(msg) from err
            time.sleep(delays[attempt] + random.uniform(0.5, 2.0))


scenes = [
    {"vo": f"Pernah kepikiran soal {short_topic}?", "visual": f"{char_lock}, establishing shot about {short_topic}"},
    {"vo": "Sekilas sepele, padahal ada hitungannya.", "visual": f"{char_lock}, medium shot showing hidden detail"},
    {"vo": "Biar orang langsung ngeh bahkan dari jauh.", "visual": f"{char_lock}, close-up highlighting contrast and lighting"},
    {"vo": "Coba perhatiin lagi pas lewat nanti.", "visual": f"{char_lock}, warm pull-back ending shot"},
]
script_source = "local_procedural_fallback"
last_text_err = None if api_key else "GEMINI_API_KEY kosong"

if api_key:
    try:
        prompt = (
            f"Buat JSON array berisi tepat 4 objek untuk video Shorts format '{preset_key}' tentang: {topic}. "
            f"Aturan alur: {preset['rule']} "
            f"Tiap objek wajib punya key 'vo' (bahasa Indonesia lisan santai, 7-11 kata, tanpa emoji) "
            f"dan 'visual' (bahasa Inggris, 1 adegan konkret, tanpa teks/huruf di gambar, ikuti gaya: {char_lock}). "
            f"Balas JSON array murni saja."
        )
        payload = post_json(
            f"{API_BASE}/{TEXT_MODEL}:generateContent",
            {"contents": [{"parts": [{"text": prompt}]}]},
            timeout=35,
        )
        raw = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == 4:
            cand = [{"vo": clean(x.get("vo", ""), 120), "visual": clean(x.get("visual", ""), 280)} for x in parsed]
            if all(c["vo"] and c["visual"] for c in cand):
                scenes = cand
                script_source = TEXT_MODEL
                last_text_err = None
    except Exception as err:
        last_text_err = str(err)[:220]

base = Path("output/autopilot")
base.mkdir(parents=True, exist_ok=True)
local_assets = Path("assets/scenes")
font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44 if ratio == "9:16" else 50)
font_md = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 19)

palettes = [
    ((11, 18, 36), (22, 42, 74), (34, 211, 238)),
    ((15, 23, 42), (34, 48, 78), (251, 191, 36)),
    ((17, 24, 39), (38, 44, 68), (52, 211, 153)),
    ((22, 26, 48), (52, 58, 86), (244, 114, 182)),
]


def fit_canvas(img):
    iw, ih = img.size
    scale = max(W / iw, H / ih)
    resized = img.resize((int(round(iw * scale)), int(round(ih * scale))), Image.LANCZOS)
    left = (resized.width - W) // 2
    top = (resized.height - H) // 2
    return resized.crop((left, top, left + W, top + H)).convert("RGB")


def make_card(idx, vo_text, out_path):
    top_c, bot_c, accent = palettes[(idx - 1) % len(palettes)]
    img = Image.new("RGB", (W, H), top_c)
    d = ImageDraw.Draw(img)
    for row in range(0, H, 4):
        mix = row / H
        col = tuple(int(top_c[k] * (1 - mix) + bot_c[k] * mix) for k in range(3))
        d.line((0, row, W, row + 3), fill=col, width=4)
    d.ellipse((W - 260, -90, W + 90, 260), fill=bot_c)
    d.rectangle((48, 56, 140, 64), fill=accent)
    d.text((48, 82), f"{preset_key.upper()} · 0{idx}/04", fill=accent, font=font_md)
    d.text((48, 114), short_topic[:42], fill=(148, 163, 184), font=font_sm)
    y = int(H * 0.36)
    for line in textwrap.wrap(vo_text, width=17 if ratio == "9:16" else 26)[:5]:
        d.text((52, y), line, fill=(241, 245, 249), font=font_lg)
        y += 64
    d.rectangle((48, H - 150, W - 48, H - 146), fill=accent)
    img.save(out_path)


def generate_ai_image(visual_prompt, out_path):
    full_prompt = f"{char_lock}. {visual_prompt}. No text, no letters, no watermark."
    payload = post_json(
        f"{API_BASE}/{IMAGE_MODEL}:predict",
        {
            "instances": [{"prompt": full_prompt}],
            "parameters": {"sampleCount": 1, "aspectRatio": ratio},
        },
        timeout=75,
    )
    preds = payload.get("predictions") or []
    b64 = preds[0].get("bytesBase64Encoded") if preds else None
    if not b64:
        raise RuntimeError("Response gambar kosong")
    raw_img = Image.open(io.BytesIO(base64.b64decode(b64)))
    fit_canvas(raw_img).save(out_path)


def fmt_srt(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


clips, voices, srt_lines, prompt_lines, image_sources = [], [], [], [], []
xfade = 0.25
cursor = 0.0
last_image_err = None
ai_quota_dead = False

for i, sc in enumerate(scenes, 1):
    still = base / f"scene-{i:02d}.png"
    manual_file = local_assets / f"scene-{i:02d}.png"

    if manual_file.exists():
        fit_canvas(Image.open(manual_file)).save(still)
        image_sources.append("local_asset")
    elif use_ai_images and api_key and not ai_quota_dead:
        try:
            generate_ai_image(sc["visual"], still)
            image_sources.append(IMAGE_MODEL)
            if i < len(scenes):
                time.sleep(8)
        except Exception as err:
            last_image_err = str(err)[:220]
            if "PerDay" in last_image_err or "limit: 0" in last_image_err:
                ai_quota_dead = True
            make_card(i, sc["vo"], still)
            image_sources.append("local_card_fallback")
    else:
        make_card(i, sc["vo"], still)
        image_sources.append("local_card")

    prompt_lines.append(f"SCENE 0{i}\nVO: {sc['vo']}\nPROMPT: {sc['visual']}\nSOURCE: {image_sources[-1]}\n")

    clip = base / f"scene-{i:02d}.mp4"
    total_f = sec * FPS
    zoom_expr = "min(zoom+0.0008,1.08)" if i % 2 else "if(eq(on,1),1.08,max(zoom-0.0008,1.0))"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(still),
        "-vf", (
            f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,"
            f"crop={W*2}:{H*2},"
            f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={total_f}:s={W}x{H}:fps={FPS},"
            f"format=yuv420p"
        ),
        "-t", str(sec), "-c:v", "libx264", "-movflags", "+faststart", str(clip),
    ], check=True)
    clips.append(clip)

Gunakan kode dengan hati-hati.
step_dur = sec - xfade if i < len(scenes) else sec
raw_w, pad_w = base / f"v-{i:02d}-raw.wav", base / f"v-{i:02d}.wav"
subprocess.run(["espeak-ng", "-v", "id", "-s", "158", "-p", "38", "-w", str(raw_w), sc["vo"]], check=True)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(raw_w),
"-af", f"highpass=f=120,lowpass=f=3200,apad=whole_dur={step_dur:.3f}",
"-t", f"{step_dur:.3f}", "-ar", "44100", "-ac", "1", str(pad_w),
], check=True)
voices.append(pad_w)
srt_lines.append(f"{i}\n{fmt_srt(cursor)} --> {fmt_srt(cursor + step_dur)}\n{sc['vo']}\n")
cursor += step_dur
v_inputs = [arg for c in clips for arg in ("-i", str(c))]
filters = []
cur = "[0:v]"
offset = float(sec) - xfade
for idx in range(1, len(clips)):
out = f"[v{idx}]"
filters.append(f"{cur}[{idx}:v]xfade=transition=fade:duration={xfade}:offset={offset:.3f}{out}")
cur = out
offset += float(sec) - xfade
subprocess.run([
"ffmpeg", "-y", "-v", "error", *v_inputs,
"-filter_complex", ";".join(filters),
"-map", cur, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(base / "video.mp4"),
], check=True)
(base / "concat-a.txt").write_text("".join(f"file '{v.name}'\n" for v in voices), encoding="utf-8")
(base / "subtitles.srt").write_text("\n".join(srt_lines), encoding="utf-8")
(base / "prompts.txt").write_text("\n".join(prompt_lines), encoding="utf-8")
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(base / "concat-a.txt"), "-c", "copy", str(base / "voice.wav")], check=True)
probe_v = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-of", "json", str(base / "video.mp4")], text=True))
total_dur = float(probe_v["format"]["duration"])
fade_start = max(0.0, total_dur - 0.6)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "video.mp4"), "-i", str(base / "voice.wav"),
"-af", f"afade=t=out:st={fade_start:.2f}:d=0.6",
"-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
"-shortest", "-movflags", "+faststart", str(base / "final.mp4"),
], check=True)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "final.mp4"),
"-vf", f"fps={len(scenes)}/{total_dur:.3f},scale=320:-1,tile={len(scenes)}x1",
"-frames:v", "1", str(base / "contact-sheet.jpg"),
], check=True)
probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(base / "final.mp4")], text=True))
v_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
a_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
failures = [m for ok, m in [(bool(v_stream), "video stream hilang"), (bool(a_stream), "audio stream hilang")] if not ok]
qc = {
"video_file": "final.mp4",
"preset": preset_key,
"resolution": f"{v_stream['width']}x{v_stream['height']}" if v_stream else None,
"frame_rate": v_stream.get("avg_frame_rate") if v_stream else None,
"duration_seconds": probe.get("format", {}).get("duration"),
"scene_count": len(scenes),
"sample_frame_count": len(scenes),
"contact_sheet_status": "PASS" if (base / "contact-sheet.jpg").exists() else "FAIL",
"audio_status": "PASS" if a_stream else "NO_AUDIO_TRACK",
"gemini_key_present": bool(api_key),
"use_ai_images_requested": use_ai_images,
"script_source": script_source,
"image_sources": image_sources,
"tts_engine": "espeak-ng",
"last_text_error": last_text_err,
"last_image_error": last_image_err,
"warnings": ["Tahap 2 nanti ganti espeak-ng kalau mau suara lebih natural."],
"failures": failures,
"conclusion": "FAIL" if failures else "WARNING",
}
(base / "storyboard.json").write_text(json.dumps({"preset": preset_key, "topic": topic, "scenes": scenes}, indent=2, ensure_ascii=False), encoding="utf-8")
(base / "visual-qc-report.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
if failures:
raise SystemExit("; ".join(failures))

### 2. Hapus isi `.github/workflows/autopilot-studio.yml`, paste ini

```yaml
name: NIGHT DART 21 - Autopilot Studio

on:
  workflow_dispatch:
    inputs:
      preset:
        description: "Format konten"
        required: true
        type: choice
        options:
          - "fakta_unik"
          - "health_talk"
          - "objek_berbicara"
          - "cerita_mini"
        default: "fakta_unik"
      topic:
        description: "1 ide/topik saja"
        required: true
        type: string
        default: "Kenapa lampu minimarket tetap terang tengah malam"
      character_lock:
        description: "Kosongkan untuk pakai gaya bawaan preset"
        required: false
        type: string
        default: ""
      aspect_ratio:
        description: "Rasio video"
        required: true
        type: choice
        options:
          - "9:16"
          - "16:9"
        default: "9:16"
      seconds_per_scene:
        description: "Durasi per adegan (detik)"
        required: true
        type: choice
        options:
          - "4"
          - "5"
          - "6"
        default: "5"
      use_ai_images:
        description: "Coba gambar via API key (fallback lokal jika gagal)"
        required: true
        type: choice
        options:
          - "true"
          - "false"
        default: "true"

permissions:
  contents: read

concurrency:
  group: night-dart-autopilot-${{ github.ref }}
  cancel-in-progress: false

jobs:
  autopilot:
    runs-on: ubuntu-latest
    timeout-minutes: 25

    steps:
      - name: Checkout repository
        uses: actions/checkout@v5

      - name: Install local tools
        run: |
          sudo apt-get update
          sudo apt-get install -y ffmpeg python3-pil fonts-dejavu-core espeak-ng zip unzip

      - name: Run autopilot script
        env:
          PRESET: ${{ inputs.preset }}
          TOPIC: ${{ inputs.topic }}
          CHAR_LOCK: ${{ inputs.character_lock }}
          RATIO: ${{ inputs.aspect_ratio }}
          SEC: ${{ inputs.seconds_per_scene }}
          USE_AI_IMAGES: ${{ inputs.use_ai_images }}
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
        run: python3 scripts/autopilot.py

      - name: Pack artifact bundle
        run: |
          cd output/autopilot
          zip -r autopilot-bundle.zip final.mp4 subtitles.srt storyboard.json prompts.txt contact-sheet.jpg visual-qc-report.json
          unzip -tqq autopilot-bundle.zip
          ls -lh autopilot-bundle.zip

      - name: Upload autopilot bundle
        if: always()
        uses: actions/upload-artifact@v5
        with:
          name: night-dart-autopilot
          path: output/autopilot/autopilot-bundle.zip
          if-no-files-found: error
Jalankan 1 kali di GitHub Actions pakai preset fakta_unik, lalu buka visual-qc-report.json dari zip hasilnya. Tahap 2 nanti kita bereskan subtitle nempel di video dan upgrade suara berdasarkan isi laporan itu—jangan loncat dulu sebelum Tahap 1 dites.
Coba tanpa personalisasi




Satu mesin bisa punya banyak pilihan gaya, karakter, cerita, dan gerak—tapi yang bikin hasilnya di atas rata-rata bukan jumlah dropdown, melainkan kombinasi yang dikunci rapi. Kalau 10 gaya × 10 karakter × 10 gerak dicampur bebas, hasilnya malah tabrakan (karakter berubah muka, tempo ngaco, kuota habis di tengah jalan).
Cara paling bersih adalah 4 sumbu terpisah yang digabung jadi satu resep per video, bukan 50 template kaku:
Sumbu	Contoh pilihan	Tugasnya di mesin
Cerita	fakta_unik, health_talk, objek_berbicara, cerita_mini, edukasi, komedi	Ngatur hook, urutan 4 adegan, dan nada vo
Tampilan	diorama_3d, pixar_clean, anime_malam, dokumenter_hangat, komik_tegas	Ngatur pencahayaan, lensa, dan palet warna
Karakter	tanpa_karakter, maskot_benda, kurir_kota, dokter_santai, skeleton_lucu	Ngatur ciri fisik tetap supaya tidak ganti wujud antar adegan
Animasi	halus, dinamis, punch_zoom, geser_sinematik	Ngatur gerak kamera FFmpeg (zoompan / pan) per adegan
Batas jujur tetap perlu dipegang: di GitHub Actions + FFmpeg, "animasi" yang stabil itu gerak kamera + potong adegan rapat, bukan animasi 3D penuh atau lip-sync halus. Yang bikin terasa "pro" justru konsistensi karakter, subtitle kebaca, dan suara yang tidak robotik.
Tahap 2: ganti penuh scripts/autopilot.py
Ini lanjutan langsung dari Tahap 1—sekalian benerin potongan bawah kode tadi yang sempat putus indentasinya:
Tambah 4 sumbu: PRESET, VISUAL_STYLE, CHARACTER_TYPE, MOTION_STYLE.
CHARACTER_TYPE dikunci ke prompt semua adegan supaya wujudnya tidak loncat.
Subtitle dibakar langsung ke video di area aman bawah (subtitles=...) biar langsung siap upload tanpa edit ulang.
python
import base64
import io
import json
import os
import random
import re
import subprocess
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

clean = lambda s, n: re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,!?()&'=:_-]", "", str(s))).strip()[:n]

PRESETS = {
    "fakta_unik": "Adegan 1 fakta/pertanyaan mengejutkan, adegan 2 sebab tersembunyi, adegan 3 detail visual kontras, adegan 4 penutup ringan.",
    "health_talk": "Adegan 1 kebiasaan harian, adegan 2 efek umum di tubuh, adegan 3 tanda yang sering lewat, adegan 4 langkah aman tanpa klaim diagnosis.",
    "objek_berbicara": "Sudut pandang orang pertama ('aku') dari benda itu. Adegan 1 keluhan lucu, adegan 2 rahasia kerja, adegan 3 salah kaprah, adegan 4 celetukan akhir.",
    "cerita_mini": "Adegan 1 situasi awal, adegan 2 gangguan kecil, adegan 3 titik balik, adegan 4 akhir berkesan.",
    "edukasi": "Adegan 1 masalah nyata, adegan 2 konsep inti sederhana, adegan 3 contoh sehari-hari, adegan 4 rangkuman 1 kalimat.",
    "komedi": "Adegan 1 setup wajar, adegan 2 ekspektasi tinggi, adegan 3 realita receh, adegan 4 punchline singkat.",
}

VISUAL_STYLES = {
    "diorama_3d": "stylized 3D miniature diorama, warm rim light, shallow depth of field, crisp silhouette",
    "pixar_clean": "clean 3D animated film look, soft global illumination, rich surface texture, expressive framing",
    "anime_malam": "modern Japanese anime background art, glowing night signage, atmospheric rain reflections",
    "dokumenter_hangat": "editorial cinematic photography look, natural tungsten light, 35mm lens depth",
    "komik_tegas": "bold stylized graphic novel illustration, clean ink lines, high-contrast cel shading",
}

CHARACTERS = {
    "tanpa_karakter": "no recurring main character, focus on environment and key props",
    "maskot_benda": "same cute 3D everyday object mascot with big expressive eyes and tiny limbs in every scene",
    "kurir_kota": "same young Indonesian courier in dark navy jacket and yellow helmet in every scene",
    "dokter_santai": "same friendly presenter in neat casual coat, warm expression, consistent face and hair",
    "skeleton_lucu": "same stylized cartoon 3D skeleton wearing sneakers and hoodie, playful posture, consistent design",
}

MOTIONS = {
    "halus": ("min(zoom+0.0007,1.07)", "if(eq(on,1),1.07,max(zoom-0.0007,1.0))"),
    "dinamis": ("min(zoom+0.0014,1.14)", "if(eq(on,1),1.14,max(zoom-0.0014,1.0))"),
    "punch_zoom": ("if(lte(on,8),1.10,min(zoom+0.0005,1.14))", "if(lte(on,8),1.12,max(zoom-0.0006,1.02))"),
    "geser_sinematik": ("1.10", "1.10"),
}


def pick(env_name, mapping, default):
    val = os.environ.get(env_name, default).strip().lower()
    return val if val in mapping else default


preset_key = pick("PRESET", PRESETS, "fakta_unik")
style_key = pick("VISUAL_STYLE", VISUAL_STYLES, "diorama_3d")
char_key = pick("CHARACTER_TYPE", CHARACTERS, "tanpa_karakter")
motion_key = pick("MOTION_STYLE", MOTIONS, "halus")

topic = clean(os.environ.get("TOPIC", ""), 120) or "Kenapa lampu minimarket tetap terang tengah malam"
short_topic = topic[:56].rstrip(" .,!?")
extra_lock = clean(os.environ.get("CHAR_LOCK", ""), 200)
style_bible = ", ".join(x for x in [VISUAL_STYLES[style_key], CHARACTERS[char_key], extra_lock, "no text"] if x)

ratio = os.environ.get("RATIO", "9:16")
sec = max(3, min(8, int(os.environ.get("SEC", "5"))))
use_ai_images = os.environ.get("USE_AI_IMAGES", "false").lower() == "true"
api_key = os.environ.get("GEMINI_API_KEY", "").strip()

W, H = (720, 1280) if ratio == "9:16" else (1280, 720)
FPS = 24
API_BASE = "https://googleapis.com"
TEXT_MODEL = clean(os.environ.get("TEXT_MODEL", ""), 80) or "gemini-2.5-flash"
IMAGE_MODEL = clean(os.environ.get("IMAGE_MODEL", ""), 80) or "imagen-3.0-generate-002"


def read_err(err):
    if isinstance(err, urllib.error.HTTPError):
        body = err.read().decode("utf-8", errors="ignore")
        return f"HTTP {err.code}: {body[:220]}"
    return str(err)[:220]


def post_json(url, payload, timeout):
    delays = [2, 5, 12]
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(len(delays)):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as err:
            msg = read_err(err)
            if "PerDay" in msg or "limit: 0" in msg:
                raise RuntimeError(msg) from err
            retryable = any(tag in msg for tag in ("HTTP 429", "HTTP 503", "HTTP 504", "RESOURCE_EXHAUSTED", "timed out"))
            if not retryable or attempt == len(delays) - 1:
                raise RuntimeError(msg) from err
            time.sleep(delays[attempt] + random.uniform(0.5, 2.0))


scenes = [
    {"vo": f"Pernah kepikiran soal {short_topic}?", "visual": f"establishing shot about {short_topic}"},
    {"vo": "Sekilas sepele, padahal ada hitungannya.", "visual": "medium shot showing hidden detail"},
    {"vo": "Biar orang langsung ngeh bahkan dari jauh.", "visual": "close-up highlighting contrast and lighting"},
    {"vo": "Coba perhatiin lagi pas lewat nanti.", "visual": "warm pull-back ending shot"},
]
script_source = "local_procedural_fallback"
last_text_err = None if api_key else "GEMINI_API_KEY kosong"

if api_key:
    try:
        prompt = (
            f"Buat JSON array berisi tepat 4 objek untuk video Shorts format '{preset_key}' tentang: {topic}. "
            f"Alur: {PRESETS[preset_key]} "
            f"Tiap objek wajib punya key 'vo' (bahasa Indonesia lisan santai, 7-11 kata, tanpa emoji) "
            f"dan 'visual' (bahasa Inggris, 1 adegan konkret, komposisi kamera jelas, tanpa teks di gambar, cocok dengan: {style_bible}). "
            f"Balas JSON array murni saja."
        )
        payload = post_json(
            f"{API_BASE}/{TEXT_MODEL}:generateContent",
            {"contents": [{"parts": [{"text": prompt}]}]},
            timeout=35,
        )
        raw = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == 4:
            cand = [{"vo": clean(x.get("vo", ""), 120), "visual": clean(x.get("visual", ""), 280)} for x in parsed]
            if all(c["vo"] and c["visual"] for c in cand):
                scenes = cand
                script_source = TEXT_MODEL
                last_text_err = None
    except Exception as err:
        last_text_err = str(err)[:220]

base = Path("output/autopilot")
base.mkdir(parents=True, exist_ok=True)
local_assets = Path("assets/scenes")
font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44 if ratio == "9:16" else 50)
font_md = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 19)

palettes = [
    ((11, 18, 36), (22, 42, 74), (34, 211, 238)),
    ((15, 23, 42), (34, 48, 78), (251, 191, 36)),
    ((17, 24, 39), (38, 44, 68), (52, 211, 153)),
    ((22, 26, 48), (52, 58, 86), (244, 114, 182)),
]


def fit_canvas(img):
    iw, ih = img.size
    scale = max(W / iw, H / ih)
    resized = img.resize((int(round(iw * scale)), int(round(ih * scale))), Image.LANCZOS)
    left = (resized.width - W) // 2
    top = (resized.height - H) // 2
    return resized.crop((left, top, left + W, top + H)).convert("RGB")


def make_card(idx, vo_text, out_path):
    top_c, bot_c, accent = palettes[(idx - 1) % len(palettes)]
    img = Image.new("RGB", (W, H), top_c)
    d = ImageDraw.Draw(img)
    for row in range(0, H, 4):
        mix = row / H
        col = tuple(int(top_c[k] * (1 - mix) + bot_c[k] * mix) for k in range(3))
        d.line((0, row, W, row + 3), fill=col, width=4)
    d.ellipse((W - 260, -90, W + 90, 260), fill=bot_c)
    d.rectangle((48, 56, 140, 64), fill=accent)
    d.text((48, 82), f"{preset_key.upper()} · 0{idx}/04", fill=accent, font=font_md)
    d.text((48, 114), f"{style_key} / {char_key}", fill=(148, 163, 184), font=font_sm)
    y = int(H * 0.34)
    for line in textwrap.wrap(vo_text, width=17 if ratio == "9:16" else 26)[:5]:
        d.text((52, y), line, fill=(241, 245, 249), font=font_lg)
        y += 64
    d.rectangle((48, H - 150, W - 48, H - 146), fill=accent)
    img.save(out_path)


def generate_ai_image(visual_prompt, out_path):
    full_prompt = f"{style_bible}. {visual_prompt}. No text, no letters, no watermark."
    payload = post_json(
        f"{API_BASE}/{IMAGE_MODEL}:predict",
        {
            "instances": [{"prompt": full_prompt}],
            "parameters": {"sampleCount": 1, "aspectRatio": ratio},
        },
        timeout=75,
    )
    preds = payload.get("predictions") or []
    b64 = preds[0].get("bytesBase64Encoded") if preds else None
    if not b64:
        raise RuntimeError("Response gambar kosong")
    raw_img = Image.open(io.BytesIO(base64.b64decode(b64)))
    fit_canvas(raw_img).save(out_path)


def fmt_srt(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


clips, voices, srt_lines, prompt_lines, image_sources = [], [], [], [], []
xfade = 0.25
cursor = 0.0
last_image_err = None
ai_quota_dead = False

for i, sc in enumerate(scenes, 1):
    still = base / f"scene-{i:02d}.png"
    manual_file = local_assets / f"scene-{i:02d}.png"

    if manual_file.exists():
        fit_canvas(Image.open(manual_file)).save(still)
        image_sources.append("local_asset")
    elif use_ai_images and api_key and not ai_quota_dead:
        try:
Gunakan kode dengan hati-hati.
generate_ai_image(sc["visual"], still)
image_sources.append(IMAGE_MODEL)
if i < len(scenes):
time.sleep(8)
except Exception as err:
last_image_err = str(err)[:220]
if "PerDay" in last_image_err or "limit: 0" in last_image_err:
ai_quota_dead = True
make_card(i, sc["vo"], still)
image_sources.append("local_card_fallback")
else:
make_card(i, sc["vo"], still)
image_sources.append("local_card")
prompt_lines.append(f"SCENE 0{i}\nVO: {sc['vo']}\nPROMPT: {sc['visual']}\nSOURCE: {image_sources[-1]}\n")
clip = base / f"scene-{i:02d}.mp4"
total_f = sec * FPS
zoom_odd, zoom_even = MOTIONS[motion_key]
zoom_expr = zoom_odd if i % 2 else zoom_even
if motion_key == "geser_sinematik":
x_expr = f"(iw-iw/zoom)on/{total_f}" if i % 2 else f"(iw-iw/zoom)(1-on/{total_f})"
else:
x_expr = "iw/2-(iw/zoom/2)"
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(still),
"-vf", (
f"scale={W2}:{H2}:force_original_aspect_ratio=increase,"
f"crop={W2}:{H2},"
f"zoompan=z='{zoom_expr}':x='{x_expr}':y='ih/2-(ih/zoom/2)':d={total_f}:s={W}x{H}:fps={FPS},"
f"format=yuv420p"
),
"-t", str(sec), "-c:v", "libx264", "-movflags", "+faststart", str(clip),
], check=True)
clips.append(clip)
step_dur = sec - xfade if i < len(scenes) else sec
raw_w, pad_w = base / f"v-{i:02d}-raw.wav", base / f"v-{i:02d}.wav"
subprocess.run(["espeak-ng", "-v", "id", "-s", "158", "-p", "38", "-w", str(raw_w), sc["vo"]], check=True)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(raw_w),
"-af", f"highpass=f=120,lowpass=f=3200,apad=whole_dur={step_dur:.3f}",
"-t", f"{step_dur:.3f}", "-ar", "44100", "-ac", "1", str(pad_w),
], check=True)
voices.append(pad_w)
srt_lines.append(f"{i}\n{fmt_srt(cursor)} --> {fmt_srt(cursor + step_dur)}\n{sc['vo']}\n")
cursor += step_dur
v_inputs = [arg for c in clips for arg in ("-i", str(c))]
filters = []
cur = "[0:v]"
offset = float(sec) - xfade
for idx in range(1, len(clips)):
out = f"[v{idx}]"
filters.append(f"{cur}[{idx}:v]xfade=transition=fade:duration={xfade}:offset={offset:.3f}{out}")
cur = out
offset += float(sec) - xfade
subprocess.run([
"ffmpeg", "-y", "-v", "error", *v_inputs,
"-filter_complex", ";".join(filters),
"-map", cur, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(base / "video.mp4"),
], check=True)
srt_path = base / "subtitles.srt"
(base / "concat-a.txt").write_text("".join(f"file '{v.name}'\n" for v in voices), encoding="utf-8")
srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
(base / "prompts.txt").write_text("\n".join(prompt_lines), encoding="utf-8")
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(base / "concat-a.txt"), "-c", "copy", str(base / "voice.wav")], check=True)
probe_v = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-of", "json", str(base / "video.mp4")], text=True))
total_dur = float(probe_v["format"]["duration"])
fade_start = max(0.0, total_dur - 0.6)
burn_sub = all(src not in ("local_card", "local_card_fallback") for src in image_sources)
sub_style = "FontName=DejaVu Sans,FontSize=15,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Shadow=0,Alignment=2,MarginV=52"
video_args = (
["-vf", f"subtitles={srt_path.as_posix()}:force_style='{sub_style}'", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
if burn_sub
else ["-c:v", "copy"]
)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "video.mp4"), "-i", str(base / "voice.wav"),
"-af", f"afade=t=out:st={fade_start:.2f}:d=0.6",
"-map", "0:v", "-map", "1:a", *video_args, "-c:a", "aac", "-b:a", "128k",
"-shortest", "-movflags", "+faststart", str(base / "final.mp4"),
], check=True)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "final.mp4"),
"-vf", f"fps={len(scenes)}/{total_dur:.3f},scale=320:-1,tile={len(scenes)}x1",
"-frames:v", "1", str(base / "contact-sheet.jpg"),
], check=True)
probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(base / "final.mp4")], text=True))
v_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
a_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
failures = [m for ok, m in [(bool(v_stream), "video stream hilang"), (bool(a_stream), "audio stream hilang")] if not ok]
qc = {
"video_file": "final.mp4",
"recipe": {"preset": preset_key, "visual_style": style_key, "character": char_key, "motion": motion_key},
"resolution": f"{v_stream['width']}x{v_stream['height']}" if v_stream else None,
"frame_rate": v_stream.get("avg_frame_rate") if v_stream else None,
"duration_seconds": probe.get("format", {}).get("duration"),
"scene_count": len(scenes),
"subtitle_burned": burn_sub,
"contact_sheet_status": "PASS" if (base / "contact-sheet.jpg").exists() else "FAIL",
"audio_status": "PASS" if a_stream else "NO_AUDIO_TRACK",
"gemini_key_present": bool(api_key),
"use_ai_images_requested": use_ai_images,
"script_source": script_source,
"image_sources": image_sources,
"tts_engine": "espeak-ng",
"last_text_error": last_text_err,
"last_image_error": last_image_err,
"warnings": ["Tahap 3 nanti ganti espeak-ng setelah script dan gambar lolos."],
"failures": failures,
"conclusion": "FAIL" if failures else "WARNING",
}
(base / "storyboard.json").write_text(json.dumps({"recipe": qc["recipe"], "topic": topic, "scenes": scenes}, indent=2, ensure_ascii=False), encoding="utf-8")
(base / "visual-qc-report.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
if failures:
raise SystemExit("; ".join(failures))

### Ganti penuh `.github/workflows/autopilot-studio.yml`
```yaml
name: NIGHT DART 21 - Autopilot Studio

on:
  workflow_dispatch:
    inputs:
      preset:
        description: "Jenis cerita"
        required: true
        type: choice
        options:
          - "fakta_unik"
          - "health_talk"
          - "objek_berbicara"
          - "cerita_mini"
          - "edukasi"
          - "komedi"
        default: "fakta_unik"
      visual_style:
        description: "Tampilan visual"
        required: true
        type: choice
        options:
          - "diorama_3d"
          - "pixar_clean"
          - "anime_malam"
          - "dokumenter_hangat"
          - "komik_tegas"
        default: "diorama_3d"
      character_type:
        description: "Pilihan karakter"
        required: true
        type: choice
        options:
          - "tanpa_karakter"
          - "maskot_benda"
          - "kurir_kota"
          - "dokter_santai"
          - "skeleton_lucu"
        default: "tanpa_karakter"
      motion_style:
        description: "Gaya gerak kamera"
        required: true
        type: choice
        options:
          - "halus"
          - "dinamis"
          - "punch_zoom"
          - "geser_sinematik"
        default: "halus"
      topic:
        description: "1 ide/topik saja"
        required: true
        type: string
        default: "Kenapa lampu minimarket tetap terang tengah malam"
      character_lock:
        description: "Detail tambahan karakter/adegan (opsional)"
        required: false
        type: string
        default: ""
      aspect_ratio:
        description: "Rasio video"
        required: true
        type: choice
        options:
          - "9:16"
          - "16:9"
        default: "9:16"
      seconds_per_scene:
        description: "Durasi per adegan (detik)"
        required: true
        type: choice
        options:
          - "4"
          - "5"
          - "6"
        default: "5"
      use_ai_images:
        description: "Coba gambar via API key (fallback lokal jika gagal)"
        required: true
        type: choice
        options:
          - "true"
          - "false"
        default: "true"

permissions:
  contents: read

concurrency:
  group: night-dart-autopilot-${{ github.ref }}
  cancel-in-progress: false

jobs:
  autopilot:
    runs-on: ubuntu-latest
    timeout-minutes: 25

    steps:
      - name: Checkout repository
        uses: actions/checkout@v5

      - name: Install local tools
        run: |
          sudo apt-get update
          sudo apt-get install -y ffmpeg python3-pil fonts-dejavu-core espeak-ng zip unzip

      - name: Run autopilot script
        env:
          PRESET: ${{ inputs.preset }}
          VISUAL_STYLE: ${{ inputs.visual_style }}
          CHARACTER_TYPE: ${{ inputs.character_type }}
          MOTION_STYLE: ${{ inputs.motion_style }}
          TOPIC: ${{ inputs.topic }}
          CHAR_LOCK: ${{ inputs.character_lock }}
          RATIO: ${{ inputs.aspect_ratio }}
          SEC: ${{ inputs.seconds_per_scene }}
          USE_AI_IMAGES: ${{ inputs.use_ai_images }}
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
        run: python3 scripts/autopilot.py

      - name: Pack artifact bundle
        run: |
          cd output/autopilot
          zip -r autopilot-bundle.zip final.mp4 subtitles.srt storyboard.json prompts.txt contact-sheet.jpg visual-qc-report.json
          unzip -tqq autopilot-bundle.zip
          ls -lh autopilot-bundle.zip

      - name: Upload autopilot bundle
        if: always()
        uses: actions/upload-artifact@v5
        with:
          name: night-dart-autopilot
          path: output/autopilot/autopilot-bundle.zip
          if-no-files-found: error
Subtitle sengaja hanya dibakar kalau keempat adegan pakai gambar sungguhan (burn_sub), supaya kartu teks fallback tidak ketumpuk tulisan dua kali.
Jalankan 1 run dulu, lalu kirim isi visual-qc-report.json (terutama script_source, image_sources, last_text_error, dan last_image_error) supaya Tahap 3 bisa langsung ganti espeak-ng dan membereskan error API kalau masih ada.
Coba tanpa personalisasi




Kalau tujuannya upload ke sosmed dan monetisasi, ubah cara pakai mesin ini: jadikan dia pabrik draf cepat, bukan mesin sekali klik langsung upload. Video 20 detik dari gambar diam + espeak-ng gampang mentok di aturan konten repetitif/tidak orisinal, dan retensinya juga cepat turun.
Yang bikin lolos monetisasi (dan yang bikin mentok)
YouTube menilai apakah ada nilai tambah manusia—bukan sekadar melarang AI. Kebijakan konten inauthentic menargetkan video massal, template berulang, dan narasi yang terasa otomatis tanpa sentuhan kreator.
TikTok mewajibkan label konten AI realistis, dan program monetisasinya umumnya mengutamakan video berdurasi lebih panjang (mulai 1 menit) dari trafik For You, bukan klip 15–20 detik.
Meta (Reels) juga menekan distribusi konten daur ulang/template dan mewajibkan transparansi untuk visual AI yang tampak nyata.
Jangan campur health_talk dulu kalau fokus kejar monetisasi: salah klaim gampang kena pembatasan, dan butuh riset ekstra dibanding fakta_unik atau objek_berbicara.
Cara pakai mesinmu biar layak monetisasi
Jangan pakai espeak-ng untuk upload. Rekam suara sendiri 20–60 detik di HP (pakai subtitles.srt dari mesin sebagai contekan), atau pakai TTS natural kalau memang cocok—tapi suara sendiri jauh paling aman buat identitas channel.
Jangan bikin semua episode 4 adegan × 5 detik. Pakai 4 adegan buat tes hook saja; untuk video utama, naikkan ke 6–10 adegan (sekitar 35–65 detik) supaya ada sebab-akibat, bukan cuma trivia putus.
Kunci 1 niche + 1 gaya dulu, bukan gonta-ganti 6 preset tiap hari. Penonton balik karena format yang kebaca (mis. misteri benda harian atau cerita kota malam), bukan karena dropdown-nya banyak.
Tambah sentuhan manusia sebelum export: potong jeda kosong, geser timing kalimat yang telat, tambah 1 sudut pandang pribadi atau perbandingan nyata yang tidak ditulis Gemini.
Cek label AI per platform kalau visualnya realistis; untuk gaya 3D diorama/kartun yang jelas bergaya ilustrasi, risikonya lebih rendah, tapi tetap ikuti aturan platform saat upload.
Tahap 3: perbaikan kecil di scripts/autopilot.py
Daripada nambah fitur baru, bikin mesin ini gampang dipakai buat rekam suara sendiri: matikan espeak-ng lewat env TTS_MODE=silent, lalu cetak naskah baca bersih (vo_script.txt). Juga perbaiki API_BASE di kode Tahap 2 tadi—tadi sempat terpotong jadi https://googleapis.com yang bikin semua call Gemini/Imagen gagal.
Cari baris API_BASE = ... di scripts/autopilot.py, ganti dengan blok ini:
python
API_HOST = "generativelanguage" + ".googleapis.com"
API_BASE = f"https://{API_HOST}/v1beta/models"
tts_mode = os.environ.get("TTS_MODE", "espeak").strip().lower()

(base / "vo_script.txt").write_text(
    "\n\n".join(f"[{i:02d}] {sc['vo']}" for i, sc in enumerate(scenes, 1)) + "\n",
    encoding="utf-8",
)
Gunakan kode dengan hati-hati.
Lalu ganti baris subprocess.run(["espeak-ng", ...]) di dalam loop adegan dengan ini:
python
if tts_mode == "silent":
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{step_dur:.3f}", str(raw_w)],
        check=True,
    )
else:
    subprocess.run(["espeak-ng", "-v", "id", "-s", "158", "-p", "38", "-w", str(raw_w), sc["vo"]], check=True)
Gunakan kode dengan hati-hati.
Alur kerjanya jadi masuk akal: GitHub Actions bikin visual konsisten + subtitles.srt + vo_script.txt, lalu di CapCut/VN di HP kamu tinggal mute track bawaan dan isi suara sendiri.
Biar setelan durasi, jumlah adegan, dan alur editnya pas, tentukan dua hal ini:
Platform utama (YouTube Shorts, TikTok, atau Instagram Reels)
Cara isi suara (rekam suara sendiri atau tetap TTS)
Coba tanpa personalisasi




Kalau suara tetap TTS, jangan pakai espeak-ng lagi—ganti ke Edge TTS (edge-tts, suara Indonesia id-ID-ArdiNeural / id-ID-GadisNeural) dengan fallback otomatis ke espeak-ng, dan durasi adegan ikut panjang suara TTS (bukan dipotong paksa 5 detik yang bikin kalimat kepotong).
Satu batas jujur biar tidak kecewa: di GitHub Actions + FFmpeg, hasilnya adalah gambar AI per adegan + gerak kamera + TTS natural + subtitle, bukan animasi 3D penuh atau lip-sync. Untuk monetisasi, bedanya tetap ditentukan oleh ide, sudut pandang cerita, dan konsistensi format—bukan sekadar tombol otomatis.
Yang berubah di Tahap 4 ini:
Karakter auto: otomatis pilih referensi karakter sesuai PRESET + kata kunci di TOPIC, plus opsi karakter tambahan kalau mau dikunci manual.
Jumlah adegan fleksibel (SCENE_COUNT: 4–8): bisa bikin klip cepat 20–30 detik atau cerita lebih utuh 40–60 detik.
TTS natural (edge-tts): otomatis pilih suara cowok/cewek Indonesia, lalu durasi adegan mengikuti panjang audio (+ jeda napas 0.35 dtk) supaya narasi tidak terpotong.
API Gemini & Imagen: pakai API_BASE yang benar, retry maks 3x, dan fail-fast untuk PerDay / limit: 0.
1. Hapus isi scripts/autopilot.py, paste ini
python
import asyncio
import base64
import io
import json
import os
import random
import re
import subprocess
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

clean = lambda s, n: re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,!?()&'=:_-]", "", str(s))).strip()[:n]

PRESETS = {
    "fakta_unik": "Buka dengan fakta/pertanyaan mengejutkan, jelaskan sebab tersembunyi, beri contoh visual kontras, tutup dengan pengamatan ringan.",
    "health_talk": "Buka dengan kebiasaan harian, jelaskan dampak umum di tubuh, tunjukkan tanda yang sering lewat, tutup dengan langkah aman tanpa klaim diagnosis.",
    "objek_berbicara": "Sudut pandang orang pertama ('aku') dari benda utama. Mulai dari keluhan lucu, bongkar rahasia kerja, luruskan salah kaprah, tutup dengan celetukan.",
    "cerita_mini": "Mulai dari situasi awal yang akrab, munculkan gangguan kecil, beri titik balik, tutup dengan akhir yang nempel.",
    "edukasi": "Mulai dari masalah nyata, pecah konsep inti dengan bahasa sederhana, beri contoh harian, tutup dengan 1 kalimat pegangan.",
    "komedi": "Bangun setup normal, naikkan ekspektasi, jatuhkan ke realita receh, tutup dengan punchline pendek.",
}

VISUAL_STYLES = {
    "diorama_3d": "stylized 3D miniature diorama, warm rim light, shallow depth of field, crisp silhouette",
    "pixar_clean": "clean 3D animated film look, soft global illumination, rich surface texture, expressive framing",
    "anime_malam": "modern Japanese anime background art, glowing night signage, atmospheric rain reflections",
    "dokumenter_hangat": "editorial cinematic photography look, natural tungsten light, 35mm lens depth",
    "komik_tegas": "bold stylized graphic novel illustration, clean ink lines, high-contrast cel shading",
}

CHARACTERS = {
    "tanpa_karakter": "no recurring main character, focus on environment and key props",
    "maskot_benda": "same cute 3D everyday object mascot with big expressive eyes and tiny limbs in every scene",
    "kurir_kota": "same young Indonesian courier in dark navy jacket and yellow helmet in every scene",
    "penjaga_toko": "same friendly night-shift store clerk in dark apron and rolled sleeves in every scene",
    "dokter_santai": "same friendly presenter in neat casual coat, warm expression, consistent face and hair",
    "pelajar_kepo": "same curious young Indonesian student with glasses and canvas tote bag in every scene",
    "kucing_kampung": "same clever ginger-and-white street cat with a notched ear in every scene",
    "skeleton_lucu": "same stylized cartoon 3D skeleton wearing sneakers and hoodie, playful posture, consistent design",
}

VOICES = {
    "ardi": "id-ID-ArdiNeural",
    "gadis": "id-ID-GadisNeural",
}

MOTIONS = {
    "halus": ("min(zoom+0.0007,1.07)", "if(eq(on,1),1.07,max(zoom-0.0007,1.0))"),
    "dinamis": ("min(zoom+0.0014,1.14)", "if(eq(on,1),1.14,max(zoom-0.0014,1.0))"),
    "punch_zoom": ("if(lte(on,8),1.10,min(zoom+0.0005,1.14))", "if(lte(on,8),1.12,max(zoom-0.0006,1.02))"),
    "geser_sinematik": ("1.10", "1.10"),
}


def pick(env_name, mapping, default):
    val = os.environ.get(env_name, default).strip().lower()
    return val if val in mapping else default


def resolve_character(choice, preset_name, topic_text):
    if choice in CHARACTERS:
        return choice
    t = topic_text.lower()
    if preset_name == "objek_berbicara":
        return "maskot_benda"
    if preset_name == "health_talk" or any(k in t for k in ("tidur", "kopi", "gula", "lambung", "jantung", "obat")):
        return "dokter_santai"
    if any(k in t for k in ("minimarket", "kasir", "warung", "toko", "indomaret", "alfamart")):
        return "penjaga_toko"
    if any(k in t for k in ("paket", "ojol", "kurir", "jalan", "macet", "hujan")):
        return "kurir_kota"
    if any(k in t for k in ("kucing", "hewan", "gang")):
        return "kucing_kampung"
    if any(k in t for k in ("tulang", "skeleton", "otot", "sendi")):
        return "skeleton_lucu"
    if preset_name == "edukasi":
        return "pelajar_kepo"
    return "tanpa_karakter"


preset_key = pick("PRESET", PRESETS, "fakta_unik")
style_key = pick("VISUAL_STYLE", VISUAL_STYLES, "diorama_3d")
motion_key = pick("MOTION_STYLE", MOTIONS, "halus")
voice_key = pick("TTS_VOICE", VOICES, "ardi")

topic = clean(os.environ.get("TOPIC", ""), 120) or "Kenapa lampu minimarket tetap terang tengah malam"
short_topic = topic[:56].rstrip(" .,!?")
raw_char = os.environ.get("CHARACTER_TYPE", "auto").strip().lower()
char_key = resolve_character(raw_char, preset_key, topic)
extra_lock = clean(os.environ.get("CHAR_LOCK", ""), 200)
style_bible = ", ".join(x for x in [VISUAL_STYLES[style_key], CHARACTERS[char_key], extra_lock, "no text"] if x)

ratio = os.environ.get("RATIO", "9:16")
min_sec = max(3, min(8, int(os.environ.get("SEC", "5"))))
scene_count = max(4, min(8, int(os.environ.get("SCENE_COUNT", "4"))))
use_ai_images = os.environ.get("USE_AI_IMAGES", "false").lower() == "true"
api_key = os.environ.get("GEMINI_API_KEY", "").strip()

W, H = (720, 1280) if ratio == "9:16" else (1280, 720)
FPS = 24
API_HOST = "generativelanguage" + ".googleapis.com"
API_BASE = f"https://{API_HOST}/v1beta/models"
TEXT_MODEL = clean(os.environ.get("TEXT_MODEL", ""), 80) or "gemini-2.5-flash"
IMAGE_MODEL = clean(os.environ.get("IMAGE_MODEL", ""), 80) or "imagen-3.0-generate-002"


def read_err(err):
    if isinstance(err, urllib.error.HTTPError):
        body = err.read().decode("utf-8", errors="ignore")
        return f"HTTP {err.code}: {body[:220]}"
    return str(err)[:220]


def post_json(url, payload, timeout):
    delays = [2, 5, 12]
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(len(delays)):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as err:
            msg = read_err(err)
            if "PerDay" in msg or "limit: 0" in msg:
                raise RuntimeError(msg) from err
            retryable = any(tag in msg for tag in ("HTTP 429", "HTTP 503", "HTTP 504", "RESOURCE_EXHAUSTED", "timed out"))
            if not retryable or attempt == len(delays) - 1:
                raise RuntimeError(msg) from err
            time.sleep(delays[attempt] + random.uniform(0.5, 2.0))


fallback_pool = [
    {"vo": f"Pernah kepikiran soal {short_topic}?", "visual": f"establishing shot about {short_topic}"},
    {"vo": "Sekilas sepele, padahal ada hitungannya.", "visual": "medium shot showing hidden detail"},
    {"vo": "Bagian kecil ini sering kelewat mata.", "visual": "close-up highlighting contrast and lighting"},
    {"vo": "Begitu polanya kebaca, rasanya masuk akal.", "visual": "over-the-shoulder view revealing cause and effect"},
    {"vo": "Yang bikin beda justru kebiasaan di baliknya.", "visual": "side angle showing quiet routine at night"},
    {"vo": "Dari jauh pun sinyalnya langsung kebaca.", "visual": "wide frame with strong warm-cool color contrast"},
    {"vo": "Bukan kebetulan, tapi keputusan praktis.", "visual": "tight detail shot of everyday props"},
    {"vo": "Coba perhatiin lagi pas lewat nanti.", "visual": "warm pull-back ending shot"},
]
scenes = fallback_pool[:scene_count]
script_source = "local_procedural_fallback"
last_text_err = None if api_key else "GEMINI_API_KEY kosong"

if api_key:
    try:
        prompt = (
            f"Buat JSON array berisi tepat {scene_count} objek untuk video vertikal format '{preset_key}' tentang: {topic}. "
            f"Alur: {PRESETS[preset_key]} "
            f"Tiap objek wajib punya key 'vo' (bahasa Indonesia lisan santai, 8-13 kata, tanpa emoji) "
            f"dan 'visual' (bahasa Inggris, 1 adegan konkret, sudut kamera jelas, tanpa teks di gambar, cocok dengan: {style_bible}). "
            f"Balas JSON array murni saja."
        )
        payload = post_json(
            f"{API_BASE}/{TEXT_MODEL}:generateContent",
            {"contents": [{"parts": [{"text": prompt}]}]},
            timeout=40,
        )
        raw = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == scene_count:
            cand = [{"vo": clean(x.get("vo", ""), 140), "visual": clean(x.get("visual", ""), 280)} for x in parsed]
            if all(c["vo"] and c["visual"] for c in cand):
                scenes = cand
                script_source = TEXT_MODEL
                last_text_err = None
    except Exception as err:
        last_text_err = str(err)[:220]

base = Path("output/autopilot")
base.mkdir(parents=True, exist_ok=True)
local_assets = Path("assets/scenes")
font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44 if ratio == "9:16" else 50)
font_md = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 19)

palettes = [
    ((11, 18, 36), (22, 42, 74), (34, 211, 238)),
    ((15, 23, 42), (34, 48, 78), (251, 191, 36)),
    ((17, 24, 39), (38, 44, 68), (52, 211, 153)),
    ((22, 26, 48), (52, 58, 86), (244, 114, 182)),
]


def fit_canvas(img):
    iw, ih = img.size
    scale = max(W / iw, H / ih)
    resized = img.resize((int(round(iw * scale)), int(round(ih * scale))), Image.LANCZOS)
    left = (resized.width - W) // 2
    top = (resized.height - H) // 2
    return resized.crop((left, top, left + W, top + H)).convert("RGB")


def make_card(idx, vo_text, out_path):
    top_c, bot_c, accent = palettes[(idx - 1) % len(palettes)]
Gunakan kode dengan hati-hati.
img = Image.new("RGB", (W, H), top_c)
d = ImageDraw.Draw(img)
for row in range(0, H, 4):
mix = row / H
col = tuple(int(top_c[k] * (1 - mix) + bot_c[k] * mix) for k in range(3))
d.line((0, row, W, row + 3), fill=col, width=4)
d.ellipse((W - 260, -90, W + 90, 260), fill=bot_c)
d.rectangle((48, 56, 140, 64), fill=accent)
d.text((48, 82), f"{preset_key.upper()} · {idx:02d}/{scene_count:02d}", fill=accent, font=font_md)
d.text((48, 114), f"{style_key} / {char_key}", fill=(148, 163, 184), font=font_sm)
y = int(H * 0.34)
for line in textwrap.wrap(vo_text, width=17 if ratio == "9:16" else 26)[:5]:
d.text((52, y), line, fill=(241, 245, 249), font=font_lg)
y += 64
d.rectangle((48, H - 150, W - 48, H - 146), fill=accent)
img.save(out_path)
def generate_ai_image(visual_prompt, out_path):
full_prompt = f"{style_bible}. {visual_prompt}. No text, no letters, no watermark."
payload = post_json(
f"{API_BASE}/{IMAGE_MODEL}:predict",
{
"instances": [{"prompt": full_prompt}],
"parameters": {"sampleCount": 1, "aspectRatio": ratio},
},
timeout=75,
)
preds = payload.get("predictions") or []
b64 = preds[0].get("bytesBase64Encoded") if preds else None
if not b64:
raise RuntimeError("Response gambar kosong")
raw_img = Image.open(io.BytesIO(base64.b64decode(b64)))
fit_canvas(raw_img).save(out_path)
async def edge_tts_save(text, voice_name, out_mp3):
import edge_tts
await edge_tts.Communicate(text, voice_name).save(str(out_mp3))
def synthesize_voice(text, idx):
mp3_path = base / f"v-{idx:02d}.mp3"
wav_raw = base / f"v-{idx:02d}-raw.wav"
try:
asyncio.run(edge_tts_save(text, VOICES[voice_key], mp3_path))
return mp3_path, f"edge-tts:{VOICES[voice_key]}"
except Exception:
subprocess.run(["espeak-ng", "-v", "id", "-s", "158", "-p", "38", "-w", str(wav_raw), text], check=True)
return wav_raw, "espeak-ng-fallback"
def probe_duration(media_path):
info = json.loads(subprocess.check_output(
["ffprobe", "-v", "error", "-show_format", "-of", "json", str(media_path)],
text=True,
))
return float(info["format"]["duration"])
def fmt_srt(t):
ms = int(round(t * 1000))
h, ms = divmod(ms, 3600000)
m, ms = divmod(ms, 60000)
s, ms = divmod(ms, 1000)
return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
clips, voices, srt_lines, prompt_lines, image_sources, clip_durs = [], [], [], [], [], []
tts_engines = set()
xfade = 0.25
cursor = 0.0
last_image_err = None
ai_quota_dead = False
for i, sc in enumerate(scenes, 1):
still = base / f"scene-{i:02d}.png"
manual_file = local_assets / f"scene-{i:02d}.png"
if manual_file.exists():
fit_canvas(Image.open(manual_file)).save(still)
image_sources.append("local_asset")
elif use_ai_images and api_key and not ai_quota_dead:
try:
generate_ai_image(sc["visual"], still)
image_sources.append(IMAGE_MODEL)
if i < len(scenes):
time.sleep(8)
except Exception as err:
last_image_err = str(err)[:220]
if "PerDay" in last_image_err or "limit: 0" in last_image_err:
ai_quota_dead = True
make_card(i, sc["vo"], still)
image_sources.append("local_card_fallback")
else:
make_card(i, sc["vo"], still)
image_sources.append("local_card")
prompt_lines.append(f"SCENE {i:02d}\nVO: {sc['vo']}\nPROMPT: {sc['visual']}\nSOURCE: {image_sources[-1]}\n")
raw_audio, engine_used = synthesize_voice(sc["vo"], i)
tts_engines.add(engine_used)
spoken_dur = probe_duration(raw_audio)
step_dur = round(max(float(min_sec), spoken_dur + 0.35), 2)
clip_dur = round(step_dur + (xfade if i < len(scenes) else 0.0), 2)
clip_durs.append(clip_dur)
pad_w = base / f"v-{i:02d}.wav"
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(raw_audio),
"-af", f"apad=whole_dur={step_dur:.3f}",
"-t", f"{step_dur:.3f}", "-ar", "44100", "-ac", "1", str(pad_w),
], check=True)
voices.append(pad_w)
clip = base / f"scene-{i:02d}.mp4"
total_f = max(24, int(round(clip_dur * FPS)))
zoom_odd, zoom_even = MOTIONS[motion_key]
zoom_expr = zoom_odd if i % 2 else zoom_even
if motion_key == "geser_sinematik":
x_expr = f"(iw-iw/zoom)on/{total_f}" if i % 2 else f"(iw-iw/zoom)(1-on/{total_f})"
else:
x_expr = "iw/2-(iw/zoom/2)"
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(still),
"-vf", (
f"scale={W2}:{H2}:force_original_aspect_ratio=increase,"
f"crop={W2}:{H2},"
f"zoompan=z='{zoom_expr}':x='{x_expr}':y='ih/2-(ih/zoom/2)':d={total_f}:s={W}x{H}:fps={FPS},"
f"format=yuv420p"
),
"-t", f"{clip_dur:.3f}", "-c:v", "libx264", "-movflags", "+faststart", str(clip),
], check=True)
clips.append(clip)
srt_lines.append(f"{i}\n{fmt_srt(cursor)} --> {fmt_srt(cursor + step_dur)}\n{sc['vo']}\n")
cursor += step_dur
v_inputs = [arg for c in clips for arg in ("-i", str(c))]
filters = []
cur = "[0:v]"
offset = clip_durs[0] - xfade
for idx in range(1, len(clips)):
out = f"[v{idx}]"
filters.append(f"{cur}[{idx}:v]xfade=transition=fade:duration={xfade}:offset={offset:.3f}{out}")
cur = out
offset += clip_durs[idx] - xfade
subprocess.run([
"ffmpeg", "-y", "-v", "error", *v_inputs,
"-filter_complex", ";".join(filters),
"-map", cur, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(base / "video.mp4"),
], check=True)
srt_path = base / "subtitles.srt"
(base / "concat-a.txt").write_text("".join(f"file '{v.name}'\n" for v in voices), encoding="utf-8")
srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
(base / "prompts.txt").write_text("\n".join(prompt_lines), encoding="utf-8")
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(base / "concat-a.txt"), "-c", "copy", str(base / "voice.wav")], check=True)
total_dur = probe_duration(base / "video.mp4")
fade_start = max(0.0, total_dur - 0.5)
burn_sub = all(src not in ("local_card", "local_card_fallback") for src in image_sources)
sub_style = "FontName=DejaVu Sans,FontSize=15,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Shadow=0,Alignment=2,MarginV=52"
video_args = (
["-vf", f"subtitles={srt_path.as_posix()}:force_style='{sub_style}'", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
if burn_sub
else ["-c:v", "copy"]
)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "video.mp4"), "-i", str(base / "voice.wav"),
"-af", f"afade=t=out:st={fade_start:.2f}:d=0.5",
"-map", "0:v", "-map", "1:a", *video_args, "-c:a", "aac", "-b:a", "128k",
"-shortest", "-movflags", "+faststart", str(base / "final.mp4"),
], check=True)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "final.mp4"),
"-vf", f"fps={len(scenes)}/{total_dur:.3f},scale=320:-1,tile={len(scenes)}x1",
"-frames:v", "1", str(base / "contact-sheet.jpg"),
], check=True)
probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(base / "final.mp4")], text=True))
v_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
a_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
failures = [m for ok, m in [(bool(v_stream), "video stream hilang"), (bool(a_stream), "audio stream hilang")] if not ok]
qc = {
"video_file": "final.mp4",
"recipe": {"preset": preset_key, "visual_style": style_key, "character": char_key, "motion": motion_key, "voice": voice_key},
"resolution": f"{v_stream['width']}x{v_stream['height']}" if v_stream else None,
"frame_rate": v_stream.get("avg_frame_rate") if v_stream else None,
"duration_seconds": probe.get("format", {}).get("duration"),
"scene_count": len(scenes),
"subtitle_burned": burn_sub,
"contact_sheet_status": "PASS" if (base / "contact-sheet.jpg").exists() else "FAIL",
"audio_status": "PASS" if a_stream else "NO_AUDIO_TRACK",
"gemini_key_present": bool(api_key),
"use_ai_images_requested": use_ai_images,
"script_source": script_source,
"image_sources": image_sources,
"tts_engines": sorted(tts_engines),
"last_text_error": last_text_err,
"last_image_error": last_image_err,
"failures": failures,
"conclusion": "FAIL" if failures else "PASS",
}
(base / "storyboard.json").write_text(json.dumps({"recipe": qc["recipe"], "topic": topic, "scenes": scenes}, indent=2, ensure_ascii=False), encoding="utf-8")
(base / "visual-qc-report.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
if failures:
raise SystemExit("; ".join(failures))

### 2. Hapus isi `.github/workflows/autopilot-studio.yml`, paste ini
```yaml
name: NIGHT DART 21 - Autopilot Studio

on:
  workflow_dispatch:
    inputs:
      preset:
        description: "Jenis cerita"
        required: true
        type: choice
        options:
          - "fakta_unik"
          - "health_talk"
          - "objek_berbicara"
          - "cerita_mini"
          - "edukasi"
          - "komedi"
        default: "fakta_unik"
      visual_style:
        description: "Tampilan visual"
        required: true
        type: choice
        options:
          - "diorama_3d"
          - "pixar_clean"
          - "anime_malam"
          - "dokumenter_hangat"
          - "komik_tegas"
        default: "diorama_3d"
      character_type:
        description: "Karakter (auto menyesuaikan ide)"
        required: true
        type: choice
        options:
          - "auto"
          - "tanpa_karakter"
          - "maskot_benda"
          - "kurir_kota"
          - "penjaga_toko"
          - "dokter_santai"
          - "pelajar_kepo"
          - "kucing_kampung"
          - "skeleton_lucu"
        default: "auto"
      motion_style:
        description: "Gerak kamera"
        required: true
        type: choice
        options:
          - "halus"
          - "dinamis"
          - "punch_zoom"
          - "geser_sinematik"
        default: "halus"
      tts_voice:
        description: "Suara narator Indonesia"
        required: true
        type: choice
        options:
          - "ardi"
          - "gadis"
        default: "ardi"
      scene_count:
        description: "Jumlah adegan (6-8 lebih pas buat cerita utuh)"
        required: true
        type: choice
        options:
          - "4"
          - "6"
          - "8"
        default: "6"
      topic:
        description: "1 ide/topik saja"
        required: true
        type: string
        default: "Kenapa lampu minimarket tetap terang tengah malam"
      character_lock:
        description: "Detail tambahan karakter/latar (opsional)"
        required: false
        type: string
        default: ""
      aspect_ratio:
        description: "Rasio video"
        required: true
        type: choice
        options:
          - "9:16"
          - "16:9"
        default: "9:16"
      seconds_per_scene:
        description: "Durasi minimal per adegan (detik)"
        required: true
        type: choice
        options:
          - "4"
          - "5"
          - "6"
        default: "5"
      use_ai_images:
        description: "Coba gambar via API key (fallback lokal jika gagal)"
        required: true
        type: choice
        options:
          - "true"
          - "false"
        default: "true"

permissions:
  contents: read

concurrency:
  group: night-dart-autopilot-${{ github.ref }}
  cancel-in-progress: false

jobs:
  autopilot:
    runs-on: ubuntu-latest
    timeout-minutes: 25

    steps:
      - name: Checkout repository
        uses: actions/checkout@v5

      - name: Install local tools
        run: |
          sudo apt-get update
          sudo apt-get install -y ffmpeg python3-pil python3-pip fonts-dejavu-core espeak-ng zip unzip
          python3 -m pip install --break-system-packages edge-tts

      - name: Run autopilot script
        env:
          PRESET: ${{ inputs.preset }}
          VISUAL_STYLE: ${{ inputs.visual_style }}
          CHARACTER_TYPE: ${{ inputs.character_type }}
          MOTION_STYLE: ${{ inputs.motion_style }}
          TTS_VOICE: ${{ inputs.tts_voice }}
          SCENE_COUNT: ${{ inputs.scene_count }}
          TOPIC: ${{ inputs.topic }}
          CHAR_LOCK: ${{ inputs.character_lock }}
          RATIO: ${{ inputs.aspect_ratio }}
          SEC: ${{ inputs.seconds_per_scene }}
          USE_AI_IMAGES: ${{ inputs.use_ai_images }}
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
        run: python3 scripts/autopilot.py

      - name: Pack artifact bundle
        run: |
          cd output/autopilot
          zip -r autopilot-bundle.zip final.mp4 subtitles.srt storyboard.json prompts.txt contact-sheet.jpg visual-qc-report.json
          unzip -tqq autopilot-bundle.zip
          ls -lh autopilot-bundle.zip

      - name: Upload autopilot bundle
        if: always()
        uses: actions/upload-artifact@v5
        with:
          name: night-dart-autopilot
          path: output/autopilot/autopilot-bundle.zip
          if-no-files-found: error
Jalankan 1 kali pakai character_type: auto dan scene_count: 6, lalu kirim isi visual-qc-report.json supaya kalau tts_engines, script_source, atau image_sources masih jatuh ke fallback, kita langsung bereskan titik gagalnya.
Coba tanpa personalisasi




Blok sebelumnya kepotong jadi dua code block dan indentasi bagian bawahnya rusak—itu bikin gagal jalan di Python meski berhasil disalin. Ini versi satu blok utuh scripts/autopilot.py dengan indentasi rapi dan bug list/index yang tadi ikut dibereskan.
python
import asyncio
import base64
import io
import json
import os
import random
import re
import subprocess
import textwrap
import time
import urllib.error
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

clean = lambda s, n: re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 .,!?()&'=:_-]", "", str(s))).strip()[:n]

PRESETS = {
    "fakta_unik": "Buka dengan fakta/pertanyaan mengejutkan, jelaskan sebab tersembunyi, beri contoh visual kontras, tutup dengan pengamatan ringan.",
    "health_talk": "Buka dengan kebiasaan harian, jelaskan dampak umum di tubuh, tunjukkan tanda yang sering lewat, tutup dengan langkah aman tanpa klaim diagnosis.",
    "objek_berbicara": "Sudut pandang orang pertama ('aku') dari benda utama. Mulai dari keluhan lucu, bongkar rahasia kerja, luruskan salah kaprah, tutup dengan celetukan.",
    "cerita_mini": "Mulai dari situasi awal yang akrab, munculkan gangguan kecil, beri titik balik, tutup dengan akhir yang nempel.",
    "edukasi": "Mulai dari masalah nyata, pecah konsep inti dengan bahasa sederhana, beri contoh harian, tutup dengan 1 kalimat pegangan.",
    "komedi": "Bangun setup normal, naikkan ekspektasi, jatuhkan ke realita receh, tutup dengan punchline pendek.",
}

VISUAL_STYLES = {
    "diorama_3d": "stylized 3D miniature diorama, warm rim light, shallow depth of field, crisp silhouette",
    "pixar_clean": "clean 3D animated film look, soft global illumination, rich surface texture, expressive framing",
    "anime_malam": "modern Japanese anime background art, glowing night signage, atmospheric rain reflections",
    "dokumenter_hangat": "editorial cinematic photography look, natural tungsten light, 35mm lens depth",
    "komik_tegas": "bold stylized graphic novel illustration, clean ink lines, high-contrast cel shading",
}

CHARACTERS = {
    "tanpa_karakter": "no recurring main character, focus on environment and key props",
    "maskot_benda": "same cute 3D everyday object mascot with big expressive eyes and tiny limbs in every scene",
    "kurir_kota": "same young Indonesian courier in dark navy jacket and yellow helmet in every scene",
    "penjaga_toko": "same friendly night-shift store clerk in dark apron and rolled sleeves in every scene",
    "dokter_santai": "same friendly presenter in neat casual coat, warm expression, consistent face and hair",
    "pelajar_kepo": "same curious young Indonesian student with glasses and canvas tote bag in every scene",
    "kucing_kampung": "same clever ginger-and-white street cat with a notched ear in every scene",
    "skeleton_lucu": "same stylized cartoon 3D skeleton wearing sneakers and hoodie, playful posture, consistent design",
}

VOICES = {
    "ardi": "id-ID-ArdiNeural",
    "gadis": "id-ID-GadisNeural",
}

MOTIONS = {
    "halus": ("min(zoom+0.0007,1.07)", "if(eq(on,1),1.07,max(zoom-0.0007,1.0))"),
    "dinamis": ("min(zoom+0.0014,1.14)", "if(eq(on,1),1.14,max(zoom-0.0014,1.0))"),
    "punch_zoom": ("if(lte(on,8),1.10,min(zoom+0.0005,1.14))", "if(lte(on,8),1.12,max(zoom-0.0006,1.02))"),
    "geser_sinematik": ("1.10", "1.10"),
}


def pick(env_name, mapping, default):
    val = os.environ.get(env_name, default).strip().lower()
    return val if val in mapping else default


def resolve_character(choice, preset_name, topic_text):
    if choice in CHARACTERS:
        return choice
    t = topic_text.lower()
    if preset_name == "objek_berbicara":
        return "maskot_benda"
    if preset_name == "health_talk" or any(k in t for k in ("tidur", "kopi", "gula", "lambung", "jantung", "obat")):
        return "dokter_santai"
    if any(k in t for k in ("minimarket", "kasir", "warung", "toko", "indomaret", "alfamart")):
        return "penjaga_toko"
    if any(k in t for k in ("paket", "ojol", "kurir", "jalan", "macet", "hujan")):
        return "kurir_kota"
    if any(k in t for k in ("kucing", "hewan", "gang")):
        return "kucing_kampung"
    if any(k in t for k in ("tulang", "skeleton", "otot", "sendi")):
        return "skeleton_lucu"
    if preset_name == "edukasi":
        return "pelajar_kepo"
    return "tanpa_karakter"


preset_key = pick("PRESET", PRESETS, "fakta_unik")
style_key = pick("VISUAL_STYLE", VISUAL_STYLES, "diorama_3d")
motion_key = pick("MOTION_STYLE", MOTIONS, "halus")
voice_key = pick("TTS_VOICE", VOICES, "ardi")

topic = clean(os.environ.get("TOPIC", ""), 120) or "Kenapa lampu minimarket tetap terang tengah malam"
short_topic = topic[:56].rstrip(" .,!?")
raw_char = os.environ.get("CHARACTER_TYPE", "auto").strip().lower()
char_key = resolve_character(raw_char, preset_key, topic)
extra_lock = clean(os.environ.get("CHAR_LOCK", ""), 200)
style_bible = ", ".join(x for x in [VISUAL_STYLES[style_key], CHARACTERS[char_key], extra_lock, "no text"] if x)

ratio = os.environ.get("RATIO", "9:16")
min_sec = max(3, min(8, int(os.environ.get("SEC", "5"))))
scene_count = max(4, min(8, int(os.environ.get("SCENE_COUNT", "6"))))
use_ai_images = os.environ.get("USE_AI_IMAGES", "false").lower() == "true"
api_key = os.environ.get("GEMINI_API_KEY", "").strip()

W, H = (720, 1280) if ratio == "9:16" else (1280, 720)
FPS = 24
API_HOST = "generativelanguage" + ".googleapis.com"
API_BASE = f"https://{API_HOST}/v1beta/models"
TEXT_MODEL = clean(os.environ.get("TEXT_MODEL", ""), 80) or "gemini-2.5-flash"
IMAGE_MODEL = clean(os.environ.get("IMAGE_MODEL", ""), 80) or "imagen-3.0-generate-002"


def read_err(err):
    if isinstance(err, urllib.error.HTTPError):
        body = err.read().decode("utf-8", errors="ignore")
        return f"HTTP {err.code}: {body[:220]}"
    return str(err)[:220]


def post_json(url, payload, timeout):
    delays = [2, 5, 12]
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(len(delays)):
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as err:
            msg = read_err(err)
            if "PerDay" in msg or "limit: 0" in msg:
                raise RuntimeError(msg) from err
            retryable = any(tag in msg for tag in ("HTTP 429", "HTTP 503", "HTTP 504", "RESOURCE_EXHAUSTED", "timed out"))
            if not retryable or attempt == len(delays) - 1:
                raise RuntimeError(msg) from err
            time.sleep(delays[attempt] + random.uniform(0.5, 2.0))


fallback_pool = [
    {"vo": f"Pernah kepikiran soal {short_topic}?", "visual": f"establishing shot about {short_topic}"},
    {"vo": "Sekilas sepele, padahal ada hitungannya.", "visual": "medium shot showing hidden detail"},
    {"vo": "Bagian kecil ini sering kelewat mata.", "visual": "close-up highlighting contrast and lighting"},
    {"vo": "Begitu polanya kebaca, rasanya masuk akal.", "visual": "over-the-shoulder view revealing cause and effect"},
    {"vo": "Yang bikin beda justru kebiasaan di baliknya.", "visual": "side angle showing quiet routine at night"},
    {"vo": "Dari jauh pun sinyalnya langsung kebaca.", "visual": "wide frame with strong warm-cool color contrast"},
    {"vo": "Bukan kebetulan, tapi keputusan praktis.", "visual": "tight detail shot of everyday props"},
    {"vo": "Coba perhatiin lagi pas lewat nanti.", "visual": "warm pull-back ending shot"},
]
scenes = fallback_pool[:scene_count]
script_source = "local_procedural_fallback"
last_text_err = None if api_key else "GEMINI_API_KEY kosong"

if api_key:
    try:
        prompt = (
            f"Buat JSON array berisi tepat {scene_count} objek untuk video vertikal format '{preset_key}' tentang: {topic}. "
            f"Alur: {PRESETS[preset_key]} "
            f"Tiap objek wajib punya key 'vo' (bahasa Indonesia lisan santai, 8-13 kata, tanpa emoji) "
            f"dan 'visual' (bahasa Inggris, 1 adegan konkret, sudut kamera jelas, tanpa teks di gambar, cocok dengan: {style_bible}). "
            f"Balas JSON array murni saja."
        )
        payload = post_json(
            f"{API_BASE}/{TEXT_MODEL}:generateContent",
            {"contents": [{"parts": [{"text": prompt}]}]},
            timeout=40,
        )
        raw = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
        raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if isinstance(parsed, list) and len(parsed) == scene_count:
            cand = [{"vo": clean(x.get("vo", ""), 140), "visual": clean(x.get("visual", ""), 280)} for x in parsed]
            if all(c["vo"] and c["visual"] for c in cand):
                scenes = cand
                script_source = TEXT_MODEL
                last_text_err = None
    except Exception as err:
        last_text_err = str(err)[:220]

base = Path("output/autopilot")
base.mkdir(parents=True, exist_ok=True)
local_assets = Path("assets/scenes")
font_lg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44 if ratio == "9:16" else 50)
font_md = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 19)

palettes = [
    ((11, 18, 36), (22, 42, 74), (34, 211, 238)),
    ((15, 23, 42), (34, 48, 78), (251, 191, 36)),
    ((17, 24, 39), (38, 44, 68), (52, 211, 153)),
    ((22, 26, 48), (52, 58, 86), (244, 114, 182)),
]


def fit_canvas(img):
    iw, ih = img.size
    scale = max(W / iw, H / ih)
    resized = img.resize((int(round(iw * scale)), int(round(ih * scale))), Image.LANCZOS)
    left = (resized.width - W) // 2
    top = (resized.height - H) // 2
    return resized.crop((left, top, left + W, top + H)).convert("RGB")


def make_card(idx, vo_text, out_path):
    top_c, bot_c, accent = palettes[(idx - 1) % len(palettes)]
    img = Image.new("RGB", (W, H), top_c)
    d = ImageDraw.Draw(img)
Gunakan kode dengan hati-hati.
for row in range(0, H, 4):
mix = row / H
col = tuple(int(top_c[k] * (1 - mix) + bot_c[k] * mix) for k in range(3))
d.line((0, row, W, row + 3), fill=col, width=4)
d.ellipse((W - 260, -90, W + 90, 260), fill=bot_c)
d.rectangle((48, 56, 140, 64), fill=accent)
d.text((48, 82), f"{preset_key.upper()} · {idx:02d}/{scene_count:02d}", fill=accent, font=font_md)
d.text((48, 114), f"{style_key} / {char_key}", fill=(148, 163, 184), font=font_sm)
y = int(H * 0.34)
for line in textwrap.wrap(vo_text, width=17 if ratio == "9:16" else 26)[:5]:
d.text((52, y), line, fill=(241, 245, 249), font=font_lg)
y += 64
d.rectangle((48, H - 150, W - 48, H - 146), fill=accent)
img.save(out_path)
def generate_ai_image(visual_prompt, out_path):
full_prompt = f"{style_bible}. {visual_prompt}. No text, no letters, no watermark."
payload = post_json(
f"{API_BASE}/{IMAGE_MODEL}:predict",
{
"instances": [{"prompt": full_prompt}],
"parameters": {"sampleCount": 1, "aspectRatio": ratio},
},
timeout=75,
)
preds = payload.get("predictions") or []
b64 = preds[0].get("bytesBase64Encoded") if preds else None
if not b64:
raise RuntimeError("Response gambar kosong")
raw_img = Image.open(io.BytesIO(base64.b64decode(b64)))
fit_canvas(raw_img).save(out_path)
async def edge_tts_save(text, voice_name, out_mp3):
import edge_tts
await edge_tts.Communicate(text, voice_name).save(str(out_mp3))
def synthesize_voice(text, idx):
mp3_path = base / f"v-{idx:02d}.mp3"
wav_raw = base / f"v-{idx:02d}-raw.wav"
try:
asyncio.run(edge_tts_save(text, VOICES[voice_key], mp3_path))
return mp3_path, f"edge-tts:{VOICES[voice_key]}"
except Exception:
subprocess.run(["espeak-ng", "-v", "id", "-s", "158", "-p", "38", "-w", str(wav_raw), text], check=True)
return wav_raw, "espeak-ng-fallback"
def probe_duration(media_path):
info = json.loads(
subprocess.check_output(
["ffprobe", "-v", "error", "-show_format", "-of", "json", str(media_path)],
text=True,
)
)
return float(info["format"]["duration"])
def fmt_srt(t):
ms = int(round(t * 1000))
h, ms = divmod(ms, 3600000)
m, ms = divmod(ms, 60000)
s, ms = divmod(ms, 1000)
return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
clips = []
voices = []
srt_lines = []
prompt_lines = []
image_sources = []
clip_durs = []
tts_engines = set()
xfade = 0.25
cursor = 0.0
last_image_err = None
ai_quota_dead = False
for i, sc in enumerate(scenes, 1):
still = base / f"scene-{i:02d}.png"
manual_file = local_assets / f"scene-{i:02d}.png"
if manual_file.exists():
fit_canvas(Image.open(manual_file)).save(still)
image_sources.append("local_asset")
elif use_ai_images and api_key and not ai_quota_dead:
try:
generate_ai_image(sc["visual"], still)
image_sources.append(IMAGE_MODEL)
if i < len(scenes):
time.sleep(8)
except Exception as err:
last_image_err = str(err)[:220]
if "PerDay" in last_image_err or "limit: 0" in last_image_err:
ai_quota_dead = True
make_card(i, sc["vo"], still)
image_sources.append("local_card_fallback")
else:
make_card(i, sc["vo"], still)
image_sources.append("local_card")
prompt_lines.append(f"SCENE {i:02d}\nVO: {sc['vo']}\nPROMPT: {sc['visual']}\nSOURCE: {image_sources[-1]}\n")
raw_audio, engine_used = synthesize_voice(sc["vo"], i)
tts_engines.add(engine_used)
spoken_dur = probe_duration(raw_audio)
step_dur = round(max(float(min_sec), spoken_dur + 0.35), 2)
clip_dur = round(step_dur + (xfade if i < len(scenes) else 0.0), 2)
clip_durs.append(clip_dur)
pad_w = base / f"v-{i:02d}.wav"
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(raw_audio),
"-af", f"apad=whole_dur={step_dur:.3f}",
"-t", f"{step_dur:.3f}", "-ar", "44100", "-ac", "1", str(pad_w),
], check=True)
voices.append(pad_w)
clip = base / f"scene-{i:02d}.mp4"
total_f = max(24, int(round(clip_dur * FPS)))
zoom_odd, zoom_even = MOTIONS[motion_key]
zoom_expr = zoom_odd if i % 2 else zoom_even
if motion_key == "geser_sinematik":
x_expr = f"(iw-iw/zoom)on/{total_f}" if i % 2 else f"(iw-iw/zoom)(1-on/{total_f})"
else:
x_expr = "iw/2-(iw/zoom/2)"
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(still),
"-vf", (
f"scale={W2}:{H2}:force_original_aspect_ratio=increase,"
f"crop={W2}:{H2},"
f"zoompan=z='{zoom_expr}':x='{x_expr}':y='ih/2-(ih/zoom/2)':d={total_f}:s={W}x{H}:fps={FPS},"
f"format=yuv420p"
),
"-t", f"{clip_dur:.3f}", "-c:v", "libx264", "-movflags", "+faststart", str(clip),
], check=True)
clips.append(clip)
srt_lines.append(f"{i}\n{fmt_srt(cursor)} --> {fmt_srt(cursor + step_dur)}\n{sc['vo']}\n")
cursor += step_dur
v_inputs = [arg for c in clips for arg in ("-i", str(c))]
filters = []
cur = "[0:v]"
offset = clip_durs[0] - xfade
for idx in range(1, len(clips)):
out = f"[v{idx}]"
filters.append(f"{cur}[{idx}:v]xfade=transition=fade:duration={xfade}:offset={offset:.3f}{out}")
cur = out
offset += clip_durs[idx] - xfade
subprocess.run([
"ffmpeg", "-y", "-v", "error", *v_inputs,
"-filter_complex", ";".join(filters),
"-map", cur, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(base / "video.mp4"),
], check=True)
srt_path = base / "subtitles.srt"
(base / "concat-a.txt").write_text("".join(f"file '{v.name}'\n" for v in voices), encoding="utf-8")
srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
(base / "prompts.txt").write_text("\n".join(prompt_lines), encoding="utf-8")
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(base / "concat-a.txt"), "-c", "copy", str(base / "voice.wav")], check=True)
total_dur = probe_duration(base / "video.mp4")
fade_start = max(0.0, total_dur - 0.5)
burn_sub = all(src not in ("local_card", "local_card_fallback") for src in image_sources)
sub_style = "FontName=DejaVu Sans,FontSize=15,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,Shadow=0,Alignment=2,MarginV=52"
video_args = (
["-vf", f"subtitles={srt_path.as_posix()}:force_style='{sub_style}'", "-c:v", "libx264", "-pix_fmt", "yuv420p"]
if burn_sub
else ["-c:v", "copy"]
)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "video.mp4"), "-i", str(base / "voice.wav"),
"-af", f"afade=t=out:st={fade_start:.2f}:d=0.5",
"-map", "0:v", "-map", "1:a", *video_args, "-c:a", "aac", "-b:a", "128k",
"-shortest", "-movflags", "+faststart", str(base / "final.mp4"),
], check=True)
subprocess.run([
"ffmpeg", "-y", "-v", "error", "-i", str(base / "final.mp4"),
"-vf", f"fps={len(scenes)}/{total_dur:.3f},scale=320:-1,tile={len(scenes)}x1",
"-frames:v", "1", str(base / "contact-sheet.jpg"),
], check=True)
probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(base / "final.mp4")], text=True))
v_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), None)
a_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), None)
failures = [m for ok, m in [(bool(v_stream), "video stream hilang"), (bool(a_stream), "audio stream hilang")] if not ok]
qc = {
"video_file": "final.mp4",
"recipe": {"preset": preset_key, "visual_style": style_key, "character": char_key, "motion": motion_key, "voice": voice_key},
"resolution": f"{v_stream['width']}x{v_stream['height']}" if v_stream else None,
"frame_rate": v_stream.get("avg_frame_rate") if v_stream else None,
"duration_seconds": probe.get("format", {}).get("duration"),
"scene_count": len(scenes),
"subtitle_burned": burn_sub,
"contact_sheet_status": "PASS" if (base / "contact-sheet.jpg").exists() else "FAIL",
"audio_status": "PASS" if a_stream else "NO_AUDIO_TRACK",
"gemini_key_present": bool(api_key),
"use_ai_images_requested": use_ai_images,
"script_source": script_source,
"image_sources": image_sources,
"tts_engines": sorted(tts_engines),
"last_text_error": last_text_err,
"last_image_error": last_image_err,
"failures": failures,
"conclusion": "FAIL" if failures else "PASS",
}
(base / "storyboard.json").write_text(json.dumps({"recipe": qc["recipe"], "topic": topic, "scenes": scenes}, indent=2, ensure_ascii=False), encoding="utf-8")
(base / "visual-qc-report.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
if failures:
raise SystemExit("; ".join(failures))
