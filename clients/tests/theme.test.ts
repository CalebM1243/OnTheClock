import { describe, expect, it } from "vitest";

import { applyChoice, parseChoice, readChoice, saveChoice, THEME_KEY } from "../src/site/theme";

function addThemeColorTags(): void {
  document.head.replaceChildren();
  for (const [color, scheme] of [
    ["#1a1210", "dark"],
    ["#f5efe3", "light"],
  ] as const) {
    const meta = document.createElement("meta");
    meta.name = "theme-color";
    meta.content = color;
    meta.setAttribute("media", `(prefers-color-scheme: ${scheme})`);
    document.head.append(meta);
  }
}

function memory(initial: Record<string, string> = {}, broken = false) {
  const data = new Map(Object.entries(initial));
  return {
    data,
    getItem: (k: string) => {
      if (broken) throw new Error("blocked");
      return data.get(k) ?? null;
    },
    setItem: (k: string, v: string) => {
      if (broken) throw new Error("blocked");
      data.set(k, v);
    },
    removeItem: (k: string) => {
      if (broken) throw new Error("blocked");
      data.delete(k);
    },
  };
}

describe("the colour choice", () => {
  it("keeps one word, and Same as device removes it", () => {
    const store = memory();
    expect(saveChoice("dark", store)).toBe(true);
    expect(store.data.get(THEME_KEY)).toBe("dark");
    expect(readChoice(store)).toBe("dark");
    saveChoice("device", store);
    expect(store.data.has(THEME_KEY)).toBe(false);
    expect(readChoice(store)).toBe("device");
  });

  it("counts anything else found there as Same as device", () => {
    for (const odd of ["", "auto", "LIGHT", "{}", "null"]) expect(parseChoice(odd)).toBe("device");
    expect(readChoice(memory({ [THEME_KEY]: "blue" }))).toBe("device");
  });

  it("does not break when storage is blocked (a private window)", () => {
    const store = memory({}, true);
    expect(readChoice(store)).toBe("device");
    expect(saveChoice("light", store)).toBe(false);
    expect(saveChoice("light", null)).toBe(false);
  });

  it("puts the choice on the page and on both top-bar colours", () => {
    document.head.replaceChildren();
    addThemeColorTags();
    const colors = (): string[] =>
      [...document.querySelectorAll("meta")].map((m) => m.getAttribute("content") ?? "");
    applyChoice("light");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(colors()).toEqual(["#f5efe3", "#f5efe3"]);
    applyChoice("dark");
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(colors()).toEqual(["#1a1210", "#1a1210"]);
    applyChoice("device");
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
    expect(colors()).toEqual(["#1a1210", "#f5efe3"]);
  });
});
