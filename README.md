# NIGHT DART 21 — Command Center & Autopilot Studio

Repository ini berisi dua jalur produksi yang berbeda dan tidak boleh disamakan:

1. **Command Center (Node.js):** dashboard dan API produksi MP4 lokal dengan FFmpeg, pemeriksaan teknis, serta paket ZIP. API dashboard tidak memanggil Gemini atau OpenAI.
2. **Autopilot Studio (GitHub Actions/Python):** workflow terpisah yang menggunakan **Gemini API Key** untuk membuat storyboard/naskah. Rendering video dilakukan lokal dengan FFmpeg; saat layanan gambar Gemini tidak diizinkan atau gagal, workflow memakai renderer prosedural lokal dan melaporkannya sebagai fallback.

**Batas penting biaya:** Gemini 3.5 Flash-Lite dan Gemini 3.8 Flash menyediakan jalur teks Free Tier menurut dokumentasi harga saat ini. Model gambar Gemini yang didokumentasikan (termasuk Gemini 2.5 Flash Image dan Gemini 3.1 Flash-Lite Image) mencantumkan Free Tier sebagai tidak tersedia. Karena itu, pemanggilan Gemini Image API sengaja **dinonaktifkan secara default** agar API key tidak menimbulkan biaya gambar tanpa persetujuan. Gambar AI dari Gemini tidak akan diklaim berhasil bila fitur tersebut tidak dijalankan.

**Status:** fondasi produksi video dan test suite sudah tersedia. Lulus tes teknis tidak otomatis berarti video sudah memenuhi kualitas kreatif, lisensi, kebijakan platform, atau kelayakan monetisasi.

## Jalankan

Persyaratan: Node.js 20+, FFmpeg build dengan `libx264`, AAC, serta `ffprobe`; font FreeSans opsional. Pada Debian/Ubuntu:

```sh
sudo apt-get update && sudo apt-get install -y ffmpeg fonts-freefont-ttf
cp .env.example .env
npm start
```

Buka `http://localhost:3000`. Untuk Android, host aplikasi di server yang dapat dijangkau ponsel dan gunakan HTTPS. Tidak ada proses render yang berjalan di browser/ponsel. Backend dan file hasil perlu persistent disk; `data/` menyimpan job, `output/` menyimpan MP4. Jangan menaruh direktori ini di filesystem ephemeral jika perlu kelanjutan setelah deploy.

## Konfigurasi dan secrets

| Variable | Kegunaan |
|---|---|
| `PORT` | Port HTTP, default `3000` |
| `DATA_DIR` | Job database JSON lokal |
| `OUTPUT_DIR` | File MP4 |
| `FFMPEG_PATH` | Path executable FFmpeg |
| `MAX_PROJECT_SPEND_USD` | Batas satu job, default `0` |
| `MAX_MONTHLY_SPEND_USD` | Batas tampilan ledger penggunaan bulanan; tidak mengaktifkan provider |
| `GEMINI_API_KEY` | Secret utama untuk Gemini Text di Autopilot Studio; jangan commit ke repository |
| `GEMINI_API_KEYS` | Opsional, daftar key Gemini tambahan dipisah koma; gunakan hanya bila memang diperlukan |
| `GEMINI_IMAGE_API_ENABLED` | Default `false`; jangan aktifkan bila tidak menyetujui potensi biaya gambar |
| `GEMINI_IMAGE_ALLOW_EXTERNAL_FALLBACK` | Default `false`; mencegah perpindahan diam-diam ke layanan gambar pihak ketiga |
| `ADMIN_TOKEN` | Token bearer opsional untuk membatasi API tulis |

Command Center tidak memakai provider AI. Autopilot Studio membaca Gemini API Key dari GitHub Actions Secrets dan memanggil Gemini untuk naskah. Model teks dibatasi dengan allowlist Free Tier `gemini-3.5-flash-lite` dan `gemini-3.8-flash`; model berbayar yang dimasukkan melalui input workflow ditolak dan diganti ke model default. Simpan key di **Settings → Secrets and variables → Actions**, bukan di file, kode, log, atau input workflow. API key sendiri bukan jaminan gratis: biaya dan kelayakan Free Tier mengikuti project/model Gemini yang dipakai.

## Fitur aktif dan batas

- Ide → job persisten sederhana → render MP4 H.264/AAC dengan FFmpeg → ffprobe QC → preview/download.
- Rasio 16:9, 9:16, 1:1; durasi 6–30 detik; tiga adegan; progress status dan kegagalan terlihat.
- Download ZIP berisi MP4 dan laporan produksi; metadata publishing dasar dan rights ledger.
- Cost guard: provider spend selalu $0; tidak ada koneksi provider keluar.
- `POST /api/ai/plan` menghasilkan rencana adegan deterministik secara lokal, bukan generative AI, tanpa API key dan biaya provider.
- Autopilot Studio memakai Gemini API untuk storyboard teks. Panggilan Gemini Image API dan fallback gambar pihak ketiga dinonaktifkan default; visual fallback berasal dari renderer lokal dan diberi label di `visual-qc-report.json`.
- QC Autopilot memisahkan `technical_status` dari `production_readiness`; video yang berhasil dirender dengan visual fallback tidak diberi label lengkap AI atau siap upload.
- QC otomatis memeriksa keberadaan dan decode MP4, container, resolusi, frame rate, durasi (toleransi minimal 0,5 detik atau 5%), subtitle jika diwajibkan, serta membuat contact sheet dari frame tengah setiap adegan.
- Audio QC melaporkan codec, durasi, format, kanal, dan tingkat volume; trek yang tidak ada ditandai `NO_AUDIO_TRACK`, sedangkan trek hening/nyaris hening menjadi `WARNING`.
- Paket produksi berisi `contact-sheet.jpg`, `audio-report.json`, `visual-qc-report.json`, storyboard, subtitle, MP4, thumbnail jika berhasil dibuat, dan metadata produksi. Status QC `WARNING` tetap membolehkan hasil teknis dipakai, tetapi mengungkapkan batasannya; kegagalan wajib membuat job gagal.
- Character QC membandingkan palet dan proporsi yang dideklarasikan per adegan serta menyertakan sampel frame. Ini bukan pengenalan identitas visual semantik; laporan selalu menyatakan batasan tersebut.
- Workflow character animation memakai crossfade 0,5 detik, pan/zoom ringan, pose dan ekspresi per adegan, serta cue subtitle yang mengikuti titik tengah transisi. Render ini tetap prosedural dan tanpa audio; sinkronisasi ke voice/music belum tersedia.
- 12 pilihan engine adalah label template, bukan 12 generator terpisah. 13 nama peran agent adalah checklist rule-based, bukan agent otonom.
- Belum tersedia: generasi gambar/video/audio/voice, lip sync, karakter konsisten, 3D, render adaptif berbasis model, queue terdistribusi/pause-resume, multi-resolution 1080p, upload otomatis platform, analisis kebijakan live, atau jaminan hak/monetisasi.
- Job tersimpan pada disk. Saat server restart, job berstatus `queued`, `rendering`, atau `quality_check` otomatis masuk antrean ulang dari awal; progress/checkpoint render sebelumnya di-reset. Job yang sudah `completed` atau `failed` tetap tersimpan.
- Rendition mendukung 720p dan 1080p untuk tiga rasio.
- File produksi ZIP berisi MP4, subtitle VTT, laporan JSON, metadata umum, dan metadata upload manual untuk 8 platform.
- OpenAI tidak diintegrasikan. Gemini hanya terintegrasi pada Autopilot Studio untuk pembuatan naskah; Command Center tetap lokal. Gemini Image API sengaja dikunci OFF untuk menghindari biaya karena Free Tier model gambar tidak tersedia pada dokumentasi harga saat ini.
- Satu server lokal tidak memiliki autentikasi pengguna. Tambahkan autentikasi, HTTPS, storage privat, dan pembatasan akses sebelum membuka ke publik.

## API ringkas

- `GET /api/status`, `/api/catalog`, `/api/providers`, `/api/jobs`
- `POST /api/jobs` JSON: `{ "idea": "...", "engine": "Cinematic", "aspectRatio": "16:9", "durationSeconds": 12 }`
- `GET /api/jobs/:id`; file `GET /api/jobs/:id/video`, `/thumbnail`, `/package`, `/contact-sheet`, `/visual-report`, atau `/audio-report`

Jalankan `npm test` untuk tes ZIP, QC, dan smoke test API. Jalankan `python3 -m unittest discover -s test -p 'test_*.py' -v` untuk tes endpoint Gemini dan pengaman agar model gambar tidak dipanggil tanpa izin. Tes API yang merender video otomatis dilewati bila FFmpeg atau ffprobe tidak tersedia; Workflow GitHub Actions memasang alat tersebut agar regression render tetap dijalankan. Provider test tidak mengirim API key ke browser; jika key dikonfigurasi, health endpoint menghubungi endpoint daftar model tanpa menjalankan generasi.

## Deployment

Deploy pada VM/container/server Node.js persisten dengan FFmpeg/ffprobe. Set secret dan volume persistent pada platform hosting. Cloudflare Pages/Workers saja tidak menjalankan renderer FFmpeg native ini; gunakan service backend/container terpisah. Pastikan TLS/HTTPS, autentikasi, backup disk, batas ukuran/durasi, dan monitoring sebelum produksi. Tidak ada deployment cloud otomatis atau URL live dari lingkungan build ini.

## Deploy dengan Docker

```sh
docker build -t night-dart-21 .
docker run --rm -p 3000:3000 \
  -e MAX_PROJECT_SPEND_USD=0 \
  -v night-dart-data:/data \
  -v night-dart-output:/output \
  night-dart-21
```

Untuk Compose:

```sh
cp .env.example .env
docker compose up -d --build
```

Sebelum penggunaan publik, tambahkan reverse proxy TLS dan autentikasi. `data/` dan `output/` harus berada pada volume persisten. PWA hanya menyimpan shell aplikasi secara offline; rendering tetap membutuhkan server dan FFmpeg.
