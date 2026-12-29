/** The home-screen app: what every built page carries for it, and the pictures it names. */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { LIGHT } from "../src/site/tokens";
import { SCREENS, SPLASH_MODES, splashName, withAppHead } from "../scripts/app-head-plugin.mjs";
import {
  APP_ICON_SIZES,
  BADGE_SIZE,
  MASKABLE_SIZE,
  LIGHT_BACKUP,
  LIGHT_PAGE,
  LIGHT_STARTER,
  PAGE,
  appIconPng,
  badgePng,
  maskableIconPng,
  splashPng,
} from "../scripts/icons.mjs";
import { readPng } from "../scripts/png.mjs";

const DASHBOARD = join(import.meta.dirname, "../src/dashboard");
const PUBLIC = join(DASHBOARD, "public");
const manifest = JSON.parse(readFileSync(join(PUBLIC, "manifest.webmanifest"), "utf8"));
const file = (name: string) => readFileSync(join(PUBLIC, name));

const pages = [
  "/index.html",
  ...readdirSync(DASHBOARD, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && entry.name !== "public")
    .filter((entry) => readdirSync(join(DASHBOARD, entry.name)).includes("index.html"))
    .map((entry) => `/${entry.name}/index.html`),
];

describe("every page", () => {
  it("finds every page, including ones added later", () => {
    expect(pages.length).toBeGreaterThanOrEqual(16);
  });

  it.each(pages)("%s carries the app's head lines once, naming files that exist", (path) => {
    const source = readFileSync(join(DASHBOARD, path), "utf8");
    // Added by the build alone: a copy by hand would drift.
    expect(source).not.toMatch(/rel="(manifest|apple-touch-icon|apple-touch-startup-image)"/);
    const built = withAppHead(source, path);
    expect(withAppHead(built, path)).toBe(built);
    const up = path === "/index.html" ? "./" : "../";
    for (const [line, count] of [
      [`<link rel="manifest" href="${up}manifest.webmanifest">`, 1],
      [`<link rel="apple-touch-icon" href="${up}icons/icon-180.png">`, 1],
      ['<meta name="apple-mobile-web-app-capable" content="yes">', 1],
      ['<meta name="apple-mobile-web-app-title" content="Handcuff">', 1],
      ['rel="apple-touch-startup-image"', SCREENS.length * 2],
      ["(prefers-color-scheme:light)", SCREENS.length],
      ["(prefers-color-scheme:dark)", SCREENS.length],
    ] as const) {
      expect(built.split(line).length - 1, line).toBe(count);
    }
    for (const [, name] of built.matchAll(/href="\.{1,2}\/((?:splash|icons)\/[^"]+)"/g)) {
      expect(() => file(name ?? ""), name).not.toThrow();
    }
  });
});

describe("the pictures", () => {
  // One test a picture: drawing them all takes longer than one test may on a busy machine,
  // and under coverage the largest ones alone can pass ten seconds.
  const icons: [string, () => Buffer][] = [
    ...APP_ICON_SIZES.map((size): [string, () => Buffer] => [
      `icons/icon-${size}.png`,
      () => appIconPng(size),
    ]),
    ["icons/icon-maskable-512.png", maskableIconPng],
    ["icons/badge-96.png", badgePng],
  ];
  it.each(icons)(
    "has %s as the code draws it",
    (name, draw) => {
      expect(file(name).equals(draw())).toBe(true);
    },
    30_000,
  );

  const splashes = SCREENS.flatMap((screen) =>
    SPLASH_MODES.map((mode) => ({ screen, mode, name: splashName(screen, mode) })),
  );
  // Drawing a whole screen takes over ten seconds with coverage on a busy machine.
  it.each(splashes)(
    "opens on $name as the code draws it",
    ({ screen, mode, name }) => {
      expect(file(name).equals(splashPng(screen, mode))).toBe(true);
    },
    30_000,
  );

  const squares: [string, () => Buffer][] = [
    ...APP_ICON_SIZES.map((size): [string, () => Buffer] => [`${size}`, () => appIconPng(size)]),
    ["maskable", maskableIconPng],
  ];
  // A phone would paint a see-through corner black.
  it.each(squares)(
    "fill the whole square at %s",
    (_, draw) => {
      const { rgba } = readPng(draw());
      expect(rgba?.every((value, i) => i % 4 !== 3 || value === 255)).toBe(true);
    },
    30_000,
  );

  it("keep the whole mark inside the circle Android never cuts", () => {
    const { rgba, width } = readPng(maskableIconPng());
    const corner = [...(rgba?.subarray(0, 4) ?? [])];
    let farthest = 0;
    for (let y = 0; y < width; y += 1)
      for (let x = 0; x < width; x += 1) {
        const at = (y * width + x) * 4;
        if (corner.some((value, c) => rgba?.[at + c] !== value))
          farthest = Math.max(farthest, Math.hypot(x + 0.5 - width / 2, y + 0.5 - width / 2));
      }
    expect(width).toBe(MASKABLE_SIZE);
    expect(farthest).toBeGreaterThan(width * 0.3);
    expect(farthest).toBeLessThan(width * 0.4);
  });

  it("has a badge that is white on nothing", () => {
    const { rgba, width } = readPng(badgePng());
    expect(width).toBe(BADGE_SIZE);
    const seen = new Set<number>();
    for (let at = 0; at < (rgba?.length ?? 0); at += 4) {
      const alpha = rgba?.[at + 3] ?? 0;
      seen.add(alpha);
      if (alpha > 0) expect(rgba?.[at]).toBe(255);
    }
    expect(seen.has(0) && seen.has(255)).toBe(true);
  });

  it("open on the app's own page color", () => {
    const hex = `#${PAGE.map((part) => part.toString(16).padStart(2, "0")).join("")}`;
    expect(manifest.background_color).toBe(hex);
    expect(manifest.theme_color).toBe(hex);
    const { rgba, width, height } = readPng(splashPng(SCREENS[0]!));
    expect([width, height]).toEqual([750, 1334]);
    expect([...(rgba?.subarray(0, 4) ?? [])]).toEqual([...PAGE, 255]);
  });

  it("open on the light page's color when the phone is light, with the light mark", () => {
    const rgb = (hex: string) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    expect(rgb(LIGHT.color.bg)).toEqual(LIGHT_PAGE);
    expect(rgb(LIGHT.color.markStarter)).toEqual(LIGHT_STARTER);
    expect(rgb(LIGHT.color.markBackup)).toEqual(LIGHT_BACKUP);
    const { rgba } = readPng(splashPng(SCREENS[0]!, "light"));
    expect([...(rgba?.subarray(0, 4) ?? [])]).toEqual([...LIGHT_PAGE, 255]);
  });
});

describe("the manifest", () => {
  it("is still the same app, opening on the league page", () => {
    expect([manifest.id, manifest.start_url, manifest.scope]).toEqual(["./", "./league/", "./"]);
    expect(manifest.display).toBe("standalone");
  });

  it("names a maskable icon and the press-and-hold menu", () => {
    const maskable = manifest.icons.filter((icon: any) => icon.purpose === "maskable");
    expect(maskable.map((icon: any) => icon.src)).toEqual(["icons/icon-maskable-512.png"]);
    expect(manifest.shortcuts.map((s: any) => [s.name, s.url])).toEqual([
      ["Lineup", "./league/#lineup"],
      ["Waivers", "./league/#waivers"],
      ["Draft", "./"],
    ]);
  });
});
