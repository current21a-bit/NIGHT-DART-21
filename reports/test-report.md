# Automated test report

Status at build: **PASS (2 test cases)**.

- ZIP encoder: verifies the local file header, entry name, decompression result, and archive terminator.
- API/integration smoke test: server starts on an isolated temp directory; verifies zero-cost setting, rejects short ideas, exposes twelve engine labels and thirteen agent roles, renders a real six-second MP4, verifies H.264/AAC and aspect ratio through ffprobe, returns downloadable MP4 and ZIP, and asserts QC PASS.
- Syntax checks: `node --check server.js` and `node --check public/app.js`.
- Browser smoke test: mobile viewport 390×844; created a project through the UI, reached QC PASS, opened the publishing/rights report dialog, and observed no current console errors.
- Docker smoke test: image built successfully after permission fix; container returned API status, FFmpeg and ffprobe capabilities, and rendered a real H.264/AAC MP4 that reached QC PASS inside `/output`.
- Final 1080p test: Docker output verified 1920×1080, H.264 video, AAC audio, 24 fps, 6.000 seconds.
- Sample: `samples/motion-card-sample.mp4`; H.264, AAC, 720×1280, 6 seconds.

Run `npm test` from this project directory. FFmpeg and ffprobe are required for the end-to-end rendering test.
