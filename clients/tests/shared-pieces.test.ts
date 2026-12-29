/**
 * The shared pieces stay shared (#1230). Cards, buttons, segmented controls, chips, tabs,
 * badges and position tags get their fill, border, corner and padding from src/site/ only;
 * a page that needs another look picks a named variant there. Text sizes and corners come
 * from the tokens. Reads the source, so a line that quietly restyles a card on every page
 * (the see-through card that hid `--ot-surface` for months) fails here.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";
import { SITE_CSS } from "../src/site/base";

const root = join(__dirname, "..", "src");
const SHARED = /\.(ots-card|ot-btn|ot-seg|ot-chips|ot-tabbar|ot-badge|ot-pos)(?![\w-])/;
const LOOK = /(^|;)\s*(background|border|padding)([\w-]*)\s*:/;

/** Files whose styles are their own, and why. */
const OWN_STYLES: Readonly<Record<string, string>> = {
  "ui/styles.ts": "the draft panel, in a shadow root with its own variables",
  "ui/Panel.tsx": "the draft panel",
  "cheatsheet/styles.ts": "black on white, sized to print on one page",
  "cheatsheet/kept-sheet.ts": "a page of its own, kept on the phone and opened with no signal",
  "ui/player-pic.styles.ts": "its letters are sized from the picture's diameter",
};
/** Corners allowed to be a number: the ends of thin bars, and none or a circle. */
const CORNER_OK = /^(0|50%|2px( 2px 0 0)?|4px 0 0 4px|0 4px 4px 0)$/;
const CORNER_FILES: readonly string[] = ["demo/main.tsx"];

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path);
    return /\.tsx?$/.test(name) ? [path] : [];
  });
}

/** Page sources: not the shared site folder (where the pieces live), not the extension
 * (its boxes sit on ESPN's and Sleeper's pages, where the tokens don't reach). */
const pages = files(root)
  .map((path) => ({ path, name: relative(root, path).replaceAll("\\", "/") }))
  .filter(({ name }) => !name.startsWith("extension/") && !(name in OWN_STYLES));

const read = (path: string): string => readFileSync(path, "utf8");

/** The rules of the CSS inside a source file: the selector and its declarations. */
function rules(source: string): { readonly selector: string; readonly body: string }[] {
  const css = source.replace(/\/\*[\s\S]*?\*\//g, "");
  return [...css.matchAll(/([^{}`;]+)\{([^{}]*)\}/g)].map((m) => ({
    selector: (m[1] ?? "").trim(),
    body: m[2] ?? "",
  }));
}

/** True when the rule's subject (the last part of a selector) is a shared piece. */
function restyles(selector: string, body: string): boolean {
  if (!LOOK.test(body)) return false;
  return selector.split(",").some((one) => {
    const subject =
      one
        .trim()
        .split(/[\s>+~]+/)
        .pop() ?? "";
    return SHARED.test(subject);
  });
}

describe("the shared pieces", () => {
  it("are not restyled by any page", () => {
    const found = pages
      .filter(({ name }) => !name.startsWith("site/"))
      .flatMap(({ path, name }) =>
        rules(read(path))
          .filter(({ selector, body }) => restyles(selector, body))
          .map(({ selector }) => `${name}: ${selector}`),
      );
    expect(found).toEqual([]);
  });

  it("would catch the see-through card", () => {
    const line = ".ots-card { border-color: var(--ot-line); background: transparent; }";
    expect(rules(line).some(({ selector, body }) => restyles(selector, body))).toBe(true);
  });

  it("leave what is inside a piece to the page", () => {
    expect(restyles(".ots-card .otl-bar", "padding: 0;")).toBe(false);
    expect(restyles(".ots-card h2", "margin: 0;")).toBe(false);
    expect(restyles(".otk-grid + .ot-btn", "margin-top: 4px;")).toBe(false);
    expect(restyles(".otl-go .ot-btn:hover", "background: red;")).toBe(true);
  });

  it("take every text size from the tokens", () => {
    const found = pages.flatMap(({ path, name }) =>
      [...read(path).matchAll(/font-size:\s*([^;"'}]+)/g)]
        .map((m) => (m[1] ?? "").trim())
        // A picture's initials grow with the picture (--d), not with the text; 16 px is the
        // smallest an iPhone does not zoom in on (#1222). min(token, vw) is the token until a
        // person's large text would no longer fit its place (cqi: the card's width).
        .filter(
          (value) =>
            !/^(var\(--ot-text-[a-z]+\)|min\(var\(--ot-text-[a-z]+\), ([\d.]+(vw|cqi)(, 14px)?|max\(96px, [\d.]+vw\))\)|max\(16px, 1em\)|inherit|\$\{|calc\(var\(--d\))/.test(
              value,
            ),
        )
        .map((value) => `${name}: ${value}`),
    );
    expect(found).toEqual([]);
  });

  // The `font:` shorthand hides a size too: it must follow the phone's text size (#1018).
  it("write no fixed size into the font shorthand", () => {
    const found = pages.flatMap(({ path, name }) =>
      [...read(path).matchAll(/(?<![-\w])font:\s*([^;"'}]+)/g)]
        .map((m) => (m[1] ?? "").trim())
        .filter((value) =>
          /(?<![\w(*.-])[\d.]+(px|rem|pt)\b/.test(value.replace(/calc\([^)]*\)\)?/g, "")),
        )
        .map((value) => `${name}: ${value}`),
    );
    expect(found).toEqual([]);
  });

  it("give every field its own border color, 3:1 on the page", () => {
    const found = files(root)
      .map((path) => ({ path, name: relative(root, path).replaceAll("\\", "/") }))
      .filter(({ name }) => !name.startsWith("extension/"))
      .flatMap(({ path, name }) =>
        rules(read(path))
          .filter(({ selector }) =>
            selector
              .split(",")
              // A ::before or ::after is a drawing, not a field.
              .filter((one) => !one.includes("::"))
              .some((one) =>
                /(^|\s|\()(input|select|textarea)\b[^\s]*$|-(input|select)$/.test(one.trim()),
              ),
          )
          .flatMap(({ selector, body }) =>
            [...body.matchAll(/(?:^|;)\s*border: [^;]*solid ([^;]+)/g)]
              .map((m) => (m[1] ?? "").trim())
              .filter((color) => !/^var\(--(ot-)?field\)$/.test(color))
              .map((color) => `${name}: ${selector} uses ${color}`),
          ),
      );
    expect(found).toEqual([]);
  });

  it("take every corner from the tokens", () => {
    const found = pages
      .filter(({ name }) => !CORNER_FILES.includes(name))
      .flatMap(({ path, name }) =>
        [...read(path).matchAll(/border-radius:\s*([^;"'}]+)/g)]
          .map((m) => (m[1] ?? "").trim())
          .filter((value) => !/^(0 0 )?var\(--ot-radius-/.test(value) && !CORNER_OK.test(value))
          .map((value) => `${name}: ${value}`),
      );
    expect(found).toEqual([]);
  });
});

describe("small movements (#1236)", () => {
  it("last 200 ms at most and stop when the device asks for less motion", () => {
    const times = [...SITE_CSS.matchAll(/(?:transition|animation):([^;}]*)/g)].map((m) => m[1]!);
    // The loading shapes, and the line on a button that is working, last as long as the wait.
    const moves = times.filter((value) => !/^\s*(ots-skel-|ot-wait\b)/.test(value));
    expect(moves.filter((value) => /\d(ms|s)\b/.test(value))).toEqual([]);
    expect(SITE_CSS).toContain("--ot-fast: 120ms; --ot-slow: 200ms;");
    expect(SITE_CSS).toContain("animation: none !important; transition: none !important;");
  });
});
