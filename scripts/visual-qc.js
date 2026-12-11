const fs = require("node:fs");
const path = require("node:path");
const { runVisualQc } = require("../src/visual-qc");

function parseArguments(argv) {
  const options = {};
  for (let index = 0; index < argv.length; index += 2) {
    const key = argv[index];
    const value = argv[index + 1];
    if (!key?.startsWith("--") || value === undefined || value.startsWith("--")) {
      throw new Error(`Expected --option value, received ${key || "end of arguments"}.`);
    }
    const name = key.slice(2);
    if (!["video", "output-directory", "scene-count", "expected-duration", "expected-width",
      "expected-height", "expected-frame-rate", "subtitle", "character-storyboard"].includes(name)) {
      throw new Error(`Unknown option: ${key}`);
    }
    options[name] = value;
  }
  if (!options.video) throw new Error("--video is required.");
  return options;
}

async function main() {
  const args = parseArguments(process.argv.slice(2));
  const storyboardPath = args["character-storyboard"] ? path.resolve(args["character-storyboard"]) : null;
  const storyboard = storyboardPath ? JSON.parse(fs.readFileSync(storyboardPath, "utf8")) : null;
  const sceneCount = Number(args["scene-count"] || storyboard?.scene_count || storyboard?.scenes?.length || 1);
  const expectedDuration = Number(args["expected-duration"] ||
    (storyboard?.scene_seconds ? storyboard.scene_seconds * sceneCount : NaN));
  const character = storyboard?.character ? {
    designParameters: storyboard.character.design_parameters,
    sceneDesignParameters: storyboard.scenes?.map((scene) => scene.character_design_parameters) || []
  } : null;
  const { visualReport } = await runVisualQc({
    videoPath: args.video,
    outputDirectory: args["output-directory"],
    sceneCount,
    sceneCountSource: storyboardPath ? path.basename(storyboardPath) : "workflow input",
    expectedDurationSeconds: expectedDuration,
    expectedWidth: args["expected-width"] === undefined ? null : Number(args["expected-width"]),
    expectedHeight: args["expected-height"] === undefined ? null : Number(args["expected-height"]),
    expectedFrameRate: args["expected-frame-rate"] === undefined ? null : Number(args["expected-frame-rate"]),
    subtitlePath: args.subtitle,
    character
  });
  const outputDirectory = path.resolve(args["output-directory"] || path.dirname(path.resolve(args.video)));
  const qualityReportPath = path.join(outputDirectory, "quality-report.json");
  if (fs.existsSync(qualityReportPath)) {
    const qualityReport = JSON.parse(fs.readFileSync(qualityReportPath, "utf8"));
    qualityReport.technicalStatus = qualityReport.status;
    qualityReport.status = visualReport.status;
    qualityReport.warnings = visualReport.warnings;
    qualityReport.failures = visualReport.failures;
    fs.writeFileSync(qualityReportPath, `${JSON.stringify(qualityReport, null, 2)}\n`);
  }
  console.log(JSON.stringify(visualReport, null, 2));
  if (visualReport.status === "FAIL") process.exitCode = 1;
}

main().catch((error) => {
  console.error(`Visual QC failed to run: ${error.message}`);
  process.exitCode = 1;
});
