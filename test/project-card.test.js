const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function loadProjectCard() {
  const elements = new Map();
  const document = {
    querySelector(selector) {
      if (!elements.has(selector)) elements.set(selector, { addEventListener() {} });
      return elements.get(selector);
    }
  };
  const context = { document, navigator: {}, fetch: () => new Promise(() => {}) };
  const app = fs.readFileSync(path.join(__dirname, "../public/app.js"), "utf8");
  vm.runInNewContext(app, context);
  return context.projectCard;
}

const completedJob = {
  id: "123e4567-e89b-12d3-a456-426614174000",
  idea: "QC dashboard regression",
  status: "completed",
  engine: "Cinematic",
  aspectRatio: "16:9",
  createdAt: "2026-01-01T00:00:00.000Z",
  progress: 100,
  currentStep: "Selesai",
  qc: { status: "WARNING", checks: [] },
  videoType: "Local motion-card",
  thumbnail: "thumbnail.jpg",
  contactSheet: "qc/contact-sheet.jpg",
  visualQcReportFile: "qc/visual-qc-report.json",
  audioReportFile: "qc/audio-report.json"
};

test("completed project card exposes available contact sheet and QC report links", () => {
  const html = loadProjectCard()(completedJob);

  assert.match(html, /href="\/api\/jobs\/123e4567-e89b-12d3-a456-426614174000\/contact-sheet"/);
  assert.match(html, /alt="Contact sheet hasil QC"/);
  assert.match(html, /href="\/api\/jobs\/123e4567-e89b-12d3-a456-426614174000\/visual-report">Laporan visual QC<\/a>/);
  assert.match(html, /href="\/api\/jobs\/123e4567-e89b-12d3-a456-426614174000\/audio-report">Laporan audio QC<\/a>/);
});

test("completed legacy project card without QC evidence keeps working without dead evidence links", () => {
  const { contactSheet, visualQcReportFile, audioReportFile, ...legacyJob } = completedJob;
  const html = loadProjectCard()(legacyJob);

  assert.match(html, /<video controls preload="metadata"/);
  assert.match(html, /\/api\/jobs\/123e4567-e89b-12d3-a456-426614174000\/package/);
  assert.doesNotMatch(html, /contact-sheet|visual-report|audio-report/);
});
