/** CI runs the browser checks in parts side by side (.github/workflows/clients.yml,
 * `npm run test:e2e:<part>`), and scripts/run-e2e.mjs finds the files of a part by itself:
 * a new browser check needs only its file. The runner's own behaviour is tested here with
 * tiny scripts and a short limit, not a browser. */
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { CAREFUL, filesOf, OWN_PARTS, PARTS, runFiles, WEBKIT_FILES } from "../scripts/run-e2e.mjs";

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
      "espn-league-note.e2e.mjs",
      "boot-guard.e2e.mjs",
      "server.mjs",
      "aa.e2e.mjs",
    ];
    expect(filesOf("slow", names)).toEqual(["boot-guard.e2e.mjs", "espn-league-note.e2e.mjs"]);
    expect(filesOf("rest", names)).toEqual(["aa.e2e.mjs", "zz.e2e.mjs"]);
  });

  it("reject a part that does not exist", () => {
    expect(() => filesOf("nope", real)).toThrow(/unknown part/);
  });

  it("have npm scripts that call the runner for the parts the workflow runs", () => {
    for (const part of PARTS)
      expect(scripts[`test:e2e:${part}`]).toBe(`node scripts/run-e2e.mjs ${part}`);
    const workflow = readFileSync(resolve(root, "../.github/workflows/clients.yml"), "utf8");
    expect(workflow).toMatch(
      /part: \[a11y, light, keys, league, league2, slow, walks, text, boards, rest2, rest\]/,
    );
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

  /** Each file notes how many ran beside it, then stays a while. */
  const beside = (name: string) => {
    const marks = join(dir, "marks");
    mkdirSync(marks, { recursive: true });
    add(
      name,
      `import {readdirSync, rmSync, writeFileSync} from 'node:fs';
       const mine = ${JSON.stringify(marks)} + '/' + ${JSON.stringify(name)};
       writeFileSync(mine, '');
       setTimeout(() => { console.log('${name} beside=' + readdirSync(${JSON.stringify(marks)}).length);
       rmSync(mine); }, 400);`,
    );
  };

  it("runs the careful files after the others, at most two at a time", async () => {
    const names = ["a", "b", "c", "d", "e", "f", "g"].map((n) => `${n}.e2e.mjs`);
    names.forEach(beside);
    const careful = Object.fromEntries(names.slice(0, 3).map((n) => [n, "timed"]));
    const result = await runFiles(names, { dir: join(dir, "e2e"), log, careful });
    expect(result.failed).toEqual([]);
    const ran = logs.join("\n").matchAll(/(\w)\.e2e\.mjs beside=(\d)/g);
    const seen = [...ran].map((m) => ({ file: m[1] ?? "", with: Number(m[2]) }));
    expect(seen.map((s) => s.file).sort()).toEqual(["a", "b", "c", "d", "e", "f", "g"]);
    expect(
      seen
        .slice(0, 4)
        .map((s) => s.file)
        .sort(),
    ).toEqual(["d", "e", "f", "g"]);
    for (const s of seen.slice(4)) expect(s.with).toBeLessThanOrEqual(2);
  });

  it("says each file's time at the end, slowest first", async () => {
    add("quick.e2e.mjs", "");
    add("slow.e2e.mjs", "setTimeout(() => {}, 600);");
    await runFiles(["quick.e2e.mjs", "slow.e2e.mjs"], { dir: join(dir, "e2e"), log });
    expect(logs.at(-1)).toMatch(/slowest first:\n.* slow\.e2e\.mjs\n.* quick\.e2e\.mjs/);
  });

  it("is careful only with files that exist", () => {
    for (const file of Object.keys(CAREFUL)) expect(real).toContain(file);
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
