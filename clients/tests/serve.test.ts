// @vitest-environment node
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { serve } from "./e2e/audit.mjs";

// On Windows `normalize` turns every / of a URL into \. Stand in for that here.
vi.mock("node:path", async (original) => {
  const path = await original<typeof import("node:path")>();
  const mocked = { ...path, normalize: path.win32.normalize };
  return { ...mocked, default: mocked };
});

let folder: string;
let server: Awaited<ReturnType<typeof serve>>;

beforeAll(async () => {
  folder = mkdtempSync(join(tmpdir(), "serve-"));
  mkdirSync(join(folder, "league"));
  writeFileSync(join(folder, "index.html"), "home");
  writeFileSync(join(folder, "league", "index.html"), "league");
  server = await serve(folder);
});

afterAll(() => {
  server.close();
  rmSync(folder, { recursive: true, force: true });
});

describe("the checks' own server", () => {
  it("answers a folder with its own page, on Windows too", async () => {
    const { port } = server.address() as AddressInfo;
    const get = async (path: string) => (await fetch(`http://127.0.0.1:${port}${path}`)).text();
    expect(await get("/league/")).toBe("league");
    expect(await get("/nothing/here")).toBe("home");
  });
});
