const test = require("node:test");
const assert = require("node:assert/strict");
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { once } = require("node:events");

const ffmpegPath = process.env.FFMPEG_PATH || "ffmpeg";
const ffprobePath = ffmpegPath === "ffmpeg" ? "ffprobe" : ffmpegPath.replace(/ffmpeg$/, "ffprobe");
const mediaToolsAvailable = [ffmpegPath, ffprobePath].every((binary) =>
  spawnSync(binary, ["-version"], { stdio: "ignore" }).status === 0
);

test("server restart requeues and completes jobs interrupted during rendering", {
  skip: mediaToolsAvailable ? false : "requires FFmpeg and ffprobe for real MP4 production"
}, async () => {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-recovery-test-"));
  const dataDirectory = path.join(temp, "data");
  const outputDirectory = path.join(temp, "output");
  const port = 20000 + Math.floor(Math.random() * 1000);
  const job = {
    id: "123e4567-e89b-12d3-a456-426614174000",
    idea: "Recover interrupted local render",
    engine: "Cinematic",
    aspectRatio: "16:9",
    durationSeconds: 6,
    resolution: "720p",
    status: "rendering",
    progress: 48,
    currentStep: "Merender adegan 2 dari 3",
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    checkpoint: { stage: "render", sceneIndex: 2 },
    scenes: [
      { title: "THE IDEA", subtitle: "A NIGHT DART 21 MOTION STORY", duration: 2 },
      { title: "A NEW DIRECTION", subtitle: "A locally rendered motion-card sequence", duration: 2 },
      { title: "MAKE IT REAL", subtitle: "Produced with a transparent $0 provider budget", duration: 2 }
    ]
  };
  fs.mkdirSync(dataDirectory, { recursive: true });
  fs.writeFileSync(path.join(dataDirectory, "jobs.json"), JSON.stringify([job]));
  const server = spawn(process.execPath, ["server.js"], { cwd: path.join(__dirname, ".."), env: {
    ...process.env,
    PORT: String(port),
    DATA_DIR: dataDirectory,
    OUTPUT_DIR: outputDirectory
  }, stdio: "ignore" });

  try {
    await new Promise((resolve, reject) => {
      const deadline = setTimeout(() => reject(new Error("server start timeout")), 8000);
      const probe = async () => {
        try {
          const response = await fetch(`http://127.0.0.1:${port}/api/status`);
          if (response.ok) {
            clearTimeout(deadline);
            resolve();
          } else setTimeout(probe, 100);
        } catch { setTimeout(probe, 100); }
      };
      probe();
      server.once("error", reject);
    });

    let recovered;
    for (let attempt = 0; attempt < 120; attempt++) {
      recovered = await fetch(`http://127.0.0.1:${port}/api/jobs/${job.id}`).then((response) => response.json());
      if (["completed", "failed"].includes(recovered.status)) break;
      await new Promise((resolve) => setTimeout(resolve, 250));
    }

    assert.equal(recovered.status, "completed", recovered.error);
    assert.equal(recovered.progress, 100);
    assert.equal(recovered.currentStep, "Selesai");
  } finally {
    server.kill("SIGTERM");
    await once(server, "exit");
    fs.rmSync(temp, { recursive: true, force: true });
  }
});
