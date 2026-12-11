function buildCharacterTimeline(sceneCount, sceneSeconds, transitionSeconds = 0.5, frameRate = 12) {
  if (!Number.isInteger(sceneCount) || sceneCount < 2) {
    throw new Error("Character animation requires at least two scenes.");
  }
  if (!Number.isFinite(sceneSeconds) || sceneSeconds <= 0 ||
      !Number.isFinite(transitionSeconds) || transitionSeconds <= 0 ||
      transitionSeconds >= sceneSeconds || !Number.isInteger(frameRate) || frameRate < 1) {
    throw new Error("Scene and transition durations are invalid.");
  }

  const sceneStartSeconds = Array.from(
    { length: sceneCount },
    (_, index) => Number((index * (sceneSeconds - transitionSeconds)).toFixed(3))
  );
  const expectedDurationSeconds = Number(
    (sceneCount * sceneSeconds - (sceneCount - 1) * transitionSeconds).toFixed(3)
  );
  const subtitleCues = sceneStartSeconds.map((start, index) => ({
    scene: index + 1,
    start_seconds: Number((index === 0 ? 0 : start + transitionSeconds / 2).toFixed(3)),
    end_seconds: Number((index === sceneCount - 1
      ? expectedDurationSeconds
      : sceneStartSeconds[index + 1] + transitionSeconds / 2).toFixed(3))
  }));
  const filterParts = Array.from({ length: sceneCount }, (_, index) =>
    `[${index}:v]settb=AVTB,setpts=PTS-STARTPTS,fps=${frameRate}[s${index}]`
  );
  let previous = "s0";
  for (let index = 1; index < sceneCount; index++) {
    const output = `x${index}`;
    const offset = sceneStartSeconds[index].toFixed(3);
    filterParts.push(
      `[${previous}][s${index}]xfade=transition=fade:duration=${transitionSeconds.toFixed(3)}:offset=${offset}[${output}]`
    );
    previous = output;
  }

  return {
    transition_seconds: transitionSeconds,
    scene_start_seconds: sceneStartSeconds,
    transition_offsets_seconds: sceneStartSeconds.slice(1),
    expected_duration_seconds: expectedDurationSeconds,
    subtitle_cues: subtitleCues,
    filter_complex: filterParts.join(";"),
    output_label: previous
  };
}

module.exports = { buildCharacterTimeline };
