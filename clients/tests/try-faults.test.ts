// @vitest-environment node
import { spawn, spawnSync } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { faultsIn, testsOf } from "../scripts/try-faults.mjs";

const root = fileURLToPath(new URL("..", import.meta.url));
const script = resolve(root, "scripts/try-faults.mjs");
const git = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"];
// Starts a whole vitest several times over.
const LONG = 90_000;

const CALC = `export const adult = (age: number): boolean => age >= 18;

export const double = (n: number): number => n + n;
`;
// The first test would notice any fault in adult(); the second says nothing about double().
const TESTS = `import { expect, it } from "vitest";
import { adult, double } from "../src/calc";

it("adult", () => expect(adult(18) && !adult(17)).toBe(true));
it("double", () => expect(double(0)).toBe(0));
`;

describe("the fault-finding script", () => {
  let dir = "";
  let project = "";
  let temp = "";
  const put = (name: string, text: string) => writeFileSync(join(project, name), text);
  beforeEach(() => {
    dir = realpathSync(mkdtempSync(join(tmpdir(), "try-faults-test-")));
    project = join(dir, "repo", "clients");
    temp = join(dir, "temp");
    for (const folder of [join(project, "src"), join(project, "tests"), temp])
      mkdirSync(folder, { recursive: true });
    put("package.json", '{"type": "module"}');
    put("src/calc.ts", CALC);
    put("tests/calc.test.ts", TESTS);
    symlinkSync(join(root, "node_modules"), join(project, "node_modules"), "junction");
  });
  afterEach(() => rmSync(dir, { recursive: true, force: true }));

  /** Every file of the made-up project, with what is in it. */
  const files = () =>
    ["src", "tests"].flatMap((folder) =>
      readdirSync(join(project, folder)).map((name) => [
        name,
        readFileSync(join(project, folder, name), "utf8"),
      ]),
    );
  const env = () => ({ ...process.env, TMPDIR: temp, TEMP: temp, TMP: temp });
  const run = (...args: string[]) =>
    spawnSync(process.execPath, [script, join(project, "src/calc.ts"), ...args], {
      encoding: "utf8",
      env: env(),
      timeout: LONG,
    });

  it(
    "finds exactly the weak test and leaves the checkout as it was",
    () => {
      const before = files();
      const done = run();
      expect(done.stderr).toBe("");
      const [progress, report] = done.stdout.split("faults were not noticed.");
      expect(progress).toMatch(/1 of 3 $/);
      expect(report).toContain("src/calc.ts:3\n  before: n + n\n  after:  (n - n)");
      expect(report?.match(/before:/g)).toHaveLength(1);
      expect(files()).toEqual(before);
      expect(readdirSync(temp)).toEqual([]);
    },
    LONG,
  );

  it(
    "tries only the lines the branch changed",
    () => {
      const steps = [
        ["init", "-qb", "main"],
        ["add", "src", "tests", "package.json"],
      ];
      steps.push(["commit", "-qm", "start"], ["checkout", "-qb", "work"]);
      for (const step of steps)
        expect(spawnSync("git", [...git, ...step], { cwd: project }).status).toBe(0);
      put("src/calc.ts", `${CALC}\nexport const SPARE = 7;\n`);
      const done = run("--changed");
      expect(done.stdout).toContain("1 of 1 faults were not noticed.");
      expect(done.stdout).toContain("before: 7\n  after:  8");
    },
    LONG,
  );

  it(
    "stops when the tests fail without any fault",
    () => {
      put("tests/calc.test.ts", `${TESTS}it("no", () => expect(1).toBe(2));\n`);
      const done = run();
      expect(done.status).toBe(2);
      expect(done.stderr).toContain("fail without any fault");
    },
    LONG,
  );

  it.skipIf(process.platform === "win32")(
    "leaves nothing behind when interrupted",
    async () => {
      const mark = join(dir, "pid");
      put(
        "tests/calc.test.ts",
        `import { writeFileSync } from "node:fs";
                 import { it } from "vitest";
                 import "../src/calc";
                 it("slow", async () => {
                     writeFileSync(${JSON.stringify(mark)}, String(process.pid));
                     await new Promise((done) => setTimeout(done, 60_000));
                 }, 60_000);`,
      );
      const before = files();
      const child = spawn(process.execPath, [script, join(project, "src/calc.ts")], {
        env: env(),
        stdio: "ignore",
      });
      const ended = new Promise((done) => child.on("close", done));
      try {
        const until = Date.now() + 30_000;
        while (!(existsSync(mark) && readFileSync(mark, "utf8")))
          await new Promise((done) => setTimeout(done, 50));
        expect(Date.now()).toBeLessThan(until);
        child.kill("SIGINT");
        expect(await ended).toBe(130);
      } finally {
        child.kill("SIGKILL");
      }
      await new Promise((done) => setTimeout(done, 500));
      const pid = Number(readFileSync(mark, "utf8"));
      expect(isRunning(pid)).toBe(false);
      expect(readdirSync(temp)).toEqual([]);
      expect(files()).toEqual(before);
    },
    LONG,
  );
});

/** Gone, or only a zombie nobody has reaped yet. */
function isRunning(pid: number): boolean {
  try {
    return !/^State:\s+Z/m.test(readFileSync(`/proc/${pid}/status`, "utf8"));
  } catch {
    return false;
  }
}

describe("what it tries", () => {
  it("each kind of fault", () => {
    const source = "a < b;\nc === d;\ne && f;\n!g;\nh - i;\nj + 1;\ntrue;\n";
    expect(faultsIn(source).map((f) => f.after)).toEqual([
      "(a <= b)",
      "(c !== d)",
      "(e || f)",
      "(g)",
      "(h + i)",
      "(j - 1)",
      "2",
      "false",
    ]);
  });

  it("leaves types, imports, styles, log calls, words and ?? alone", () => {
    const source = `import x from "y";
            type A = 1 | true;
            const b: Array<2> = c ?? d?.e;
            console.log(f + 1, !g);
            const h = "a" + i + "b";
            const j = <p style={{ margin: 4 }}>{k}</p>;`;
    expect(faultsIn(source)).toEqual([]);
  });

  it("finds the tests that import a file", () => {
    const found = testsOf(join(root, "src/dashboard/next-drafts.ts"), resolve(root));
    expect(found).toContain("tests/draft-night.test.tsx");
  });
});
