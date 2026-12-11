const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { spawn, execFile } = require("node:child_process");
const { promisify } = require("node:util");
const { URL } = require("node:url");
const { makeZip } = require("./src/zip");
const { runVisualQc } = require("./src/visual-qc");

const execFileAsync = promisify(execFile);
const ROOT = __dirname;
const DATA_DIR = path.resolve(process.env.DATA_DIR || path.join(ROOT, "data"));
const OUTPUT_DIR = path.resolve(process.env.OUTPUT_DIR || path.join(ROOT, "output"));
const JOBS_FILE = path.join(DATA_DIR, "jobs.json");
const PORT = Number(process.env.PORT || 3000);
const FFMPEG = process.env.FFMPEG_PATH || "ffmpeg";
const MAX_PROJECT_SPEND_USD = Number(process.env.MAX_PROJECT_SPEND_USD || 0);
const MAX_BODY_BYTES = 16_384;
const MAX_DURATION_SECONDS = 30;
const FONT = "/usr/share/fonts/truetype/freefont/FreeSans.ttf";
const USAGE_FILE = path.join(DATA_DIR, "usage.json");
const ASSETS_DIR = path.join(DATA_DIR, "assets");
const ASSETS_FILE = path.join(DATA_DIR, "assets.json");
const ADMIN_TOKEN = process.env.ADMIN_TOKEN || "";
const engines = [
  "3D Animation", "Cinematic", "Advertising", "Talking Object", "Education",
  "Social Media", "Anime", "Realistic", "Music Video", "Documentary",
  "Story", "Video Editing"
];
const agents = [
  ["AI Executive Director", "Validate brief, output, budget and route."],
  ["AI Creative Director", "Set visual direction and pacing."],
  ["AI Scriptwriter", "Write a concise scene sequence."],
  ["AI Storyboard Director", "Translate scenes into shot cards."],
  ["AI Character Designer", "Record recurring character attributes."],
  ["AI Art Director", "Choose a consistent palette and framing."],
  ["AI Motion Director", "Define motion used in rendered scenes."],
  ["AI Voice Director", "Check voice/audio plan; voice generation is unavailable."],
  ["AI Sound Designer", "Check sound plan; generated audio is unavailable."],
  ["AI Video Editor", "Assemble and encode the MP4."],
  ["AI Quality Inspector", "Inspect media metadata and playback."],
  ["AI Publishing Specialist", "Prepare platform metadata and exports."],
  ["AI Monetization Analyst", "Report rights and monetization caveats."]
];

function ensureStorage() {
  fs.mkdirSync(DATA_DIR, { recursive: true, mode: 0o700 });
  fs.mkdirSync(OUTPUT_DIR, { recursive: true, mode: 0o700 });
  fs.mkdirSync(ASSETS_DIR, { recursive: true, mode: 0o700 });
  if (!fs.existsSync(JOBS_FILE)) fs.writeFileSync(JOBS_FILE, "[]", { mode: 0o600 });
  if (!fs.existsSync(USAGE_FILE)) fs.writeFileSync(USAGE_FILE, "[]", { mode: 0o600 });
  if (!fs.existsSync(ASSETS_FILE)) fs.writeFileSync(ASSETS_FILE, "[]", { mode: 0o600 });
}

function loadJobs() {
  try {
    const jobs = JSON.parse(fs.readFileSync(JOBS_FILE, "utf8"));
    return Array.isArray(jobs) ? jobs : [];
  } catch {
    return [];
  }
}

let jobs = loadJobs();
function persistJobs() {
  const tmp = `${JOBS_FILE}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(jobs, null, 2), { mode: 0o600 });
  fs.renameSync(tmp, JOBS_FILE);
}
function updateJob(id, change) {
  const index = jobs.findIndex((job) => job.id === id);
  if (index < 0) return null;
  jobs[index] = { ...jobs[index], ...change, updatedAt: new Date().toISOString() };
  persistJobs();
  return jobs[index];
}
function safeText(value, maxLength = 500) {
  return String(value || "").replace(/[\u0000-\u001f\u007f]/g, " ").trim().slice(0, maxLength);
}
function json(res, status, value) {
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
    "x-content-type-options": "nosniff"
  });
  res.end(JSON.stringify(value));
}
function authorized(req) {
  if (!ADMIN_TOKEN) return true;
  const header = req.headers.authorization || "";
  if (header === `Bearer ${ADMIN_TOKEN}`) return true;
  return req.headers["x-admin-token"] === ADMIN_TOKEN;
}
function readBody(req) {
  return new Promise((resolve, reject) => {
    let body = "";
    req.on("data", (chunk) => {
      body += chunk;
      if (body.length > MAX_BODY_BYTES) {
        reject(Object.assign(new Error("Request body terlalu besar."), { status: 413 }));
        req.destroy();
      }
    });
    req.on("end", () => {
      try { resolve(JSON.parse(body || "{}")); }
      catch { reject(Object.assign(new Error("JSON request tidak valid."), { status: 400 })); }
    });
    req.on("error", reject);
  });
}
function readBinary(req, limitBytes = 20 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on("data", (chunk) => {
      size += chunk.length;
      if (size > limitBytes) {
        reject(Object.assign(new Error("Ukuran aset melebihi 20 MB."), { status: 413 }));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => resolve(Buffer.concat(chunks)));
    req.on("error", reject);
  });
}
function quoteDrawtext(text) {
  return text.replace(/\\/g, "\\\\\\\\").replace(/:/g, "\\:").replace(/'/g, "'\\\\''")
    .replace(/%/g, "\\%").replace(/\n/g, " ");
}
function colorFor(seed) {
  const colors = ["0x172554", "0x312e81", "0x164e63", "0x3f1d2b", "0x1e293b"];
  return colors[seed % colors.length];
}
function makeScenes(idea, duration) {
  const subject = safeText(idea, 80);
  const names = ["THE IDEA", "A NEW DIRECTION", "MAKE IT REAL"];
  return names.map((label, index) => ({
    title: index === 1 ? subject : label,
    subtitle: index === 0 ? "A NIGHT DART 21 MOTION STORY" :
      index === 1 ? "A locally rendered motion-card sequence" : "Produced with a transparent $0 provider budget",
    duration: duration / names.length
  }));
}

async function waitWhilePaused(jobId) {
  for (;;) {
    const latest = safeJob(jobId);
    if (!latest || latest.status !== "paused") return;
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
}

async function binaryAvailable(binary, args) {
  try {
    await execFileAsync(binary, args, { timeout: 5000 });
    return true;
  } catch (error) {
    return error.code === 1 && /ffmpeg version|ffprobe version/.test(error.stderr || "");
  }
}
async function mediaTools() {
  const ffmpeg = await binaryAvailable(FFMPEG, ["-version"]);
  const ffprobePath = FFMPEG === "ffmpeg" ? "ffprobe" : FFMPEG.replace(/ffmpeg$/, "ffprobe");
  return { ffmpeg, ffprobe: await binaryAvailable(ffprobePath, ["-version"]), ffprobePath };
}

async function renderVideo(job) {
  const tools = await mediaTools();
  if (!tools.ffmpeg || !tools.ffprobe) throw new Error("FFmpeg dan ffprobe wajib tersedia di server untuk membuat serta memeriksa MP4.");
  if (!job.checkpoint) job.checkpoint = { stage: "render", sceneIndex: 0 };
  updateJob(job.id, { checkpoint: job.checkpoint });
  updateJob(job.id, { status: "rendering", progress: 10, currentStep: "Menyusun adegan motion-card" });
  const is1080 = job.resolution === "1080p";
  const width = job.aspectRatio === "9:16" ? (is1080 ? 1080 : 720) : job.aspectRatio === "1:1" ? (is1080 ? 1080 : 720) : (is1080 ? 1920 : 1280);
  const height = job.aspectRatio === "9:16" ? (is1080 ? 1920 : 1280) : job.aspectRatio === "1:1" ? (is1080 ? 1080 : 720) : (is1080 ? 1080 : 720);
  const secondsPerScene = job.durationSeconds / job.scenes.length;
  const filters = [];
  const inputs = [];
  const fontfile = fs.existsSync(FONT) ? `fontfile='${FONT}':` : "";
  job.scenes.forEach((scene, index) => {
    inputs.push("-f", "lavfi", "-i", `color=c=${colorFor(index)}:s=${width}x${height}:r=24:d=${secondsPerScene}`);
      const x = `W*0.08+sin(t*0.8)*W*0.015`;
      filters.push(`[${index}:v]drawbox=x=iw*0.08:y=ih*0.76:w=iw*0.84:h=3:color=0x67e8f9@0.9:t=fill,drawtext=${fontfile}text='${quoteDrawtext(scene.title)}':fontcolor=white:fontsize=${Math.round(width * 0.045)}:x='${x}':y=H*0.38,drawtext=${fontfile}text='${quoteDrawtext(scene.subtitle)}':fontcolor=0xdbeafe:fontsize=${Math.round(width * 0.018)}:x=W*0.08:y=H*0.47,drawtext=${fontfile}text='SCENE ${index + 1} / ${job.scenes.length}':fontcolor=0x67e8f9:fontsize=${Math.round(width * 0.014)}:x=W*0.08:y=H*0.82,format=yuv420p[v${index}]`);
    job.checkpoint = { stage: "render", sceneIndex: index + 1 };
    updateJob(job.id, { progress: 15 + Math.round(index / job.scenes.length * 45), currentStep: `Merender adegan ${index + 1} dari ${job.scenes.length}`, checkpoint: job.checkpoint });
  });
  const concat = `${job.scenes.map((_, index) => `[v${index}]`).join("")}concat=n=${job.scenes.length}:v=1:a=0[vout]`;
  const filterComplex = `${filters.join(";")};${concat}`;
  await waitWhilePaused(job.id);
  const output = path.join(OUTPUT_DIR, `${job.id}.mp4`);
  const args = [...inputs, "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
    "-filter_complex", filterComplex, "-map", "[vout]", "-map", `${job.scenes.length}:a:0`,
    "-t", String(job.durationSeconds), "-r", "24", "-c:v", "libx264", "-preset", "ultrafast",
    "-crf", "25", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", "-y", output];
  await new Promise((resolve, reject) => {
    const child = spawn(FFMPEG, args, { stdio: ["ignore", "ignore", "pipe"] });
    let stderr = "";
    child.stderr.on("data", (chunk) => { stderr = (stderr + chunk.toString()).slice(-4000); });
    child.on("error", reject);
    child.on("close", (code) => code === 0 ? resolve() : reject(new Error(`FFmpeg gagal (${code}): ${stderr.slice(-900)}`)));
  });
  const thumbnail = path.join(OUTPUT_DIR, `${job.id}-thumbnail.jpg`);
  await execFileAsync(FFMPEG, ["-y", "-ss", "1", "-i", output, "-frames:v", "1", "-q:v", "2", thumbnail], { timeout: 15000 }).catch(() => {});
  updateJob(job.id, { status: "quality_check", progress: 78, currentStep: "Memeriksa file dan metadata video" });
  const qcDirectory = path.join(OUTPUT_DIR, "qc", job.id);
  fs.mkdirSync(qcDirectory, { recursive: true, mode: 0o700 });
  const subtitleFile = `qc/${job.id}/subtitles.vtt`;
  fs.writeFileSync(path.join(OUTPUT_DIR, subtitleFile), buildSubtitleVtt(job));
  const { visualReport, audioReport, metadata } = await runVisualQc({
    videoPath: output,
    outputDirectory: qcDirectory,
    ffmpegPath: FFMPEG,
    ffprobePath: tools.ffprobePath,
    videoFile: path.basename(output),
    sceneCount: job.scenes.length,
    sceneCountSource: "rendered job storyboard",
    expectedDurationSeconds: job.durationSeconds,
    expectedWidth: width,
    expectedHeight: height,
    expectedFrameRate: 24,
    subtitlePath: path.join(OUTPUT_DIR, subtitleFile)
  });
  const qc = {
    status: visualReport.status,
    checks: visualReport.checks,
    metadata,
    warnings: visualReport.warnings,
    failures: visualReport.failures,
    visualReport,
    audioReport
  };
  if (qc.status === "FAIL") {
    throw new Error(`QC gagal: ${visualReport.failures.join(" ")}`);
  }
  const completed = updateJob(job.id, { status: "completed", progress: 100, currentStep: "Selesai",
    output: `${job.id}.mp4`, thumbnail: `${job.id}-thumbnail.jpg`, qc,
    visualQcReport: visualReport, audioReport,
    visualQcReportFile: `qc/${job.id}/visual-qc-report.json`,
    audioReportFile: `qc/${job.id}/audio-report.json`,
    contactSheet: `qc/${job.id}/contact-sheet.jpg`,
    subtitleFile,
    videoType: "Animated motion-card (typography and moving graphic line), not AI-generated footage or character animation.",
    publishedReadiness: "UPLOAD WITH WARNINGS", monetization: [
      "Tidak ada generasi AI atau aset pihak ketiga digunakan pada video.",
      "Output ini adalah motion-card sederhana dengan audio AAC hening; bukan animasi karakter profesional.",
      "Monetisasi, kebijakan platform, dan kelayakan akun tidak dijamin."
    ] });
  return completed;
}

async function startJob(input) {
  const idea = safeText(input.idea);
  if (idea.length < 8) throw Object.assign(new Error("Masukkan ide minimal 8 karakter."), { status: 400 });
  const ratio = ["16:9", "9:16", "1:1"].includes(input.aspectRatio) ? input.aspectRatio : "16:9";
  const duration = Math.max(6, Math.min(MAX_DURATION_SECONDS, Math.round(Number(input.durationSeconds) || 12)));
  const resolution = input.resolution === "1080p" ? "1080p" : "720p";
  const characterSeed = safeText(input.characterName || "Primary Character", 80);
  const estimateUsd = 0;
  if (estimateUsd > MAX_PROJECT_SPEND_USD) throw Object.assign(new Error("Biaya melampaui batas biaya proyek yang dikonfigurasi."), { status: 402 });
  const id = crypto.randomUUID();
  const job = {
    id, idea, engine: engines.includes(input.engine) ? input.engine : "Cinematic", aspectRatio: ratio,
    durationSeconds: duration, resolution, status: "queued", progress: 0, currentStep: "Menunggu worker",
    createdAt: new Date().toISOString(), updatedAt: new Date().toISOString(),
    estimatedCostUsd: 0, actualProviderCostUsd: 0, paidProviderConsent: false,
    costLedger: [{ action: "local_ffmpeg_render", estimatedUsd: 0, actualUsd: 0, provider: "none" }],
    checkpoint: { stage: "queued", sceneIndex: 0 },
    scenes: makeScenes(idea, duration),
    characterLedger: [{
      id: crypto.randomUUID(), name: characterSeed, visualReference: "No generated reference",
      appearance: "No character generation", voice: "No synthesized voice", dialogue: "No dialogue track",
      appearances: makeScenes(idea, duration).map((scene, index) => ({ scene: index + 1, title: scene.title, status: "not_applicable" })),
      consistencyStatus: "NOT_APPLICABLE"
    }],
    agents: agents.map(([name, task], index) => ({ name, task, status: index === 0 ? "completed" : "completed",
      output: index === 0 ? "Brief diterima; mode lokal $0. Tidak ada API berbayar dipanggil." : "Aturan dan renderer lokal; bukan agen AI independen." })),
    rightsLedger: [{ asset: "Generated text and procedural background", source: "Local renderer",
      license: "Original procedural content", commercialUse: "Not independently verified; user remains responsible", notes: "No third-party source assets are bundled." }],
    publishingPackage: { title: idea.slice(0, 100), description: `Motion-card video: ${idea}\nLocally rendered by NIGHT DART 21.`,
      hashtags: ["#NightDart21", "#MotionDesign"], formats: [ratio], subtitle: "Not generated; no speech track." }
  };
  jobs.unshift(job);
  persistJobs();
  setImmediate(async () => {
    try { await renderVideo(job); }
    catch (error) { updateJob(job.id, { status: "failed", error: error.message, currentStep: "Pekerjaan gagal" }); }
  });
  return job;
}

async function providerHealth() {
  const disabled = (configured) => ({
    configured,
    reachable: false,
    enabled: false,
    message: "Remote provider calls are disabled by the hard $0 API-cost policy."
  });
  return {
    openai: disabled(Boolean(process.env.OPENAI_API_KEY)),
    gemini: disabled(Boolean(process.env.GEMINI_API_KEY))
  };
}

function loadUsage() {
  try {
    const usage = JSON.parse(fs.readFileSync(USAGE_FILE, "utf8"));
    return Array.isArray(usage) ? usage : [];
  } catch {
    return [];
  }
}
function recordUsage(entry) {
  const usage = loadUsage();
  usage.push({ id: crypto.randomUUID(), timestamp: new Date().toISOString(), ...entry });
  fs.writeFileSync(USAGE_FILE, JSON.stringify(usage.slice(-5000), null, 2), { mode: 0o600 });
  return usage[usage.length - 1];
}
function monthlySpend() {
  const month = new Date().toISOString().slice(0, 7);
  return loadUsage()
    .filter((entry) => entry.timestamp?.startsWith(month))
    .reduce((sum, entry) => sum + (Number(entry.actualUsd) || 0), 0);
}
function loadAssets() {
  try {
    const assets = JSON.parse(fs.readFileSync(ASSETS_FILE, "utf8"));
    return Array.isArray(assets) ? assets : [];
  } catch {
    return [];
  }
}
function persistAssets(assets) {
  fs.writeFileSync(ASSETS_FILE, JSON.stringify(assets, null, 2), { mode: 0o600 });
}
function monthLimit() {
  return Number(process.env.MAX_MONTHLY_SPEND_USD || 0);
}

function localTextPlan({ provider, idea }) {
  const title = safeText(idea, 100);
  const scenes = makeScenes(title, 12).map((scene, index) => ({
    title: scene.title,
    subtitle: scene.subtitle,
    duration: scene.duration,
    scene: index + 1
  }));
  recordUsage({
    provider: "local",
    action: "procedural_text_plan",
    estimatedUsd: 0,
    actualUsd: 0,
    status: "completed"
  });
  return {
    provider: "local-procedural",
    remoteProviderRequested: Boolean(provider && provider !== "local"),
    approved: false,
    estimatedUsd: 0,
    actualUsd: 0,
    plan: { title, scenes },
    monthlySpendUsd: monthlySpend(),
    note: "Deterministic local scene plan; no AI provider was contacted."
  };
}

function safeJob(id) {
  return jobs.find((job) => job.id === id);
}
function formatTimestamp(seconds) {
  const totalMinutes = Math.floor(seconds / 60);
  const hours = Math.floor(totalMinutes / 60);
  const minutes = totalMinutes % 60;
  const secs = Math.floor(seconds % 60);
  const millis = Math.round((seconds - Math.floor(seconds)) * 1000);
  return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${String(millis).padStart(3, "0")}`;
}
function buildPlatformMetadata(job, platform) {
  const vertical = job.aspectRatio === "9:16";
  return [
    `Platform: ${platform}`,
    `Upload mode: manual (official API integration not configured)`,
    `Title: ${job.publishingPackage.title}`,
    `Description: ${job.publishingPackage.description}`,
    `Hashtags: ${job.publishingPackage.hashtags.join(" ")}`,
    `Recommended aspect ratio: ${vertical ? "9:16" : job.aspectRatio}`,
    `Subtitle file: subtitles.vtt`,
    `Rights/AI disclosure: Review manually before upload`,
    `Monetization: UPLOAD WITH WARNINGS`
  ].join("\n");
}
function buildSubtitleVtt(job) {
  const subtitles = job.scenes.map((scene, index) =>
    `${index + 1}\n${formatTimestamp(index * (job.durationSeconds / job.scenes.length))} --> ${formatTimestamp((index + 1) * (job.durationSeconds / job.scenes.length))}\n${scene.title} — ${scene.subtitle}\n`
  ).join("\n");
  return `WEBVTT\n\n${subtitles.replace(/^\d+\n/gm, "")}`;
}
async function packageJob(job) {
  const mp4Path = path.join(OUTPUT_DIR, job.output);
  if (!job.output || !fs.existsSync(mp4Path) || !fs.statSync(mp4Path).isFile() || fs.statSync(mp4Path).size === 0) {
    throw new Error("File MP4 produksi wajib tidak tersedia atau kosong.");
  }
  const contactSheetPath = path.join(OUTPUT_DIR, job.contactSheet || "");
  if (!fs.existsSync(contactSheetPath) || !fs.statSync(contactSheetPath).isFile() || fs.statSync(contactSheetPath).size === 0) {
    throw new Error("Contact sheet wajib tidak tersedia atau kosong.");
  }
  const visualReportPath = path.join(OUTPUT_DIR, job.visualQcReportFile || "");
  const audioReportPath = path.join(OUTPUT_DIR, job.audioReportFile || "");
  const subtitlePath = path.join(OUTPUT_DIR, job.subtitleFile || "");
  const requiredEvidence = [visualReportPath, audioReportPath, subtitlePath];
  if (requiredEvidence.some((file) => !fs.existsSync(file) || !fs.statSync(file).isFile() || fs.statSync(file).size === 0)) {
    throw new Error("Berkas laporan QC atau subtitle wajib tidak tersedia atau kosong.");
  }
  const entries = [{ name: "production-report.json", data: Buffer.from(JSON.stringify({
    id: job.id, idea: job.idea, type: job.videoType, qc: job.qc,
    rightsLedger: job.rightsLedger, publishingPackage: job.publishingPackage,
    monetization: job.monetization, characterLedger: job.characterLedger,
    estimatedCostUsd: 0, costLedger: job.costLedger
  }, null, 2)) },
  { name: "storyboard.json", data: Buffer.from(JSON.stringify({
    title: job.publishingPackage.title, sceneCount: job.scenes.length, durationSeconds: job.durationSeconds,
    productionMethod: job.videoType, scenes: job.scenes
  }, null, 2)) },
  { name: "visual-qc-report.json", data: fs.readFileSync(visualReportPath) },
  { name: "audio-report.json", data: fs.readFileSync(audioReportPath) },
  { name: "subtitles.vtt", data: fs.readFileSync(subtitlePath) },
  { name: "metadata/title.txt", data: Buffer.from(job.publishingPackage.title) },
  { name: "metadata/description.txt", data: Buffer.from(job.publishingPackage.description) },
  { name: "metadata/hashtags.txt", data: Buffer.from(job.publishingPackage.hashtags.join(" ")) },
  { name: "publishing/youtube.txt", data: Buffer.from(buildPlatformMetadata(job, "YouTube")) },
  { name: "publishing/youtube-shorts.txt", data: Buffer.from(buildPlatformMetadata(job, "YouTube Shorts")) },
  { name: "publishing/tiktok.txt", data: Buffer.from(buildPlatformMetadata(job, "TikTok")) },
  { name: "publishing/instagram-reels.txt", data: Buffer.from(buildPlatformMetadata(job, "Instagram Reels")) },
  { name: "publishing/facebook.txt", data: Buffer.from(buildPlatformMetadata(job, "Facebook")) },
  { name: "publishing/x.txt", data: Buffer.from(buildPlatformMetadata(job, "X")) },
  { name: "publishing/pinterest.txt", data: Buffer.from(buildPlatformMetadata(job, "Pinterest")) },
  { name: "publishing/linkedin.txt", data: Buffer.from(buildPlatformMetadata(job, "LinkedIn")) }];
  entries.unshift({ name: "video.mp4", data: fs.readFileSync(mp4Path) });
  entries.push({ name: "contact-sheet.jpg", data: fs.readFileSync(contactSheetPath) });
  const thumbnailPath = path.join(OUTPUT_DIR, job.thumbnail || "");
  if (job.thumbnail && fs.existsSync(thumbnailPath) && fs.statSync(thumbnailPath).size > 0) {
    entries.push({ name: "thumbnail.jpg", data: fs.readFileSync(thumbnailPath) });
  }
  return makeZip(entries);
}

async function handleApi(req, res, url) {
  if (!authorized(req)) return json(res, 401, { error: "Autentikasi diperlukan." });
  if (req.method === "GET" && url.pathname === "/api/status") {
    const tools = await mediaTools();
    return json(res, 200, { app: "NIGHT DART 21", version: "0.2.0", ready: true, costGuard: { defaultMaxUsd: 0, projectMaxUsd: MAX_PROJECT_SPEND_USD, monthlyLimitUsd: monthLimit(), monthlySpendUsd: monthlySpend(), paidGenerationEnabled: false },
      tools: { ffmpeg: tools.ffmpeg, ffprobe: tools.ffprobe }, providerPolicy: "Remote provider calls disabled; local procedural fallback only.", remoteProviderCallsEnabled: false });
  }
  if (req.method === "GET" && url.pathname === "/api/providers") return json(res, 200, await providerHealth());
  if (req.method === "GET" && url.pathname === "/api/provider-registry") return json(res, 200, {
    paidGenerationEnabled: false,
    remoteProviderCallsEnabled: false,
    providers: [
      { id: "openai", reasoning: "Remote use disabled by hard $0 policy", generation: "Disabled",
        health: "local configuration status only; no network request", fallback: "Local procedural planner and FFmpeg renderer" },
      { id: "gemini", reasoning: "Remote use disabled until free quota can be verified safely", generation: "Disabled",
        health: "local configuration status only; no network request", fallback: "Local procedural planner and FFmpeg renderer" }
    ],
    retryPolicy: { attempts: 1, backoffMs: 2000, reason: "Local retry is available; provider retry is not invoked" }
  });
  if (req.method === "POST" && url.pathname === "/api/cost-estimate") {
    const body = await readBody(req);
    const duration = Math.max(6, Math.min(MAX_DURATION_SECONDS, Math.round(Number(body.durationSeconds) || 12)));
    return json(res, 200, { providerEstimatedUsd: 0, infrastructureNote: "Server hosting/storage costs are provider-specific and not measured.",
      defaultApprovalRequired: true, paidProviderConsent: false, durationSeconds: duration,
      result: "Local FFmpeg motion-card production; no third-party API cost." });
  }
  if (req.method === "GET" && url.pathname === "/api/usage") return json(res, 200, {
    monthlyLimitUsd: monthLimit(), monthlySpendUsd: monthlySpend(), projectDefaultLimitUsd: MAX_PROJECT_SPEND_USD,
    entries: loadUsage().slice(-100)
  });
  if (req.method === "GET" && url.pathname === "/api/assets") return json(res, 200, loadAssets());
  if (req.method === "POST" && url.pathname === "/api/assets") {
    const contentType = String(req.headers["content-type"] || "application/octet-stream").slice(0, 100);
    if (!/^image\/|^audio\/|^application\/(?:octet-stream|pdf)/.test(contentType)) {
      return json(res, 415, { error: "Jenis aset harus gambar, audio, PDF, atau binary." });
    }
    const data = await readBinary(req);
    const id = crypto.randomUUID();
    const originalName = safeText(req.headers["x-filename"] || "asset", 120).replace(/[^A-Za-z0-9._]/g, "_");
    const license = safeText(req.headers["x-license"] || "unverified", 200);
    const commercial = req.headers["x-commercial"] === "true";
    const attribution = safeText(req.headers["x-attribution"] || "", 300);
    const extension = path.extname(originalName).toLowerCase() || "";
    const storedName = `${id}${extension}`;
    fs.writeFileSync(path.join(ASSETS_DIR, storedName), data, { mode: 0o600 });
    const asset = { id, name: originalName, storedName, contentType, sizeBytes: data.length,
      sha256: crypto.createHash("sha256").update(data).digest("hex"),
      acquiredAt: new Date().toISOString(), license, commercialUse: commercial,
      attribution, blocked: !commercial || license === "unverified",
      status: (!commercial || license === "unverified") ? "COPYRIGHT BLOCKED" : "LICENSE RECORDED" };
    const assets = loadAssets();
    assets.unshift(asset);
    persistAssets(assets);
    recordUsage({ provider: "local", action: "asset_upload", estimatedUsd: 0, actualUsd: 0, status: "completed" });
    return json(res, 201, asset);
  }
  if (req.method === "POST" && url.pathname === "/api/ai/plan") {
    const body = await readBody(req);
    const result = localTextPlan({
      provider: safeText(body.provider, 20).toLowerCase(),
      idea: safeText(body.idea, 500)
    });
    return json(res, 200, result);
  }
  if (req.method === "GET" && url.pathname === "/api/catalog") return json(res, 200, { engines, agents: agents.map(([name, task]) => ({ name, task })),
    modes: ["Adaptive PRO", "Maximum ULTIMATE"], activeMode: "Adaptive PRO", note: "Engine selections label the locally rendered template; they do not activate distinct generative models." });
  if (req.method === "GET" && url.pathname === "/api/jobs") return json(res, 200, jobs.map(({ scenes, agents: agentList, ...job }) => job));
  if (req.method === "POST" && url.pathname === "/api/jobs") {
    const body = await readBody(req);
    const job = await startJob(body);
    return json(res, 202, job);
  }
  const actionMatch = url.pathname.match(/^\/api\/jobs\/([0-9a-f-]+)\/(pause|resume|retry)$/i);
  if (req.method === "POST" && actionMatch) {
    const job = safeJob(actionMatch[1]);
    if (!job) return json(res, 404, { error: "Proyek tidak ditemukan." });
    const action = actionMatch[2].toLower();
    if (action === "pause" && ["queued", "rendering", "quality_check"].includes(job.status)) {
      const updated = updateJob(job.id, { status: "paused", currentStep: "Dijeda oleh pengguna", pausedAt: new Date().toISOString() });
      return json(res, 200, updated);
    }
    if (action === "resume" && job.status === "paused") {
      const updated = updateJob(job.id, { status: "rendering", currentStep: "Melanjutkan dari checkpoint", pausedAt: null });
      setImmediate(async () => {
        try { await renderVideo(updated); }
        catch (error) { updateJob(job.id, { status: "failed", error: error.message, currentStep: "Pekerjaan gagal" }); }
      });
      return json(res, 202, updated);
    }
    if (action === "retry" && ["failed", "paused"].includes(job.status)) {
      const updated = updateJob(job.id, { status: "queued", progress: 0, error: null, currentStep: "Mencoba produksi ulang",
        checkpoint: { stage: "queued", sceneIndex: 0 }, pausedAt: null });
      setImmediate(async () => {
        try { await renderVideo(updated); }
        catch (error) { updateJob(job.id, { status: "failed", error: error.message, currentStep: "Pekerjaan gagal" }); }
      });
      return json(res, 202, updated);
    }
    return json(res, 409, { error: "Aksi tidak tersedia untuk status proyek saat ini.", status: job.status });
  }
  const jobMatch = url.pathname.match(/^\/api\/jobs\/([0-9a-f-]+)$/i);
  if (req.method === "GET" && jobMatch) {
    const job = safeJob(jobMatch[1]);
    return job ? json(res, 200, job) : json(res, 404, { error: "Proyek tidak ditemukan." });
  }
  const assetMatch = url.pathname.match(/^\/api\/assets\/([0-9a-f-]+)$/i);
  if (req.method === "GET" && assetMatch) {
    const asset = loadAssets().find((item) => item.id === assetMatch[1]);
    if (!asset) return json(res, 404, { error: "Aset tidak ditemukan." });
    const file = path.join(ASSETS_DIR, asset.storedName);
    if (!fs.existsSync(file)) return json(res, 404, { error: "File aset tidak ditemukan." });
    res.writeHead(200, { "content-type": asset.contentType, "content-length": fs.statSync(file).size,
      "content-disposition": `inline; filename="${asset.name.replace(/"/g, "")}"`, "x-content-type-options": "nosniff" });
    return res.end(fs.readFileSync(file));
  }
  const fileMatch = url.pathname.match(/^\/api\/jobs\/([0-9a-f-]+)\/(video|package|thumbnail|contact-sheet|visual-report|audio-report)$/i);
  if (req.method === "GET" && fileMatch) {
    const job = safeJob(fileMatch[1]);
    if (!job) return json(res, 404, { error: "Proyek tidak ditemukan." });
    if (job.status !== "completed") return json(res, 409, { error: "File belum tersedia.", status: job.status });
    const kind = fileMatch[2];
    const isPackage = kind === "package";
    const fileProperties = {
      thumbnail: { property: "thumbnail", type: "image/jpeg", extension: "jpg", disposition: "inline", notFound: "Thumbnail belum tersedia." },
      "contact-sheet": { property: "contactSheet", type: "image/jpeg", extension: "jpg", disposition: "inline", notFound: "Bukti QC belum tersedia." },
      "visual-report": { property: "visualQcReportFile", type: "application/json; charset=utf-8", extension: "json", disposition: "attachment", notFound: "Bukti QC belum tersedia." },
      "audio-report": { property: "audioReportFile", type: "application/json; charset=utf-8", extension: "json", disposition: "attachment", notFound: "Bukti QC belum tersedia." }
    };
    const fileInfo = fileProperties[kind];
    let file;
    if (fileInfo) {
      const relativePath = job[fileInfo.property];
      if (typeof relativePath !== "string" || !relativePath) {
        return json(res, 404, { error: fileInfo.notFound });
      }
      const resolvedPath = path.resolve(OUTPUT_DIR, relativePath);
      if (!resolvedPath.startsWith(`${OUTPUT_DIR}${path.sep}`) || !fs.existsSync(resolvedPath)) {
        return json(res, 404, { error: fileInfo.notFound });
      }
      const fileStat = fs.statSync(resolvedPath);
      if (!fileStat.isFile() || fileStat.size === 0) return json(res, 404, { error: fileInfo.notFound });
      file = fs.readFileSync(resolvedPath);
    } else if (isPackage) {
      file = await packageJob(job);
    } else {
      const videoPath = path.join(OUTPUT_DIR, job.output || "");
      if (!job.output || !fs.existsSync(videoPath) || !fs.statSync(videoPath).isFile()) {
        return json(res, 404, { error: "Video belum tersedia." });
      }
      file = fs.readFileSync(videoPath);
    }
    const extension = isPackage ? "zip" : fileInfo?.extension || (kind === "thumbnail" ? "jpg" : "mp4");
    const contentType = isPackage ? "application/zip" : fileInfo?.type ||
      (kind === "thumbnail" ? "image/jpeg" : "video/mp4");
    const disposition = fileInfo?.disposition || (kind === "thumbnail" ? "inline" : "attachment");
    res.writeHead(200, { "content-type": contentType,
      "content-length": file.length, "content-disposition": `${disposition}; filename="night-dart-${job.id}.${extension}"`,
      "x-content-type-options": "nosniff" });
    return res.end(file);
  }
  return json(res, 404, { error: "Endpoint tidak ditemukan." });
}

const types = { ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml" };
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://${req.headers.host || "localhost"}`);
  try {
    if (url.pathname.startsWith("/api/")) return await handleApi(req, res, url);
    const pathname = url.pathname === "/" ? "/index.html" : decodeURIComponent(url.pathname);
    const file = path.resolve(ROOT, "public", `.${pathname}`);
    if (!file.startsWith(`${path.resolve(ROOT, "public")}${path.sep}`)) return json(res, 403, { error: "Forbidden" });
    fs.readFile(file, (error, content) => {
      if (error) return json(res, 404, { error: "Not found" });
      res.writeHead(200, { "content-type": types[path.extname(file)] || "application/octet-stream",
        "x-content-type-options": "nosniff", "referrer-policy": "no-referrer",
        "content-security-policy": "default-src 'self'; style-src 'self'; script-src 'self'; media-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'" });
      res.end(content);
    });
  } catch (error) {
    json(res, error.status || 500, { error: error.status ? error.message : "Kesalahan internal. Periksa log server." });
    if (!error.status) console.error("Request failed:", error.message);
  }
});

ensureStorage();
server.listen(PORT, "0.0.0.0", () => console.log(`NIGHT DART 21 listening on http://0.0.0.0:${PORT}`));
for (const job of jobs.filter((item) => ["queued", "rendering", "quality_check"].includes(item.status))) {
  const recovered = updateJob(job.id, { status: "queued", progress: 0, error: null,
    currentStep: "Pemulihan antrean setelah restart", checkpoint: { stage: "queued", sceneIndex: 0 } });
  setImmediate(async () => {
    try { await renderVideo(recovered); }
    catch (error) { updateJob(recovered.id, { status: "failed", error: error.message, currentStep: "Pekerjaan gagal" }); }
  });
}
