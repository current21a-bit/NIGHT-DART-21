const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFile } = require("node:child_process");
const { promisify, isDeepStrictEqual } = require("node:util");

const execFileAsync = promisify(execFile);

function parseFrameRate(value) {
  if (typeof value !== "string") return null;
  const [numerator, denominator = "1"] = value.split("/");
  const rate = Number(numerator) / Number(denominator);
  return Number.isFinite(rate) && rate > 0 ? rate : null;
}

function frameRateText(stream) {
  const average = stream?.avg_frame_rate;
  return parseFrameRate(average) !== null ? average : stream?.r_frame_rate || null;
}

function characterConsistency(character, sceneCount, sampleFrameCount) {
  if (!character) {
    return {
      status: "NOT_APPLICABLE",
      severity: "WARNING",
      verified: false,
      sampleFrameCount,
      limitations: ["This production does not render a character; identity consistency is not applicable."]
    };
  }

  const parameters = character.designParameters;
  const sceneParameters = character.sceneDesignParameters || [];
  const paletteValues = parameters?.palette && Object.values(parameters.palette);
  const proportionValues = parameters?.proportions && Object.values(parameters.proportions);
  const hasPalette = Array.isArray(paletteValues) && paletteValues.length > 0 &&
    paletteValues.every((color) => typeof color === "string" && /^#[\da-f]{6}$/i.test(color));
  const hasProportions = Array.isArray(proportionValues) && proportionValues.length > 0 &&
    proportionValues.every((size) => Number.isFinite(size) && size > 0);
  const declarationsMatch = sceneParameters.length === sceneCount &&
    sceneParameters.every((scene) => isDeepStrictEqual(scene, parameters));
  const failures = [];
  if (!hasPalette) failures.push("Character palette parameters are missing.");
  if (!hasProportions) failures.push("Character proportion parameters are missing.");
  if (!declarationsMatch) failures.push("Per-scene character parameters do not match the shared design.");

  return {
    status: failures.length ? "FAIL" : "WARNING",
    severity: failures.length ? "FAIL" : "WARNING",
    verified: false,
    sampleFrameCount,
    designParameters: parameters || null,
    declaredParametersConsistent: failures.length === 0,
    failures,
    limitations: [
      "The report compares declared palette and proportion parameters across scenes.",
      "It does not perform semantic or pixel-level character identity recognition; review the contact sheet."
    ]
  };
}

async function probeVideo(ffprobePath, videoPath) {
  const { stdout } = await execFileAsync(ffprobePath, [
    "-v", "error",
    "-show_entries",
    "format=duration,format_name,size:stream=codec_name,codec_type,width,height,r_frame_rate,avg_frame_rate,sample_rate,sample_fmt,channels,channel_layout,bit_rate,duration",
    "-of", "json",
    videoPath
  ], { timeout: 30000, maxBuffer: 2 * 1024 * 1024 });
  return JSON.parse(stdout);
}

async function decodeVideo(ffmpegPath, videoPath) {
  await execFileAsync(ffmpegPath, ["-v", "error", "-i", videoPath, "-f", "null", "-"], {
    timeout: 120000,
    maxBuffer: 2 * 1024 * 1024
  });
}

async function makeContactSheet(ffmpegPath, videoPath, outputPath, duration, sceneCount) {
  const temporaryDirectory = fs.mkdtempSync(path.join(os.tmpdir(), "night-dart-qc-"));
  const samples = [];
  try {
    for (let index = 0; index < sceneCount; index++) {
      const sampleTime = duration * (index + 0.5) / sceneCount;
      const samplePath = path.join(temporaryDirectory, `scene-${String(index + 1).padStart(2, "0")}.png`);
      await execFileAsync(ffmpegPath, [
        "-hide_banner", "-loglevel", "error", "-y",
        "-ss", sampleTime.toFixed(3), "-i", videoPath,
        "-frames:v", "1",
        "-vf", "scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:(ow-iw)/2:(oh-ih)/2",
        samplePath
      ], { timeout: 30000, maxBuffer: 2 * 1024 * 1024 });
      if (!fs.existsSync(samplePath) || fs.statSync(samplePath).size === 0) {
        throw new Error(`Could not extract sample frame for scene ${index + 1}.`);
      }
      samples.push(samplePath);
    }

    fs.rmSync(outputPath, { force: true });
    const args = ["-hide_banner", "-loglevel", "error", "-y", "-i", samples[0]];
    if (samples.length === 1) {
      args.push("-frames:v", "1", "-q:v", "2", outputPath);
    } else {
      const inputs = samples.slice(1).flatMap((sample) => ["-i", sample]);
      const stack = `${samples.map((_, index) => `[${index}:v]`).join("")}hstack=inputs=${samples.length}[sheet]`;
      args.push(...inputs, "-filter_complex", stack, "-map", "[sheet]", "-frames:v", "1", "-q:v", "2", outputPath);
    }
    await execFileAsync(ffmpegPath, args, { timeout: 30000, maxBuffer: 2 * 1024 * 1024 });
    if (!fs.existsSync(outputPath) || fs.statSync(outputPath).size === 0) {
      throw new Error("FFmpeg did not create a non-empty contact sheet.");
    }
    return samples.length;
  } finally {
    fs.rmSync(temporaryDirectory, { recursive: true, force: true });
  }
}

async function inspectAudio(ffmpegPath, metadata, videoPath, videoDuration) {
  const audioStream = metadata.streams?.find((stream) => stream.codec_type === "audio");
  if (!audioStream) {
    return {
      status: "NO_AUDIO_TRACK",
      severity: "WARNING",
      codec: null,
      durationSeconds: null,
      containerFormat: metadata.format?.format_name || null,
      format: null,
      note: "The MP4 has no audio stream."
    };
  }

  const audioDuration = Number(audioStream.duration || metadata.format?.duration);
  const tolerance = Math.max(0.5, videoDuration * 0.05);
  const failures = [];
  const warnings = [];
  if (!audioStream.codec_name) failures.push("Audio codec is missing.");
  if (!Number.isFinite(audioDuration) || Math.abs(audioDuration - videoDuration) > tolerance) {
    failures.push("Audio duration is missing or differs from video duration beyond tolerance.");
  }

  let volume = null;
  try {
    const result = await execFileAsync(ffmpegPath, [
      "-hide_banner", "-v", "info", "-i", videoPath,
      "-map", "0:a:0", "-vn", "-af", "volumedetect", "-f", "null", "-"
    ], { timeout: 120000, maxBuffer: 2 * 1024 * 1024 });
    const output = `${result.stdout}\n${result.stderr}`;
    const peak = output.match(/max_volume:\s*(-?(?:\d+(?:\.\d+)?|inf))\s*dB/i);
    const mean = output.match(/mean_volume:\s*(-?(?:\d+(?:\.\d+)?|inf))\s*dB/i);
    const decibels = (value) => /^-?inf$/i.test(value) ? (value.startsWith("-") ? -Infinity : Infinity) : Number(value);
    if (peak) volume = { peakDb: decibels(peak[1]), meanDb: mean ? decibels(mean[1]) : null };
    else warnings.push("Audio volume analysis returned no measurable peak level.");
  } catch (error) {
    warnings.push(`Audio volume analysis unavailable: ${error.message}`);
  }

  const silent = volume && (volume.peakDb === -Infinity ||
    (Number.isFinite(volume.peakDb) && volume.peakDb <= -60));
  const volumeReport = volume ? {
    peakDb: Number.isFinite(volume.peakDb) ? volume.peakDb : "-inf",
    meanDb: Number.isFinite(volume.meanDb) ? volume.meanDb : volume.meanDb === -Infinity ? "-inf" : null
  } : null;
  if (silent) warnings.push("The audio stream is silent or near-silent (peak at or below -60 dBFS).");
  return {
    status: failures.length ? "FAIL" : warnings.length || silent ? "WARNING" : "PASS",
    severity: failures.length ? "FAIL" : warnings.length || silent ? "WARNING" : "PASS",
    codec: audioStream.codec_name || null,
    durationSeconds: Number.isFinite(audioDuration) ? audioDuration : null,
    containerFormat: metadata.format?.format_name || null,
    format: {
      codec: audioStream.codec_name || null,
      sampleRate: audioStream.sample_rate || null,
      sampleFormat: audioStream.sample_fmt || null,
      channels: audioStream.channels || null,
      channelLayout: audioStream.channel_layout || null,
      bitRate: audioStream.bit_rate || null
    },
    sampleRate: audioStream.sample_rate || null,
    channels: audioStream.channels || null,
    channelLayout: audioStream.channel_layout || null,
    volume: volumeReport,
    warnings,
    failures,
    note: silent ? "A technical audio stream exists, but it is silent or near-silent." : null
  };
}

function check(name, passed, details = null) {
  return { name, passed: Boolean(passed), severity: passed ? "PASS" : "FAIL", details };
}

function timestampSeconds(value) {
  const match = value.match(/^(\d{2}):(\d{2}):(\d{2})[,.](\d{3})$/);
  if (!match) return null;
  return Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3]) + Number(match[4]) / 1000;
}

function inspectSubtitle(subtitlePath, videoDuration) {
  if (!fs.existsSync(subtitlePath) || !fs.statSync(subtitlePath).isFile() || fs.statSync(subtitlePath).size === 0) {
    return { valid: false, cueCount: 0, reason: "Subtitle file is missing or empty." };
  }
  const content = fs.readFileSync(subtitlePath, "utf8");
  const timingLines = content.split(/\r?\n/).filter((line) => line.includes("-->"));
  const validLines = timingLines.map((line) => {
    const match = line.match(/^(\d{2}:\d{2}:\d{2}[,.]\d{3})\s+-->\s+(\d{2}:\d{2}:\d{2}[,.]\d{3})(?:\s+.*)?$/);
    if (!match) return false;
    const start = timestampSeconds(match[1]);
    const end = timestampSeconds(match[2]);
    return start !== null && end !== null && end > start && end <= videoDuration + 0.5;
  });
  return {
    valid: timingLines.length > 0 && validLines.every(Boolean),
    cueCount: timingLines.length,
    reason: timingLines.length === 0 ? "No subtitle cues were found."
      : validLines.every(Boolean) ? null : "Subtitle cue timing is malformed or extends beyond the video."
  };
}

async function runVisualQc(options) {
  const videoPath = path.resolve(options.videoPath);
  const outputDirectory = path.resolve(options.outputDirectory || path.dirname(videoPath));
  const ffmpegPath = options.ffmpegPath || "ffmpeg";
  const ffprobePath = options.ffprobePath || "ffprobe";
  const videoFile = options.videoFile || path.basename(videoPath);
  const sceneCount = Number(options.sceneCount || 1);
  const expectedDuration = Number(options.expectedDurationSeconds);
  const expectedFrameRate = options.expectedFrameRate == null ? null : Number(options.expectedFrameRate);
  const expectedWidth = options.expectedWidth == null ? null : Number(options.expectedWidth);
  const expectedHeight = options.expectedHeight == null ? null : Number(options.expectedHeight);
  const checks = [];
  const failures = [];
  const warnings = [];
  const contactSheetPath = path.join(outputDirectory, "contact-sheet.jpg");
  let metadata = null;
  let videoStream = null;
  let videoDuration = 0;
  let sampleFrameCount = 0;
  let audioReport;

  fs.mkdirSync(outputDirectory, { recursive: true });
  const exists = fs.existsSync(videoPath) && fs.statSync(videoPath).isFile() && fs.statSync(videoPath).size > 0;
  checks.push(check("Video file exists and is non-empty", exists));
  if (!exists) failures.push(`Video file is missing or empty: ${videoFile}`);

  if (exists) {
    try {
      metadata = await probeVideo(ffprobePath, videoPath);
      videoStream = metadata.streams?.find((stream) => stream.codec_type === "video") || null;
      videoDuration = Number(videoStream?.duration || metadata.format?.duration || 0);
      const mp4 = Boolean(metadata.format?.format_name?.split(",").includes("mp4"));
      checks.push(check("MP4 is readable by FFprobe", mp4, metadata.format?.format_name || null));
      checks.push(check("Video stream exists", Boolean(videoStream)));
      checks.push(check("Duration is available", Number.isFinite(videoDuration) && videoDuration > 0, videoDuration));
      if (!mp4) failures.push("FFprobe did not identify an MP4 container.");
      if (!videoStream) failures.push("Video stream is missing.");
      if (!Number.isFinite(videoDuration) || videoDuration <= 0) failures.push("Video duration is missing or invalid.");

      if (videoStream && expectedWidth && expectedHeight) {
        const resolutionMatches = videoStream.width === expectedWidth && videoStream.height === expectedHeight;
        checks.push(check("Resolution matches the requested output", resolutionMatches,
          `${videoStream.width}x${videoStream.height}; expected ${expectedWidth}x${expectedHeight}`));
        if (!resolutionMatches) failures.push("Video resolution does not match the requested output.");
      }

      const frameRate = frameRateText(videoStream);
      const frameRateValue = parseFrameRate(frameRate);
      if (expectedFrameRate) {
        const matches = frameRateValue !== null && Math.abs(frameRateValue - expectedFrameRate) < 0.01;
        checks.push(check("Frame rate matches the requested output", matches, `${frameRate}; expected ${expectedFrameRate}`));
        if (!matches) failures.push("Video frame rate does not match the requested output.");
      } else {
        checks.push(check("Frame rate is available", frameRateValue !== null, frameRate));
        if (frameRateValue === null) failures.push("Video frame rate is missing or invalid.");
      }

      if (Number.isFinite(expectedDuration) && expectedDuration > 0) {
        const tolerance = Math.max(0.5, expectedDuration * 0.05);
        const matches = Math.abs(videoDuration - expectedDuration) <= tolerance;
        checks.push(check("Duration is within the documented tolerance", matches,
          `${videoDuration.toFixed(3)}s; expected ${expectedDuration}s ± ${tolerance.toFixed(3)}s`));
        if (!matches) failures.push("Video duration differs from the requested duration beyond tolerance.");
      }

      try {
        await decodeVideo(ffmpegPath, videoPath);
        checks.push(check("Entire video decodes with FFmpeg", true));
      } catch (error) {
        checks.push(check("Entire video decodes with FFmpeg", false, error.message));
        failures.push(`Video decode failed: ${error.message}`);
      }

      try {
        if (!Number.isInteger(sceneCount) || sceneCount < 1) throw new Error("Scene count must be a positive integer.");
        sampleFrameCount = await makeContactSheet(ffmpegPath, videoPath, contactSheetPath, videoDuration, sceneCount);
        checks.push(check("Contact sheet contains one frame per declared scene", sampleFrameCount === sceneCount,
          `${sampleFrameCount}/${sceneCount} frames sampled from the MP4`));
      } catch (error) {
        fs.rmSync(contactSheetPath, { force: true });
        checks.push(check("Contact sheet contains one frame per declared scene", false, error.message));
        failures.push(`Contact sheet generation failed: ${error.message}`);
      }

      audioReport = await inspectAudio(ffmpegPath, metadata, videoPath, videoDuration);
      if (audioReport.severity === "FAIL") failures.push(...audioReport.failures);
      if (audioReport.severity === "WARNING") {
        warnings.push(...(audioReport.warnings || []));
        if (audioReport.status === "NO_AUDIO_TRACK") warnings.push("NO_AUDIO_TRACK");
      }
      checks.push({
        name: "Audio stream and content",
        passed: audioReport.severity !== "FAIL",
        severity: audioReport.severity,
        details: audioReport.status
      });
    } catch (error) {
      failures.push(`FFprobe inspection failed: ${error.message}`);
      checks.push(check("MP4 is readable by FFprobe", false, error.message));
      audioReport = {
        status: "FAIL",
        severity: "FAIL",
        codec: null,
        durationSeconds: null,
        containerFormat: null,
        format: null,
        failures: [error.message]
      };
    }
  } else {
    audioReport = {
      status: "NO_AUDIO_TRACK",
      severity: "WARNING",
      codec: null,
      durationSeconds: null,
      containerFormat: null,
      format: null,
      note: "Audio could not be inspected because the video file is missing or empty."
    };
  }

  const characterReport = characterConsistency(options.character || null, sceneCount, sampleFrameCount);
  if (characterReport.severity === "FAIL") failures.push(...characterReport.failures);
  if (characterReport.severity === "WARNING") warnings.push(...characterReport.limitations);
  checks.push({
    name: "Character design parameter consistency",
    passed: characterReport.severity !== "FAIL",
    severity: characterReport.severity,
    details: characterReport.status
  });

  let subtitleReport = null;
  if (options.subtitlePath) {
    const subtitlePath = path.resolve(options.subtitlePath);
    subtitleReport = inspectSubtitle(subtitlePath, videoDuration);
    checks.push(check("Required subtitle file contains valid cues", subtitleReport.valid,
      `${path.basename(subtitlePath)}; ${subtitleReport.cueCount} cue(s)${subtitleReport.reason ? `; ${subtitleReport.reason}` : ""}`));
    if (!subtitleReport.valid) failures.push(`Subtitle QC failed: ${subtitleReport.reason}`);
  }

  const contactSheet = fs.existsSync(contactSheetPath) && fs.statSync(contactSheetPath).size > 0
    ? { status: "PASS", file: "contact-sheet.jpg", sampleFrameCount }
    : { status: "FAIL", file: null, sampleFrameCount: 0 };
  if (contactSheet.status === "FAIL" && !failures.some((item) => item.startsWith("Contact sheet"))) {
    failures.push("Contact sheet is missing or empty.");
  }

  const status = failures.length ? "FAIL" : warnings.length ? "WARNING" : "PASS";
  const visualReport = {
    status,
    videoFile,
    fileSizeBytes: Number(metadata?.format?.size) || null,
    resolution: videoStream ? { width: videoStream.width, height: videoStream.height } : null,
    frameRate: videoStream ? {
      value: frameRateText(videoStream),
      framesPerSecond: parseFrameRate(frameRateText(videoStream))
    } : null,
    durationSeconds: videoDuration || null,
    durationToleranceSeconds: Number.isFinite(expectedDuration) && expectedDuration > 0
      ? Math.max(0.5, expectedDuration * 0.05) : null,
    sceneCount: Number.isInteger(sceneCount) && sceneCount > 0 ? sceneCount : null,
    sceneCountSource: options.sceneCountSource || "production storyboard",
    sampleFrameCount,
    contactSheet,
    subtitle: subtitleReport,
    audio: {
      status: audioReport.status,
      severity: audioReport.severity,
      reportFile: "audio-report.json"
    },
    characterConsistency: characterReport,
    checks,
    warnings,
    failures,
    conclusion: status === "PASS"
      ? "All configured technical QC checks passed."
      : status === "WARNING"
        ? "The output passed required technical checks with disclosed limitations."
        : "One or more required technical QC checks failed."
  };

  fs.writeFileSync(path.join(outputDirectory, "audio-report.json"), `${JSON.stringify(audioReport, null, 2)}\n`);
  fs.writeFileSync(path.join(outputDirectory, "visual-qc-report.json"), `${JSON.stringify(visualReport, null, 2)}\n`);
  return { visualReport, audioReport, metadata };
}

module.exports = {
  characterConsistency,
  inspectAudio,
  inspectSubtitle,
  parseFrameRate,
  runVisualQc
};
