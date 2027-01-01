// @vitest-environment node
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it } from "vitest";

import { clipOwnsPanel } from "../scripts/front-images.mjs";

it("leaves the panel picture alone while the front page has a clip", () => {
  const folder = mkdtempSync(join(tmpdir(), "front-images-"));
  try {
    expect(clipOwnsPanel(folder)).toBe(false);
    writeFileSync(join(folder, "front-draft.mp4"), "");
    expect(clipOwnsPanel(folder)).toBe(true);
  } finally {
    rmSync(folder, { recursive: true });
  }
});
