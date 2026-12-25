/** The guards are where they should be: a League tab and a panel tab break on their own. */
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { describe, expect, it } from "vitest";

describe("every page of the site", () => {
  it("is drawn inside the guard", () => {
    const mains = readdirSync("src")
      .map((folder) => `src/${folder}/main.tsx`)
      .filter((file) => existsSync(file) && !/src\/(demo|dashboard)\//.test(file));
    expect(mains.length).toBeGreaterThan(10);
    for (const file of [...mains, "src/dashboard/boot-app.tsx", "src/dashboard/front/open.tsx"]) {
      expect(readFileSync(file, "utf8"), file).toMatch(/mountPage\(|guarded\(/);
    }
  });
});
