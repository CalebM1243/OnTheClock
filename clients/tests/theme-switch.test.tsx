import { cleanup, fireEvent, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { THEME_KEY } from "../src/site/theme";
import { ThemeSwitch, ThemeToggle } from "../src/ui/ThemeSwitch";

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

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
  addThemeColorTags();
});
afterEach(cleanup);

const radios = (box: Element): HTMLInputElement[] => [
  ...box.querySelectorAll<HTMLInputElement>('input[type="radio"]'),
];

describe("the colour switch", () => {
  it("is a named group of three, Same as device first and chosen", () => {
    const { getByRole, container } = render(<ThemeSwitch idPrefix="t" />);
    expect(getByRole("radiogroup").textContent).toContain("Colors");
    expect(radios(container).map((r) => r.value)).toEqual(["device", "light", "dark"]);
    expect(radios(container).map((r) => r.checked)).toEqual([true, false, false]);
    expect(container.textContent).toContain("Same as device");
  });

  it("changes the page at once, keeps one word, and Same as device removes it", () => {
    const { container } = render(<ThemeSwitch idPrefix="t" />);
    fireEvent.click(radios(container)[2] as HTMLInputElement);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
    fireEvent.click(radios(container)[1] as HTMLInputElement);
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(localStorage.getItem(THEME_KEY)).toBe("light");
    fireEvent.click(radios(container)[0] as HTMLInputElement);
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
    expect(localStorage.getItem(THEME_KEY)).toBeNull();
  });

  it("two copies follow each other, and another tab's change", () => {
    const a = render(<ThemeSwitch idPrefix="a" />);
    const b = render(<ThemeSwitch idPrefix="b" />);
    fireEvent.click(radios(a.container)[1] as HTMLInputElement);
    expect(radios(b.container).map((r) => r.checked)).toEqual([false, true, false]);
    localStorage.setItem(THEME_KEY, "dark");
    window.dispatchEvent(new StorageEvent("storage", { key: THEME_KEY }));
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });

  it("starts from the choice the page already carries", () => {
    document.documentElement.setAttribute("data-theme", "light");
    const { container } = render(<ThemeSwitch idPrefix="t" />);
    expect(radios(container).map((r) => r.checked)).toEqual([false, true, false]);
  });
});

describe("the top bar button", () => {
  it("is named for what it does and shows the other set at once, then back", () => {
    const { getByRole } = render(<ThemeToggle />);
    const first = getByRole("button");
    const label = first.getAttribute("aria-label") ?? "";
    expect(label).toMatch(/^Switch to (light|dark) colors$/);
    fireEvent.click(first);
    const now = document.documentElement.getAttribute("data-theme");
    expect(label).toBe(`Switch to ${now} colors`);
    expect(localStorage.getItem(THEME_KEY)).toBe(now);
    expect(getByRole("button").getAttribute("aria-label")).toBe(
      `Switch to ${now === "dark" ? "light" : "dark"} colors`,
    );
  });
});
