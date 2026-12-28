/** CI runs the browser checks in parts side by side (.github/workflows/clients.yml,
 * `npm run test:e2e:<part>`), and scripts/run-e2e.mjs finds the files of a part by itself:
 * a new browser check needs only its file. The runner's own behaviour is tested here with
 * tiny scripts and a short limit, not a browser. */
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { filesOf, OWN_PARTS, PARTS, runFiles, WEBKIT_FILES } from "../scripts/run-e2e.mjs";

const root = resolve(__dirname, "..");
const scripts = JSON.parse(readFileSync(resolve(root, "package.json"), "utf8")).scripts as Record<
  string,
  string
>;
const real = readdirSync(resolve(root, "tests/e2e"));

describe("the browser checks in parts", () => {
  it("run every browser check file in exactly one part", () => {
    const all = real.filter((name) => name.endsWith(".e2e.mjs")).sort();
    const run = PARTS.flatMap((part) => filesOf(part, real)).sort();
    expect(run).toEqual(all);
  });

  it("put a new file in rest without any other edit", () => {
    expect(filesOf("rest", [...real, "brand-new.e2e.mjs"])).toContain("brand-new.e2e.mjs");
    expect(filesOf("a11y", [...real, "brand-new.e2e.mjs"])).toEqual(OWN_PARTS.a11y);
  });

  it("start the slow ones first and ignore helpers that are not checks", () => {
    const names = [
      "zz.e2e.mjs",
      "crowding.e2e.mjs",
      "boot-guard.e2e.mjs",
      "server.mjs",
      "aa.e2e.mjs",
    ];
    expect(filesOf("slow", names)).toEqual(["boot-guard.e2e.mjs", "crowding.e2e.mjs"]);
    expect(filesOf("rest", names)).toEqual(["aa.e2e.mjs", "zz.e2e.mjs"]);
  });

  it("reject a part that does not exist", () => {
    expect(() => filesOf("nope", real)).toThrow(/unknown part/);
  });

  it("have npm scripts that call the runner for the parts the workflow runs", () => {
    for (const part of PARTS)
      expect(scripts[`test:e2e:${part}`]).toBe(`node scripts/run-e2e.mjs ${part}`);
    const workflow = readFileSync(resolve(root, "../.github/workflows/clients.yml"), "utf8");
    expect(workflow).toMatch(/part: \[a11y, league, slow, walks, rest\]/);
    expect(workflow).toContain("npm run test:e2e:espn");
  });

  it("are all still run by `npm run test:e2e`", () => {
    const command = scripts["test:e2e"] ?? "";
    for (const part of PARTS) expect(command).toContain(`npm run test:e2e:${part}`);
  });
});

function isRunning(pid: number): boolean {
  try {
    process.kill(pid, 0);
  } catch {
    return false;
  }
  try {
    return !/^\d+ \(.*\) Z/.test(readFileSync(`/proc/${pid}/stat`, "utf8"));
  } catch {
    return true;
  }
}

describe("the checks that also run in WebKit", () => {
  it("exist, and launch their browser through the shared helper so OTC_ENGINE decides", () => {
    expect(filesOf("webkit", real)).toEqual(WEBKIT_FILES);
    for (const file of WEBKIT_FILES) {
      const code = readFileSync(resolve(root, "tests/e2e", file), "utf8");
      expect(code, file).toContain("launchBrowser(");
      expect(code, file).not.toMatch(/chromium\.launch|webkit\.launch/);
    }
  });

  it("are all in rest too, so Chromium keeps running them", () => {
    for (const file of WEBKIT_FILES) expect(filesOf("rest", real)).toContain(file);
  });

  it("use no extension, which WebKit cannot load", () => {
    for (const file of WEBKIT_FILES) {
      const code = readFileSync(resolve(root, "tests/e2e", file), "utf8");
      expect(code, file).not.toMatch(/--load-extension|launchPersistentContext/);
    }
  });

  it("run with OTC_ENGINE=webkit from the command line and in the workflow", () => {
    expect(scripts["test:e2e:webkit"]).toBe("node scripts/run-e2e.mjs webkit");
    const workflow = readFileSync(resolve(root, "../.github/workflows/clients.yml"), "utf8");
    expect(workflow).toContain("npm run test:e2e:webkit");
    expect(workflow).toContain("install-browser.sh webkit");
  });
});

describe("the runner", () => {
  let dir = "";
  const logs: string[] = [];
  const log = (text: string) => void logs.push(text);
  beforeEach(() => {
    dir = mkdtempSync(join(tmpdir(), "e2e-runner-"));
    mkdirSync(join(dir, "e2e"));
    logs.length = 0;
  });
  afterEach(() => rmSync(dir, { recursive: true, force: true }));
  const add = (name: string, code: string) => writeFileSync(join(dir, "e2e", name), code);

  it("runs every file after one fails, names it, and reports it", async () => {
    add("a.e2e.mjs", "console.log('A ran');");
    add("b.e2e.mjs", "console.log('B ran'); process.exit(1);");
    add("c.e2e.mjs", "console.log('C ran');");
    const result = await runFiles(["a.e2e.mjs", "b.e2e.mjs", "c.e2e.mjs"], {
      dir: join(dir, "e2e"),
      log,
    });
    expect(result.failed).toEqual(["b.e2e.mjs"]);
    const text = logs.join("\n");
    expect(text).toContain("A ran");
    expect(text).toContain("C ran");
    expect(text).toMatch(/b\.e2e\.mjs: FAILED/);
  });

  it("fails when there are no files", async () => {
    const result = await runFiles([], { dir: join(dir, "e2e"), log });
    expect(result.failed).not.toEqual([]);
  });

  it.skipIf(process.platform === "win32")(
    "stops a file that never ends, with what it started",
    async () => {
      const marker = join(dir, "grandchild.pid");
      add(
        "hang.e2e.mjs",
        `import {spawn} from 'node:child_process'; import {writeFileSync} from 'node:fs';
       const c = spawn('sleep', ['300'], {stdio: 'ignore'}); writeFileSync(${JSON.stringify(marker)}, String(c.pid));
       setInterval(() => {}, 1000);`,
      );
      add("ok.e2e.mjs", "console.log('fine');");
      const result = await runFiles(["hang.e2e.mjs", "ok.e2e.mjs"], {
        dir: join(dir, "e2e"),
        limitMs: 1500,
        log,
      });
      expect(result.failed).toEqual(["hang.e2e.mjs"]);
      expect(logs.join("\n")).toMatch(/hang\.e2e\.mjs: TIMED OUT/);
      const pid = Number(readFileSync(marker, "utf8"));
      // No browser is left running: the process is gone, or only a zombie nobody has reaped yet.
      await new Promise((r) => setTimeout(r, 300));
      expect(isRunning(pid)).toBe(false);
    },
  );

  it("runs files at the same time, not one after another", async () => {
    for (const n of ["a", "b", "c"]) add(`${n}.e2e.mjs`, "setTimeout(() => {}, 700);");
    const result = await runFiles(["a.e2e.mjs", "b.e2e.mjs", "c.e2e.mjs"], {
      dir: join(dir, "e2e"),
      log,
    });
    expect(result.failed).toEqual([]);
    expect(result.seconds).toBeLessThan(1.8);
  });

  it("gives each file the environment it was asked for", async () => {
    add("e.e2e.mjs", "console.log('engine=' + process.env.OTC_ENGINE);");
    await runFiles(["e.e2e.mjs"], {
      dir: join(dir, "e2e"),
      log,
      env: { ...process.env, OTC_ENGINE: "webkit" },
    });
    expect(logs.join("\n")).toContain("engine=webkit");
  });

  it("exits 1 from the command line when no file matches", () => {
    const run = spawnSync("node", [resolve(root, "scripts/run-e2e.mjs"), "nope"], {
      encoding: "utf8",
    });
    expect(run.status).not.toBe(0);
  });
});
