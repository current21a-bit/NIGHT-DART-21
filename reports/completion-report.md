# NIGHT DART 21 — Completion report

## Implemented and tested

- Android-first responsive web UI and PWA shell.
- Node.js HTTP backend with persistent JSON project state and persistent usage state.
- 12 engine labels, 13 rule-based role records, catalog and status APIs.
- Local FFmpeg rendering for 720p and 1080p.
- Ratios 16:9, 9:16, and 1:1.
- H.264/AAC MP4 output, 24 fps, durations 6–30 seconds.
- ffprobe-based PASS/FAILED QC.
- Preview and MP4/ZIP downloads.
- Pause, resume, retry and checkpoint fields.
- Cost estimate, project and monthly limits, usage log, and paid-provider approval gate.
- OpenAI and Gemini text-plan adapters behind explicit approval and hard spend ceilings.
- Character ledger, commercial rights ledger, subtitle VTT and platform metadata exports.
- Docker image and Compose configuration with persistent `/data` and `/output`.
- Asset upload library with SHA-256 hashes and commercial-license blocking.
- Automatic thumbnail extraction and thumbnail download.
- Optional ADMIN_TOKEN bearer protection for API write operations.
- Asset upload and rights ledger; commercial assets are blocked unless commercial use is confirmed.
- Automatic thumbnail extraction and thumbnail download.
- Restart recovery for queued/running job state.
- Automated smoke tests and browser UI smoke testing.

## Not available without external credentials/accounts/contracts

- Real text generation is only available to deployments with valid API secrets and positive approval budgets.
- No provider credentials were supplied in this build environment.
- Image, video and voice models require verified live endpoints and media adapter licensing; none are assumed available.
- Official YouTube, TikTok, Instagram, Facebook, X, Pinterest and LinkedIn publishing requires OAuth/API setup for the user's accounts.
- Monetization approval, copyright clearance and commercial rights remain the platform/user's responsibility.
- Public DNS/TLS/domain deployment and external object storage were not provisioned.
- Authentication is not enabled in the default local configuration. Production deployment requires it.

## Operational run

```sh
cd /root/night-dart-21
./start.sh
```

Open `http://localhost:3000`. Docker:

```sh
docker compose up -d --build
```
