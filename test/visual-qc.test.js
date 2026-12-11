const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync, spawnSync } = require("node:child_process");
const { characterConsistency, inspectAudio, inspectSubtitle, parseFrameRate, runVisualQc } = require("../src/visual-qc");

const mediaToolsAvailable = ["ffmpeg", "ffprobe"].every((binary) =>
  spawnSync(binary, ["-version"], { stdio: "ignore" }).status === 0
);

test("parseFrameRate handles rational values and rejects invalid metadata", () => {
  assert.equal(parseFrameRate("24000/1001"), 24000 / 1001);
  assert.equal(parseFrameRate("24/1"), 24);
  assert.equal(parseFrameRate("0/0"), null);
  assert.equal(parseFrameRate("unknown"), null);
});

test("character QC compares declared per-scene design parameters without claiming visual identity", () => {
  const designParameters = {
    palette: { head: "#ebb174", body: "#1c3956" },
    proportions: { headDiameterPx: 110, bodyHeightPx: 160 }
  };
  const matching = characterConsistency({
    designParameters,
    sceneDesignParameters: [designParameters, structuredClone(designParameters)]
  }, 2, 2);
  assert.equal(matching.status, "WARNING");
  assert.equal(matching.declaredParametersConsistent, true);
  assert.equal(matching.verified, false);

  const inconsistent = characterConsistency({
    designParameters,
    sceneDesignParameters: [designParameters, { ...designParameters, proportions: { headDiameterPx: 80 } }]
  }, 2, 2);
  assert.equal(inconsistent.status, "FAIL");
  assert.equal(inconsistent.declaredParametersConsistent, false);
});

test("audio QC labels a missing audio stream explicitly as a warning", async () => {
  const report = await inspectAudio("unused-ffmpeg", {
    format: { format_name: "mov,mp4,m4a,3gp,3g2,mj2" },
    streams: [{ codec_type: "video" }]
  }, "unused-video.mp4", 5);
  assert.equal(report.status, "NO_AUDIO_TRACK");
  assert.equal(report.severity, "WARNING");
  assert.equal(report.codec, null);
});

test("audio QC warns on a silent stream and passes measurable audio", async () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-audio-qc-test-"));
  const ffmpegPath = path.join(directory, "ffmpeg-stub");
  const metadata = {
    format: { format_name: "mov,mp4,m4a,3gp,3g2,mj2", duration: "5" },
    streams: [{
      codec_type: "audio", codec_name: "aac", duration: "5",
      sample_rate: "44100", channels: 2, channel_layout: "stereo"
    }]
  };
  try {
    fs.writeFileSync(ffmpegPath, "#!/usr/bin/env node\nprocess.stderr.write('max_volume: -inf dB\\nmean_volume: -inf dB\\n');\n");
    fs.chmodSync(ffmpegPath, 0o700);
    const silent = await inspectAudio(ffmpegPath, metadata, "unused-video.mp4", 5);
    assert.equal(silent.status, "WARNING");
    assert.equal(silent.volume.peakDb, "-inf");
    assert.match(silent.note, /silent/i);

    fs.writeFileSync(ffmpegPath, "#!/usr/bin/env node\nprocess.stderr.write('max_volume: -12.0 dB\\nmean_volume: -24.0 dB\\n');\n");
    const audible = await inspectAudio(ffmpegPath, metadata, "unused-video.mp4", 5);
    assert.equal(audible.status, "PASS");
    assert.equal(audible.format.codec, "aac");
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test("subtitle QC rejects malformed timing and cues that extend beyond the video", () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-subtitle-qc-test-"));
  const subtitlePath = path.join(directory, "subtitles.vtt");
  try {
    fs.writeFileSync(subtitlePath, "WEBVTT\n\n00:00:00.000 --> 00:00:04.000\nScene one\n");
    assert.equal(inspectSubtitle(subtitlePath, 4).valid, true);

    fs.writeFileSync(subtitlePath, "WEBVTT\n\n00:00:03.000 --> 00:00:08.000\nScene one\n");
    assert.equal(inspectSubtitle(subtitlePath, 4).valid, false);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test("runVisualQc writes explicit failure and no-audio reports when the MP4 is missing", async () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-visual-qc-test-"));
  try {
    const result = await runVisualQc({
      videoPath: path.join(directory, "missing.mp4"),
      outputDirectory: path.join(directory, "reports"),
      sceneCount: 2,
      expectedDurationSeconds: 6
    });
    assert.equal(result.visualReport.status, "FAIL");
    assert.equal(result.visualReport.contactSheet.status, "FAIL");
    assert.equal(result.audioReport.status, "NO_AUDIO_TRACK");
    assert.equal(result.audioReport.severity, "WARNING");
    assert.equal(fs.existsSync(path.join(directory, "reports", "visual-qc-report.json")), true);
    assert.equal(fs.existsSync(path.join(directory, "reports", "audio-report.json")), true);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test("visual QC samples real scene frames and reports missing audio accurately", {
  skip: mediaToolsAvailable ? false : "requires FFmpeg and ffprobe"
}, async () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-visual-qc-media-test-"));
  const videoPath = path.join(directory, "two-scenes.mp4");
  const subtitlePath = path.join(directory, "subtitles.srt");
  const designParameters = {
    palette: { head: "#ebb174", body: "#1c3956" },
    proportions: { headDiameterPx: 110, bodyHeightPx: 160 }
  };
  try {
    execFileSync("ffmpeg", [
      "-hide_banner", "-loglevel", "error", "-y",
      "-f", "lavfi", "-i", "color=c=red:s=320x180:r=12:d=1",
      "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=12:d=1",
      "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
      "-map", "[v]", "-r", "12", "-c:v", "libx264", "-pix_fmt", "yuv420p",
      "-movflags", "+faststart", videoPath
    ], { stdio: "ignore" });
    fs.writeFileSync(subtitlePath,
      "1\n00:00:00,000 --> 00:00:01,000\nScene one\n\n2\n00:00:01,000 --> 00:00:02,000\nScene two\n");

    const result = await runVisualQc({
      videoPath,
      outputDirectory: directory,
      sceneCount: 2,
      expectedDurationSeconds: 2,
      expectedWidth: 320,
      expectedHeight: 180,
      expectedFrameRate: 12,
      subtitlePath,
      character: {
        designParameters,
        sceneDesignParameters: [designParameters, structuredClone(designParameters)]
      }
    });

    test("visual QC creates a contact sheet for a one-scene video", {
      skip: mediaToolsAvailable ? false : "requires FFmpeg and ffprobe"
    }, async () => {
      const directory = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-one-scene-qc-test-"));
      const videoPath = path.join(directory, "single-scene.mp4");
      try {
        execFileSync("ffmpeg", [
          "-hide_banner", "-loglevel", "error", "-y",
          "-f", "lavfi", "-i", "color=c=purple:s=320x180:r=12:d=1",
          "-c:v", "libx264", "-pix_fmt", "yuv420p", videoPath
        ], { stdio: "ignore" });
        const result = await runVisualQc({
          videoPath,
          outputDirectory: directory,
          sceneCount: 1,
          expectedDurationSeconds: 1,
          expectedWidth: 320,
          expectedHeight: 180,
          expectedFrameRate: 12
        });
        assert.equal(result.visualReport.contactSheet.status, "PASS");
        assert.equal(result.visualReport.sampleFrameCount, 1);
        assert.ok(fs.statSync(path.join(directory, "contact-sheet.jpg")).size > 0);
      } finally {
        fs.rmSync(directory, { recursive: true, force: true });
      }
    });

    assert.equal(result.visualReport.status, "WARNING");
    assert.equal(result.visualReport.contactSheet.status, "PASS");
    assert.equal(result.visualReport.sampleFrameCount, 2);
    assert.equal(result.visualReport.audio.status, "NO_AUDIO_TRACK");
    assert.equal(result.visualReport.subtitle.valid, true);
    assert.equal(result.visualReport.characterConsistency.declaredParametersConsistent, true);

    const pixelAt = (x) => execFileSync("ffmpeg", [
      "-v", "error", "-i", path.join(directory, "contact-sheet.jpg"),
      "-vf", `format=rgb24,crop=2:2:${x}:134`, "-frames:v", "1",
      "-f", "rawvideo", "-pix_fmt", "rgb24", "-"
    ], { maxBuffer: 1024 });
    const red = pixelAt(238);
    const blue = pixelAt(718);
    assert.equal(red.length, 12);
    assert.equal(blue.length, 12);
    assert.ok(red[0] > red[2] + 80, "first contact-sheet sample should be red from scene one");
    assert.ok(blue[2] > blue[0] + 80, "second contact-sheet sample should be blue from scene two");
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});
