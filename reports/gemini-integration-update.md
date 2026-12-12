# NIGHT DART 21 — Gemini Integration Update

Date: 2026-12-12

## Scope

This update preserves the existing Node.js Command Center, the five existing GitHub Actions workflows, and the existing local rendering engines. It modifies only the Autopilot Studio Gemini path, its safety defaults, tests, and documentation.

## Changes

- Corrected the Gemini Image REST endpoint construction in `scripts/autopilot.py`.
- Restricted Gemini text model selection to the documented Free Tier models `gemini-3.5-flash-lite` and `gemini-3.8-flash`.
- Kept Gemini API Key usage in GitHub Actions Secrets; no key is written into source files or artifacts.
- Disabled Gemini Image API calls by default (`GEMINI_IMAGE_API_ENABLED=false`). The reviewed Google model pricing pages list Free Tier as unavailable for the image models reviewed.
- Disabled external image-provider fallback by default (`GEMINI_IMAGE_ALLOW_EXTERNAL_FALLBACK=false`). If image generation is unavailable, the local procedural visual renderer is used and recorded.
- Hardened workflow input handling by passing inputs through environment variables rather than interpolating user text into shell commands.
- Added per-shot image source reporting and separated technical QC from AI completeness/readiness.
- Added Python unit tests for endpoint construction, model allowlisting, and no-provider-call defaults.

## Validation performed

- Node.js test suite: 18/18 passed.
- Python Gemini integration tests: 5/5 passed.
- Python syntax compilation: passed.
- GitHub Actions YAML parsing: all five workflow files parsed successfully.

## Not yet verified

- No live Gemini request was made because no API key was supplied to this local audit environment.
- No end-to-end Autopilot MP4 render was run in this audit environment because `edge-tts` and `espeak-ng` are not installed here. The GitHub Actions workflow installs `edge-tts` and `playwright` before production.
- A passing technical QC report is not a guarantee of creative quality, copyright clearance, platform policy compliance, or monetization approval.

## Cost note

Gemini Free Tier availability is model- and project-dependent. A Gemini API key does not itself guarantee zero billing; the Google AI Studio project must remain on an eligible Free Tier. Gemini image generation remains disabled in this configuration to avoid an unapproved paid request.
