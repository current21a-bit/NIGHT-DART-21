# Docker deployment report

**Status: PASS for image build and container smoke test.**

- Docker image: `night-dart-21:test`
- Container ports: host `31923` → container `3000`
- Container smoke test: `/api/status` returned `ready: true`
- Container capabilities: FFmpeg available, ffprobe available
- Container render: a 6-second 1:1 job rendered H.264/AAC and reached QC PASS
- Sample: `samples/docker-container-sample.mp4`
- 1080p sample: `samples/final-1080p-sample.mp4`
- Persistence: `/data` and `/output` are owned by the `node` runtime user and remain mount points for Docker volumes

No public cloud deployment, DNS record, TLS certificate, or public URL was created. The local Docker port is not Internet-published.
