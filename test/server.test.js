const test = require("node:test");
const assert = require("node:assert/strict");
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { once } = require("node:events");
const zlib = require("node:zlib");

const ffmpegPath = process.env.FFMPEG_PATH || "ffmpeg";
const ffprobePath = ffmpegPath === "ffmpeg" ? "ffprobe" : ffmpegPath.replace(/ffmpeg$/, "ffprobe");
const mediaToolsAvailable = [ffmpegPath, ffprobePath].every((binary) =>
  spawnSync(binary, ["-version"], { stdio: "ignore" }).status === 0
);

function zipEntry(archive, requestedName) {
  const endOffset = archive.length - 22;
  let cursor = archive.readUInt32LE(endOffset + 16);
  const entryCount = archive.readUInt16LE(endOffset + 10);
  for (let index = 0; index < entryCount; index++) {
    const nameLength = archive.readUInt16LE(cursor + 28);
    const extraLength = archive.readUInt16LE(cursor + 30);
    const commentLength = archive.readUInt16LE(cursor + 32);
    const name = archive.subarray(cursor + 46, cursor + 46 + nameLength).toString();
    const localOffset = archive.readUInt32LE(cursor + 42);
    if (name === requestedName) {
      const localNameLength = archive.readUInt16LE(localOffset + 26);
      const localExtraLength = archive.readUInt16LE(localOffset + 28);
      const compressedLength = archive.readUInt32LE(localOffset + 18);
      const dataStart = localOffset + 30 + localNameLength + localExtraLength;
      return zlib.inflateRawSync(archive.subarray(dataStart, dataStart + compressedLength));
    }
    cursor += 46 + nameLength + extraLength + commentLength;
  }
  return null;
}

test("API is available and refuses invalid or undersized production ideas", {
  skip: mediaToolsAvailable ? false : "requires FFmpeg and ffprobe for real MP4 production"
}, async () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-test-"));
  const port = 19000 + Math.floor(Math.random() * 1000);
  const server = spawn(process.execPath, ["server.js"], { cwd: path.join(__dirname, ".."), env: {
    ...process.env, PORT: String(port), DATA_DIR: path.join(temp, "data"), OUTPUT_DIR: path.join(temp, "out"),
    MAX_PROJECT_SPEND_USD: "100", MAX_MONTHLY_SPEND_USD: "100",
    OPENAI_API_KEY: "test-placeholder-not-a-real-key", GEMINI_API_KEY: "test-placeholder-not-a-real-key"
  }, stdio: "ignore" });
  try {
    await new Promise((resolve, reject) => {
      const deadline = setTimeout(() => reject(new Error("server start timeout")), 8000);
      const probe = async () => {
        try {
          const response = await fetch(`http://127.0.0.1:${port}/api/status`);
          if (response.ok) { clearTimeout(deadline); resolve(); }
          else setTimeout(probe, 100);
        } catch { setTimeout(probe, 100); }
      };
      probe();
      server.once("error", reject);
    });
    const status = await fetch(`http://127.0.0.1:${port}/api/status`).then((response) => response.json());
    assert.equal(status.costGuard.defaultMaxUsd, 0);
    assert.equal(status.remoteProviderCallsEnabled, false);
    const invalid = await fetch(`http://127.0.0.1:${port}/api/jobs`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ idea: "hi" }) });
    assert.equal(invalid.status, 400);
    const catalog = await fetch(`http://127.0.0.1:${port}/api/catalog`).then((response) => response.json());
    assert.equal(catalog.engines.length, 12);
    assert.equal(catalog.agents.length, 13);
    const estimate = await fetch(`http://127.0.0.1:${port}/api/cost-estimate`, { method: "POST",
      headers: { "content-type": "application/json" }, body: JSON.stringify({ durationSeconds: 6 }) }).then((response) => response.json());
    assert.equal(estimate.providerEstimatedUsd, 0);
    assert.equal(estimate.paidProviderConsent, false);
    const registry = await fetch(`http://127.0.0.1:${port}/api/provider-registry`).then((response) => response.json());
    assert.equal(registry.paidGenerationEnabled, false);
    assert.equal(registry.remoteProviderCallsEnabled, false);
    assert.equal(registry.providers.length, 2);
    const providers = await fetch(`http://127.0.0.1:${port}/api/providers`).then((response) => response.json());
    assert.equal(providers.openai.configured, true);
    assert.equal(providers.openai.enabled, false);
    assert.equal(providers.openai.reachable, false);
    assert.equal(providers.gemini.enabled, false);
    const localPlan = await fetch(`http://127.0.0.1:${port}/api/ai/plan`, { method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ provider: "openai", idea: "Test plan", approved: true, projectLimitUsd: 100 }) });
    assert.equal(localPlan.status, 200);
    const plan = await localPlan.json();
    assert.equal(plan.provider, "local-procedural");
    assert.equal(plan.remoteProviderRequested, true);
    assert.equal(plan.estimatedUsd, 0);
    assert.equal(plan.actualUsd, 0);
    assert.equal(plan.plan.scenes.length, 3);
    const assetResponse = await fetch(`http://127.0.0.1:${port}/api/assets`, { method: "POST",
      headers: { "content-type": "application/pdf", "x-filename": "license.pdf",
        "x-license": "Creative Commons test", "x-commercial": "true", "x-attribution": "Test owner" },
      body: Buffer.from("%PDF-1.4 test rights ledger") });
    assert.equal(assetResponse.status, 201);
    const asset = await assetResponse.json();
    assert.equal(asset.sha256.length, 64);
    assert.equal(asset.blocked, false);
    const accepted = await fetch(`http://127.0.0.1:${port}/api/jobs`, { method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ idea: "Malam di kota neon", engine: "Cinematic", aspectRatio: "16:9", resolution: "1080p", durationSeconds: 6 }) });
    assert.equal(accepted.status, 202);
    let job = await accepted.json();
    for (let attempt = 0; attempt < 60 && !["completed", "failed"].includes(job.status); attempt++) {
      await new Promise((resolve) => setTimeout(resolve, 250));
      job = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}`).then((response) => response.json());
    }
    assert.equal(job.status, "completed", job.error);
    assert.equal(job.estimatedCostUsd, 0);
    assert.equal(job.paidProviderConsent, false);
    assert.equal(job.qc.status, "WARNING");
    assert.equal(job.qc.visualReport.status, "WARNING");
    assert.equal(job.qc.visualReport.sampleFrameCount, 3);
    assert.equal(job.qc.visualReport.contactSheet.status, "PASS");
    assert.equal(job.qc.audioReport.status, "WARNING");
    assert.equal(job.qc.audioReport.note, "A technical audio stream exists, but it is silent or near-silent.");
    const videoResponse = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}/video`);
    assert.equal(videoResponse.status, 200);
    assert.equal(videoResponse.headers.get("content-type"), "video/mp4");
    const contactSheetResponse = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}/contact-sheet`);
    assert.equal(contactSheetResponse.status, 200);
    assert.equal(contactSheetResponse.headers.get("content-type"), "image/jpeg");
    assert.match(contactSheetResponse.headers.get("content-disposition"), /^inline;/);
    assert.ok((await contactSheetResponse.arrayBuffer()).byteLength > 0);
    for (const [kind, expectedStatus] of [["visual-report", "WARNING"], ["audio-report", "WARNING"]]) {
      const reportResponse = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}/${kind}`);
      assert.equal(reportResponse.status, 200);
      assert.match(reportResponse.headers.get("content-type"), /^application\/json/);
      assert.match(reportResponse.headers.get("content-disposition"), /^attachment;/);
      assert.equal(JSON.parse(await reportResponse.text()).status, expectedStatus);
    }
    const missingEvidence = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}/unknown-report`);
    assert.equal(missingEvidence.status, 404);
    const packageResponse = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}/package`);
    assert.equal(packageResponse.status, 200);
    const archive = Buffer.from(await packageResponse.arrayBuffer());
    assert.equal(archive.readUInt32LE(0), 0x04034b50);
    assert.equal(archive.readUInt32LE(archive.length - 22), 0x06054b50);
    const visualReport = JSON.parse(zipEntry(archive, "visual-qc-report.json").toString());
    const audioReport = JSON.parse(zipEntry(archive, "audio-report.json").toString());
    assert.equal(visualReport.contactSheet.status, "PASS");
    assert.equal(visualReport.audio.status, "WARNING");
    assert.equal(audioReport.status, "WARNING");
    assert.ok(zipEntry(archive, "video.mp4").length > 0);
    assert.ok(zipEntry(archive, "contact-sheet.jpg").length > 0);
    assert.ok(zipEntry(archive, "storyboard.json").length > 0);
    assert.ok(zipEntry(archive, "subtitles.vtt").toString().startsWith("WEBVTT"));
    fs.unlinkSync(path.join(temp, "out", job.contactSheet));
    const missingContactSheet = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}/contact-sheet`);
    assert.equal(missingContactSheet.status, 404);
    assert.equal((await missingContactSheet.json()).error, "Bukti QC belum tersedia.");
  } finally {
    server.kill("SIGTERM");
    await once(server, "exit");
    fs.rmSync(temp, { recursive: true, force: true });
  }
});
