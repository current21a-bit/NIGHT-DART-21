const fs = require("node:fs");
const path = require("node:path");
const { buildCharacterTimeline } = require("../src/animation-timeline");

function main() {
  const storyboardPath = path.resolve(process.argv[2] || "");
  if (!process.argv[2]) throw new Error("Usage: node scripts/character-timeline.js <storyboard.json>");

  const storyboard = JSON.parse(fs.readFileSync(storyboardPath, "utf8"));
  const timeline = buildCharacterTimeline(storyboard.scene_count, storyboard.scene_seconds, 0.5, 12);
  storyboard.transition_seconds = timeline.transition_seconds;
  storyboard.expected_duration_seconds = timeline.expected_duration_seconds;
  storyboard.timeline = timeline;
  fs.writeFileSync(storyboardPath, `${JSON.stringify(storyboard, null, 2)}\n`);
  console.log(JSON.stringify(timeline, null, 2));
}

try {
  main();
} catch (error) {
  console.error(`Character timeline preparation failed: ${error.message}`);
  process.exitCode = 1;
}
