/** The extension's zip for installing by hand (scripts/package-extension.mjs). */
import { describe, expect, it } from "vitest";

import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { crc32, inflateRawSync } from "node:zlib";

import { installSteps } from "../scripts/install-steps.mjs";
import { outFolder } from "../scripts/out-folder.mjs";
import { zip } from "../scripts/zip.mjs";

/** Read a zip back through its central directory, checking every entry's CRC. */
function unzip(bytes: Buffer): Map<string, Buffer> {
  const end = bytes.length - 22;
  expect(bytes.readUInt32LE(end)).toBe(0x06054b50);
  const count = bytes.readUInt16LE(end + 10);
  let at = bytes.readUInt32LE(end + 16);
  const out = new Map<string, Buffer>();
  for (let i = 0; i < count; i += 1) {
    expect(bytes.readUInt32LE(at)).toBe(0x02014b50);
    const method = bytes.readUInt16LE(at + 10);
    const crc = bytes.readUInt32LE(at + 16);
    const packedSize = bytes.readUInt32LE(at + 20);
    const nameLength = bytes.readUInt16LE(at + 28);
    const local = bytes.readUInt32LE(at + 42);
    const name = bytes.subarray(at + 46, at + 46 + nameLength).toString("utf8");
    expect(bytes.readUInt32LE(local)).toBe(0x04034b50);
    const start = local + 30 + bytes.readUInt16LE(local + 26) + bytes.readUInt16LE(local + 28);
    const body = bytes.subarray(start, start + packedSize);
    const data = method === 8 ? inflateRawSync(body) : Buffer.from(body);
    expect(crc32(data)).toBe(crc);
    out.set(name, data);
    at += 46 + nameLength;
  }
  return out;
}

describe("the zip writer", () => {
  const files = new Map<string, Uint8Array>([
    ["b/manifest.json", Buffer.from(JSON.stringify({ a: "x".repeat(500) }))],
    ["a.txt", Buffer.from("tiny")],
    ["b/émoji ⏱.js", Buffer.from("console.log(1);\n".repeat(50))],
    ["empty", new Uint8Array()],
  ]);

  it("writes what it was given, in name order, readable back", () => {
    const back = unzip(zip(files));
    expect([...back.keys()]).toEqual(["a.txt", "b/manifest.json", "b/émoji ⏱.js", "empty"]);
    for (const [name, data] of files) expect(back.get(name)?.equals(Buffer.from(data))).toBe(true);
  });

  it("makes the same bytes from the same files, whatever their order", () => {
    const reversed = new Map([...files].reverse());
    expect(zip(reversed).equals(zip(files))).toBe(true);
  });

  it("compresses what shrinks and stores what doesn't", () => {
    const bytes = zip(files);
    expect(bytes.length).toBeLessThan(500 + 800);
    const random = Buffer.from(Array.from({ length: 64 }, (_, i) => (i * 97 + 13) % 256));
    expect(
      unzip(zip(new Map([["r", random]])))
        .get("r")
        ?.equals(random),
    ).toBe(true);
  });

  it.each(["", "/abs", "../up", "a/../b", "a//b", "a\\b", "./a", "a/"])(
    "refuses the name %j",
    (name) => {
      expect(() => zip(new Map([[name, Buffer.from("x")]]))).toThrow(/plain relative name/);
    },
  );
});

describe("the install steps", () => {
  const text = installSteps("1.2.3", "OnTheClock-1.2.3");

  it("name the version and the folder to load, in Windows line endings", () => {
    expect(text).toContain("OnTheClock 1.2.3");
    expect(text).toContain('choose the "OnTheClock-1.2.3" folder');
    expect(text.replace(/\r\n/g, "")).not.toContain("\n");
  });

  it("walk through loading, signing in and the setup check", () => {
    const flat = text.replace(/\r\n\s*/g, " ");
    for (const step of [
      "chrome://extensions",
      "Developer mode",
      "Load unpacked",
      "Check my setup",
      "/app/guide/",
      "/app/privacy/",
      "/app/terms/",
      "/app/account/",
      "Remove",
    ])
      expect(flat).toContain(step);
  });
});

describe("the version", () => {
  it("is the same in the manifest and package.json (the zip's name uses it)", () => {
    const read = (path: string): { version: string } =>
      JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8")) as { version: string };
    expect(read("../src/extension/manifest.json").version).toBe(read("../package.json").version);
  });
});

describe("where the extension is built", () => {
  const root = resolve("/repo/clients");
  const dist = join(root, "dist");

  it("is dist/extension unless told otherwise", () => {
    expect(outFolder(root, ["--store"])).toBe(join(dist, "extension"));
  });

  it("may be any folder strictly inside dist/", () => {
    expect(outFolder(root, ["--store", "--out", "dist/package/extension"])).toBe(
      join(dist, "package", "extension"),
    );
    expect(outFolder(root, ["--out", join(dist, "x")])).toBe(join(dist, "x"));
  });

  it.each([
    ".",
    "..",
    "dist",
    "dist/",
    "dist/..",
    "dist/../src",
    "/",
    "/tmp/x",
    "src",
    "../dist/x",
  ])("refuses %j, which would delete something outside dist/", (given) => {
    expect(() => outFolder(root, ["--out", given])).toThrow(/inside/);
  });

  it("refuses --out without a folder", () => {
    expect(() => outFolder(root, ["--out"])).toThrow(/needs a folder/);
    expect(() => outFolder(root, ["--out", "--store"])).toThrow(/needs a folder/);
  });
});

describe("the panel's diagnostics name the build", () => {
  it.each(["content.ts", "espn-content.ts"])("%s passes the manifest's version", (file) => {
    const source = readFileSync(resolve("src/extension", file), "utf8");
    expect(source).toContain("build: chrome.runtime.getManifest().version");
  });
});
