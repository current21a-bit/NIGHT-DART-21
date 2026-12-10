const test = require("node:test");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { once } = require("node:events");

test("API is available and refuses invalid or undersized production ideas", async () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-test-"));
  const port = 19000 + Math.floor(Math.random() * 1000);
  const server = spawn(process.execPath, ["server.js"], { cwd: path.join(__dirname, ".."), env: {
    ...process.env, PORT: String(port), DATA_DIR: path.join(temp, "data"), OUTPUT_DIR: path.join(temp, "out"),
    MAX_PROJECT_SPEND_USD: "0"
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
    assert.equal(registry.providers.length, 2);
    const paidWithoutApproval = await fetch(`http://127.0.0.1:${port}/api/ai/plan`, { method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ provider: "openai", idea: "Test plan", approved: false, projectLimitUsd: 1 }) });
    assert.equal(paidWithoutApproval.status, 402);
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
    assert.equal(job.qc.status, "PASS");
    const videoResponse = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}/video`);
    assert.equal(videoResponse.status, 200);
    assert.equal(videoResponse.headers.get("content-type"), "video/mp4");
    const packageResponse = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}/package`);
    assert.equal(packageResponse.status, 200);
    const archive = Buffer.from(await packageResponse.arrayBuffer());
    assert.equal(archive.readUInt32LE(0), 0x04034b50);
    assert.equal(archive.readUInt32LE(archive.length - 22), 0x06054b50);
  } finally {
    server.kill("SIGTERM");
    await once(server, "exit");
    fs.rmSync(temp, { recursive: true, force: true });
  }
});
