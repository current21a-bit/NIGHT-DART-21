# NIGHT DART 21 — Command Center

Prototipe web responsif yang dapat dijalankan sendiri. Backend Node.js tanpa dependensi npm; UI bekerja di Chrome mobile maupun desktop. **Status yang jujur:** ini bukan platform AI video generatif penuh. Implementasi aktif membuat motion-card MP4 lokal sederhana (teks, bidang warna, garis bergerak, audio AAC hening), bukan footage AI atau animasi karakter. Status QC PASS hanya diberikan setelah `ffprobe` memverifikasi file, codec, ukuran, dan durasi.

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
| `MAX_MONTHLY_SPEND_USD` | Batas penggunaan berbayar bulanan, default `0` |
| `ADMIN_TOKEN` | Token bearer opsional untuk membatasi API tulis |
| `OPENAI_API_KEY` | Secret server; hanya dipakai untuk GET model-list health check |
| `GEMINI_API_KEY` | Secret server; hanya dipakai untuk GET model-list health check |

Set key pada secret manager hosting, jangan masukkan ke frontend, `.env` yang dicommit, URL, atau log. Health check bukan uji generasi, bukan verifikasi kredit, dan tidak menjamin kuota. Saat ini generasi model dinonaktifkan; tidak ada fitur AI berbayar yang bisa diaktifkan dari UI. Karena harga/kuota/kapabilitas berubah, aplikasi tidak mengunci asumsi harga model.

## Fitur aktif dan batas

- Ide → job persisten sederhana → render MP4 H.264/AAC dengan FFmpeg → ffprobe QC → preview/download.
- Rasio 16:9, 9:16, 1:1; durasi 6–30 detik; tiga adegan; progress status dan kegagalan terlihat.
- Download ZIP berisi MP4 dan laporan produksi; metadata publishing dasar dan rights ledger.
- Cost guard: provider spend selalu $0 dan provider generation tidak dipanggil.
- 12 pilihan engine adalah label template, bukan 12 generator terpisah. 13 nama peran agent adalah checklist rule-based, bukan agent otonom.
- Belum tersedia: generasi gambar/video/audio/voice, lip sync, karakter konsisten, 3D, render adaptif berbasis model, queue terdistribusi/pause-resume, multi-resolution 1080p, upload otomatis platform, analisis kebijakan live, atau jaminan hak/monetisasi.
- Job tersimpan pada disk dan kegagalan tersimpan setelah restart; job yang sedang berjalan tidak otomatis dilanjutkan setelah restart.
- Rendition mendukung 720p dan 1080p untuk tiga rasio.
- File produksi ZIP berisi MP4, subtitle VTT, laporan JSON, metadata umum, dan metadata upload manual untuk 8 platform.
- OpenAI/Gemini memiliki adapter teks berbayar yang hanya berjalan ketika `approved=true`, batas proyek dan bulanan positif, dan batas server terset.
- Satu server lokal tidak memiliki autentikasi pengguna. Tambahkan autentikasi, HTTPS, storage privat, dan pembatasan akses sebelum membuka ke publik.

## API ringkas

- `GET /api/status`, `/api/catalog`, `/api/providers`, `/api/jobs`
- `POST /api/jobs` JSON: `{ "idea": "...", "engine": "Cinematic", "aspectRatio": "16:9", "durationSeconds": 12 }`
- `GET /api/jobs/:id`; file `GET /api/jobs/:id/video` atau `/package`

Jalankan `npm test` untuk tes ZIP dan smoke test API. Provider test tidak mengirim API key ke browser; jika key dikonfigurasi, health endpoint menghubungi endpoint daftar model tanpa menjalankan generasi.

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
