const test = require("node:test");
const assert = require("node:assert/strict");
const { execFileSync, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { buildCharacterTimeline } = require("../src/animation-timeline");

const ffmpegAvailable = spawnSync("ffmpeg", ["-version"], { stdio: "ignore" }).status === 0;

test("character timeline accounts for crossfades and places subtitle cues between transitions", () => {
  const timeline = buildCharacterTimeline(4, 5, 0.5);
  assert.equal(timeline.expected_duration_seconds, 18.5);
  assert.deepEqual(timeline.transition_offsets_seconds, [4.5, 9, 13.5]);
  assert.deepEqual(timeline.subtitle_cues[0], { scene: 1, start_seconds: 0, end_seconds: 4.75 });
  assert.deepEqual(timeline.subtitle_cues[1], { scene: 2, start_seconds: 4.75, end_seconds: 9.25 });
  assert.match(timeline.filter_complex, /xfade=transition=fade:duration=0\.500:offset=13\.500/);
});

test("character timeline rejects invalid scene and transition durations", () => {
  assert.throws(() => buildCharacterTimeline(1, 5, 0.5), /at least two scenes/);
  assert.throws(() => buildCharacterTimeline(3, 5, 5), /durations are invalid/);
  assert.throws(() => buildCharacterTimeline(3, 5, 0.5, 0), /durations are invalid/);
});

test("timeline CLI persists transition timing into the storyboard", () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-timeline-cli-test-"));
  const storyboardPath = path.join(directory, "storyboard.json");
  try {
    fs.writeFileSync(storyboardPath, JSON.stringify({ scene_count: 2, scene_seconds: 4, scenes: [{}, {}] }));
    execFileSync(process.execPath, [
      path.join(__dirname, "..", "scripts", "character-timeline.js"),
      storyboardPath
    ], { stdio: "ignore" });
    const storyboard = JSON.parse(fs.readFileSync(storyboardPath, "utf8"));
    assert.equal(storyboard.expected_duration_seconds, 7.5);
    assert.deepEqual(storyboard.timeline.transition_offsets_seconds, [3.5]);
    assert.deepEqual(storyboard.timeline.subtitle_cues.map((cue) => [cue.start_seconds, cue.end_seconds]), [
      [0, 3.75], [3.75, 7.5]
    ]);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test("generated xfade timeline renders to its declared duration", {
  skip: ffmpegAvailable ? false : "requires FFmpeg"
}, () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-transition-test-"));
  const videoPath = path.join(directory, "transitions.mp4");
  const timeline = buildCharacterTimeline(3, 1, 0.25, 12);
  try {
    const args = ["-hide_banner", "-loglevel", "error", "-y"];
    for (const color of ["red", "green", "blue"]) {
      args.push("-f", "lavfi", "-i", `color=c=${color}:s=320x180:r=12:d=1`);
    }
    args.push(
      "-filter_complex", timeline.filter_complex,
      "-map", `[${timeline.output_label}]`,
      "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
      "-movflags", "+faststart", videoPath
    );
    execFileSync("ffmpeg", args, { stdio: "ignore" });
    const report = JSON.parse(execFileSync("ffprobe", [
      "-v", "error", "-show_entries", "format=duration", "-of", "json", videoPath
    ], { encoding: "utf8" }));
    const actualDuration = Number(report.format.duration);
    assert.ok(Math.abs(actualDuration - timeline.expected_duration_seconds) < 1 / 12,
      `expected ${timeline.expected_duration_seconds}s, got ${actualDuration}s`);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});
