/** CI runs the browser checks in three parts side by side (.github/workflows/clients.yml,
 * `npm run test:e2e:<part>`). A new browser check that no part runs would never run. */
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

const root = resolve(__dirname, "..");
const scripts = JSON.parse(readFileSync(resolve(root, "package.json"), "utf8")).scripts as Record<
  string,
  string
>;
const PARTS = ["a11y", "league", "rest"];

function filesOf(command: string): string[] {
  return [...command.matchAll(/tests\/e2e\/([\w-]+\.e2e\.mjs)/g)].map((match) => match[1] ?? "");
}

describe("the browser checks in parts", () => {
  it("run every browser check file in exactly one part", () => {
    const all = readdirSync(resolve(root, "tests/e2e"))
      .filter((name) => name.endsWith(".e2e.mjs"))
      .sort();
    const run = PARTS.flatMap((part) => filesOf(scripts[`test:e2e:${part}`] ?? "")).sort();
    expect(run).toEqual(all);
  });

  it("are all still run by `npm run test:e2e`", () => {
    const command = scripts["test:e2e"] ?? "";
    for (const part of PARTS) expect(command).toContain(`npm run test:e2e:${part}`);
  });
});
