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

test("makeZip records correct offsets and contents for multiple entries", () => {
  const zip = makeZip([
    { name: "first.txt", data: Buffer.from("first file") },
    { name: "second.txt", data: Buffer.from("second file") }
  ]);
  const endOffset = zip.length - 22;
  assert.equal(zip.readUInt16LE(endOffset + 8), 2);
  const centralOffset = zip.readUInt32LE(endOffset + 16);
  let cursor = centralOffset;
  const files = [];

  for (let i = 0; i < 2; i++) {
    assert.equal(zip.readUInt32LE(cursor), 0x02014b50);
    const nameLength = zip.readUInt16LE(cursor + 28);
    const extraLength = zip.readUInt16LE(cursor + 30);
    const commentLength = zip.readUInt16LE(cursor + 32);
    const name = zip.subarray(cursor + 46, cursor + 46 + nameLength).toString();
    const localOffset = zip.readUInt32LE(cursor + 42);
    assert.equal(zip.readUInt32LE(localOffset), 0x04034b50);
    const localNameLength = zip.readUInt16LE(localOffset + 26);
    const compressedLength = zip.readUInt32LE(localOffset + 18);
    const dataStart = localOffset + 30 + localNameLength;
    files.push({
      name,
      data: zlib.inflateRawSync(zip.subarray(dataStart, dataStart + compressedLength)).toString()
    });
    cursor += 46 + nameLength + extraLength + commentLength;
  }

  assert.deepEqual(files, [
    { name: "first.txt", data: "first file" },
    { name: "second.txt", data: "second file" }
  ]);
  assert.equal(cursor, endOffset);
});
