const test = require("node:test");
const assert = require("node:assert/strict");
const zlib = require("node:zlib");
const { makeZip } = require("../src/zip");

test("makeZip creates a readable archive with named, deflated entries", () => {
  const zip = makeZip([{ name: "report.txt", data: Buffer.from("production report") }]);
  assert.equal(zip.readUInt32LE(0), 0x04034b50);
  const nameLength = zip.readUInt16LE(26);
  const compressedLength = zip.readUInt32LE(18);
  assert.equal(zip.subarray(30, 30 + nameLength).toString(), "report.txt");
  const data = zlib.inflateRawSync(zip.subarray(30 + nameLength, 30 + nameLength + compressedLength));
  assert.equal(data.toString(), "production report");
  assert.equal(zip.readUInt32LE(zip.length - 22), 0x06054b50);
});
