/** Other pages take what they share with the keeper page from `keepers/ask.ts`, not from
 * `keepers/load.ts`: one import of the latter puts the whole keeper page's talk with the
 * server back into that page's first download (about 2 KB of gzip on 15 pages). */
import { describe, expect, it } from "vitest";

const SOURCES = import.meta.glob<string>(["../src/**/*.{ts,tsx}", "!../src/keepers/*"], {
  query: "?raw",
  import: "default",
  eager: true,
});

describe("the keeper page's code", () => {
  it("is imported for its values by no other page", () => {
    const takers = Object.entries(SOURCES)
      .filter(([, text]) =>
        /^(import|export)\s+(?!type\b)[^;]*?from "(\.\.\/)+keepers\/load";/m.test(text),
      )
      .map(([path]) => path);
    expect(takers).toEqual([]);
    expect(Object.keys(SOURCES).length).toBeGreaterThan(300);
  });
});
