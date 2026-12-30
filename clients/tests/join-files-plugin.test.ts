/** The build step that joins the small files pages share. */
import { describe, expect, it } from "vitest";

import { FILE_COST, LENT, gain, joinFilesPlugin, plan } from "../scripts/join-files-plugin.mjs";

type Code = Record<string, { uses?: string[]; later?: string[]; size?: number }>;

/** The shared files of a site whose pages are the capital letters. */
function files(code: Code): string[] {
  const later = Object.entries(code).flatMap(([from, one]) =>
    (one.later ?? []).map((to) => ({ from, to })),
  );
  const pages = Object.keys(code).filter((id) => /^[A-Z]/.test(id));
  return plan(
    [...pages, ...new Set(later.map((one) => one.to))],
    (id) => code[id]?.uses ?? [],
    (id) => code[id]?.size ?? 100,
    (id) => later.filter((one) => one.to === id).map((one) => one.from),
  )
    .map((ids) => ids.sort().join(" "))
    .sort();
}

describe("which shared files are joined", () => {
  it("joins small files that nearly the same pages use", () => {
    expect(
      files({ A: { uses: ["x", "y"] }, B: { uses: ["x", "y"] }, C: { uses: ["x"] }, x: {}, y: {} }),
    ).toEqual(["x y"]);
  });

  it("leaves a big one alone that a page would load for nothing", () => {
    const big = { size: 2 * FILE_COST + 1 };
    expect(
      files({
        A: { uses: ["x", "y"] },
        B: { uses: ["x", "y"] },
        C: { uses: ["x"] },
        x: {},
        y: big,
      }),
    ).toEqual(["x", "y"]);
  });

  it("never joins what no page loads together", () => {
    expect(
      files({
        A: { uses: ["x"] },
        B: { uses: ["x"] },
        C: { uses: ["y"] },
        D: { uses: ["y"] },
        x: {},
        y: {},
      }),
    ).toEqual(["x", "y"]);
  });

  it("does not make one page pay for the others", () => {
    // Fifty pages would save a file; Z would load more than it is lent.
    const pages = Object.fromEntries(
      Array.from({ length: 50 }, (_, n) => [`P${n}`, { uses: ["x", "y"] }]),
    );
    const site = { ...pages, Z: { uses: ["x"] }, x: {} };
    expect(files({ ...site, y: { size: LENT } })).toEqual(["x y"]);
    expect(files({ ...site, y: { size: LENT + 1 } })).toEqual(["x", "y"]);
  });

  it("leaves two that would wait for each other apart", () => {
    // x needs the piece "later", which needs y: joined, x and y would need themselves.
    expect(
      files({
        A: { uses: ["x"], later: ["later"] },
        B: { uses: ["x"] },
        C: { uses: ["y"], later: ["later"] },
        D: { uses: ["x", "y"] },
        x: { uses: ["later"] },
        later: { uses: ["y"] },
        y: {},
      }),
    ).toEqual(["x", "y"]);
  });

  it("counts nothing for code the page has when it asks for a piece", () => {
    // "sheet" opens only over A, which has x: joining x and y costs it nothing.
    const y = { size: LENT };
    const both = { uses: ["x", "y"] };
    const site: Code = { A: { ...both, later: ["sheet"] }, B: both, x: {}, y };
    expect(files({ ...site, sheet: { uses: ["x"] } })).toEqual(["x y"]);
  });

  it("counts what the joined file loads in turn", () => {
    // C would load y with x, and the long z that y needs.
    const both = { uses: ["x", "y"] };
    const site: Code = { A: both, B: both, C: { uses: ["x"] }, D: { uses: ["z"] }, x: {} };
    const y = { uses: ["z"] };
    expect(files({ ...site, y, z: {} })).toEqual(["x y z"]);
    expect(files({ ...site, y, z: { size: LENT } })).toContain("x");
  });

  it("takes the bar's pages for more than one", () => {
    const [a, b] = [
      { size: 0, users: 0b011n, has: 0n, uses: new Set<never>() },
      { size: FILE_COST, users: 0b101n, has: 0n, uses: new Set<never>() },
    ] as const;
    expect(gain(a, b)).toBe(0);
    expect(gain(a, b, 0b001n)).toBe(FILE_COST);
    expect(gain(a, b, 0b010n)).toBe(-FILE_COST);
  });
});

describe("the plugin", () => {
  const USES: Record<string, string[]> = {
    "/A.ts": ["/x.ts", "/long.ts"],
    "/B.ts": ["/x.ts", "/long.ts"],
    "/C.ts": ["/x.ts"],
    "/x.ts": [],
    "/long.ts": [],
  };
  const graph = {
    getModuleIds: () => Object.keys(USES),
    getModuleInfo: (id: string) => ({
      id,
      code: id === "/long.ts" ? "let abc = 1;" : "/* a note left out of the count */ 1",
      importedIds: USES[id],
      dynamicImporters: [],
      isEntry: /[A-Z]/.test(id),
    }),
  };
  type Hooks = {
    outputOptions: (options: object) => {
      format: string;
      codeSplitting: { groups: { name: (id: string) => string | null }[] };
    } | null;
    buildEnd: (this: typeof graph) => void;
  };

  it("names the file of each shared module after its longest, and leaves pages alone", () => {
    const plugin = joinFilesPlugin(true) as unknown as Hooks;
    const options = plugin.outputOptions({ format: "es" });
    plugin.buildEnd.call(graph);
    expect(options?.format).toBe("es");
    const name = options?.codeSplitting.groups[0]?.name;
    expect(Object.keys(USES).map((id) => name?.(id))).toEqual([
      null,
      null,
      null,
      "shared-long",
      "shared-long",
    ]);
  });

  it("does nothing when it is off", () => {
    const plugin = joinFilesPlugin(false) as unknown as Hooks;
    expect(plugin.outputOptions({ format: "es" })).toBeNull();
    expect(() => plugin.buildEnd.call(graph)).not.toThrow();
  });
});
