/** The Chrome Web Store build: icons, the manifest changes, and the store's rules. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";

import { DEFAULT_SERVER_URL, loadServerSettings } from "../src/extension/settings";
import { forStoreVersion, STORE_FOLD_TITLE } from "../src/extension/store-page";
import { FakeStorage } from "./helpers";

import { drawIcon, ICON_SIZES, iconPng, paddingFor } from "../scripts/icons.mjs";
import { encodePng, readPng } from "../scripts/png.mjs";
import {
  codeProblems,
  ESPN_API_HOST,
  ESPN_WRITE_HOST,
  forWebStore,
  STORE_TITLE,
  MAX_DESCRIPTION,
  OPTIONAL_PERMISSIONS,
  PAGE_HOSTS,
  PERMISSIONS,
  SERVER_HOST,
  storeProblems,
  validVersion,
  versionAfter,
} from "../scripts/webstore.mjs";

type Manifest = Record<string, unknown> & {
  version: string;
  description: string;
  permissions: string[];
  optional_permissions: string[];
  host_permissions: string[];
  optional_host_permissions: string[];
  icons: Record<string, string>;
  action: { default_icon: Record<string, string> };
  content_scripts: { matches: string[]; js: string[] }[];
  background: { service_worker: string };
};

const read = (path: string): Buffer => readFileSync(join(import.meta.dirname, path));
const MANIFEST = JSON.parse(read("../src/extension/manifest.json").toString()) as Manifest;
const LISTING = read("../../docs/STORE_LISTING.md").toString();

/** Every file the manifest names, as the build makes them (build-extension.mjs). */
function builtFiles(manifest: Manifest): string[] {
  return [
    "manifest.json",
    "options.html",
    "options.js",
    manifest.background.service_worker,
    ...manifest.content_scripts.flatMap((script) => script.js),
    ...Object.values(manifest.icons),
  ];
}

function sizesOf(manifest: Manifest): Record<string, number> {
  return Object.fromEntries(Object.entries(manifest.icons).map(([size, name]) => [name, +size]));
}

describe("the icons", () => {
  it.each(ICON_SIZES)("the checked-in %i px icon is what scripts/icons.mjs draws", (size) => {
    const file = read(`../src/extension/icons/icon-${size}.png`);
    expect(file.equals(iconPng(size))).toBe(true);
    const png = readPng(file);
    expect([png.width, png.height, png.bits, png.color]).toEqual([size, size, 8, 6]);
  });

  it("leaves the 128 px icon's 16 px border clear, as the store asks", () => {
    const pixels = drawIcon(128);
    const alpha = (x: number, y: number): number => pixels[(y * 128 + x) * 4 + 3] ?? -1;
    expect(paddingFor(128)).toBe(16);
    for (let i = 0; i < 128; i += 1)
      for (const [x, y] of [
        [i, 0],
        [i, 15],
        [0, i],
        [15, i],
        [i, 112],
        [112, i],
        [127, i],
      ] as const)
        expect(alpha(x, y)).toBe(0);
    // The ring reaches the artwork's edges, and its middle is solid.
    expect(alpha(64, 22)).toBeGreaterThan(200);
    expect(alpha(64, 64)).toBe(255);
  });

  it("names every size in the manifest and on the toolbar button", () => {
    expect(Object.keys(MANIFEST.icons).map(Number)).toEqual(ICON_SIZES);
    for (const name of Object.values(MANIFEST.action.default_icon))
      expect(Object.values(MANIFEST.icons)).toContain(name);
  });
});

describe("the PNG writer", () => {
  it("reads back what it wrote, the same bytes every time", () => {
    const pixels = Buffer.from(Array.from({ length: 3 * 2 * 4 }, (_, i) => (i * 37) % 256));
    const png = encodePng(3, 2, pixels);
    expect(png.equals(encodePng(3, 2, pixels))).toBe(true);
    const back = readPng(png);
    expect([back.width, back.height]).toEqual([3, 2]);
    expect(back.rgba?.equals(pixels)).toBe(true);
  });

  it("refuses what isn't a PNG, a bad CRC or a wrong size", () => {
    expect(() => readPng(Buffer.from("not a png at all, really not one"))).toThrow(/not a PNG/);
    const png = Buffer.from(encodePng(1, 1, Buffer.alloc(4)));
    png[30] = (png[30] ?? 0) ^ 0xff;
    expect(() => readPng(png)).toThrow(/CRC/);
    expect(() => encodePng(2, 2, Buffer.alloc(4))).toThrow(/wrong size/);
    expect(() => encodePng(0, 2, Buffer.alloc(0))).toThrow(/positive/);
  });
});

describe("the Chrome Web Store build's manifest", () => {
  const store = forWebStore<Manifest>(MANIFEST);

  it("passes every rule", () => {
    expect(storeProblems(store, builtFiles(store), sizesOf(store))).toEqual([]);
  });

  it("titles the listing with what the app is, and keeps the short name", () => {
    expect(store).toMatchObject({ name: STORE_TITLE, short_name: "Handcuff" });
    expect(MANIFEST).toMatchObject({ name: "Handcuff" });
    expect(LISTING).toContain(`**Name:** ${STORE_TITLE}`);
  });

  it("drops the key and asks at install only for Handcuff's own host", () => {
    expect("key" in store).toBe(false);
    expect(store.host_permissions).toEqual([`https://${SERVER_HOST}/*`]);
    // No server of one's own, and so no "any website": only ESPN's data host, later.
    expect(store.optional_host_permissions).toEqual([
      `https://${ESPN_API_HOST}/*`,
      `https://${ESPN_WRITE_HOST}/*`,
    ]);
    // Only our own app's pages may message it, and no other extension.
    expect(store.externally_connectable).toEqual({ matches: [`https://${SERVER_HOST}/app/*`] });
    // The hand-installed copy keeps reading ESPN from install, as before.
    expect(MANIFEST.host_permissions).toContain(`https://${ESPN_API_HOST}/*`);
    expect("key" in MANIFEST).toBe(true); // unpacked installs keep their fixed id
    expect(MANIFEST.host_permissions).toContain("http://localhost/*");
  });

  it("asks for exactly the permissions it can justify, and the listing explains each", () => {
    expect([...MANIFEST.permissions].sort()).toEqual(Object.keys(PERMISSIONS).sort());
    for (const permission of MANIFEST.permissions) expect(LISTING).toContain(`\`${permission}\``);
    for (const host of PAGE_HOSTS) expect(LISTING).toContain(host);
  });

  it("asks for `background` only as an optional permission, from a switch, and explains it", () => {
    expect(MANIFEST.optional_permissions).toEqual(["background"]);
    expect(MANIFEST.permissions).not.toContain("background");
    expect(store.optional_permissions).toEqual(["background"]);
    expect([...MANIFEST.optional_permissions].sort()).toEqual(
      Object.keys(OPTIONAL_PERMISSIONS).sort(),
    );
    for (const permission of MANIFEST.optional_permissions)
      expect(LISTING).toContain(`Optional permission \`${permission}\``);
  });

  it("fits the store's description limit", () => {
    expect(MANIFEST.description.length).toBeLessThanOrEqual(MAX_DESCRIPTION);
  });

  it("has the version package.json has, in Chrome's form", () => {
    const pkg = JSON.parse(read("../package.json").toString()) as { version: string };
    expect(MANIFEST.version).toBe(pkg.version);
    expect(validVersion(MANIFEST.version)).toBe(true);
  });
});

describe("the store's rules catch", () => {
  const good = forWebStore<Manifest>(MANIFEST);
  const files = builtFiles(good);
  const problemsWith = (change: (m: Manifest) => void, names = files): string[] => {
    const manifest = structuredClone(good);
    change(manifest);
    return storeProblems(manifest, names, sizesOf(good));
  };

  it.each<[string, (m: Manifest) => void, RegExp]>([
    ["a key", (m) => (m.key = "abc"), /"key"/],
    ["an update_url", (m) => (m.update_url = "https://x"), /"update_url"/],
    ["a long description", (m) => (m.description = "x".repeat(133)), /133 characters/],
    ["a long name", (m) => (m.name = "x".repeat(76)), /name is over/],
    ["a bad version", (m) => (m.version = "1.02"), /not valid/],
    ["the dev build's tabs permission", (m) => m.permissions.push("tabs"), /"tabs"/],
    ["any site at install", (m) => m.host_permissions.push("https://*/*"), /at install/],
    ["plain http at install", (m) => m.host_permissions.push("http://x.test/*"), /at install/],
    ["a new optional permission", (m) => m.optional_permissions.push("cookies"), /"cookies"/],
    [
      "background asked for at install",
      (m) => m.permissions.push("background"),
      /permission "background"/,
    ],
    [
      "any website as an optional host",
      (m) => m.optional_host_permissions.push("https://*/*"),
      /optional host permission https:\/\/\*\/\*/,
    ],
    [
      "localhost as an optional host",
      (m) => m.optional_host_permissions.push("http://localhost/*"),
      /optional host permission http/,
    ],
    ["<all_urls>", (m) => m.content_scripts[0]?.matches.push("<all_urls>"), /all_urls/],
    [
      "a page on another site",
      (m) => m.content_scripts[0]?.matches.push("https://example.com/*"),
      /content script on/,
    ],
    ["a missing icon", (m) => delete m.icons["48"], /no 48 px icon/],
    ["no toolbar icon", (m) => (m.action = { default_icon: {} } as never), /toolbar/],
    ["its own CSP", (m) => (m.content_security_policy = {}), /content security policy/],
    [
      "another site's pages messaging it",
      (m) => (m.externally_connectable = { matches: ["https://example.com/*"] }),
      /no web page but our own/,
    ],
    [
      "other extensions messaging it",
      (m) => (m.externally_connectable = { ids: ["*"] }),
      /no web page but our own/,
    ],
  ])("%s", (_what, change, expected) => {
    expect(problemsWith(change).join("\n")).toMatch(expected);
  });

  it("<all_urls> anywhere, even where another rule would miss it", () => {
    const optional = problemsWith((m) => m.optional_host_permissions.push("<all_urls>"));
    expect(optional).toContain("<all_urls> is never needed");
    const elsewhere = problemsWith(
      (m) => (m.web_accessible_resources = [{ matches: ["<all_urls>"] }]),
    );
    expect(elsewhere).toEqual(["<all_urls> is never needed"]);
  });

  it("an icon of the wrong size, a missing file and a development build", () => {
    const sizes = { ...sizesOf(good), "icons/icon-48.png": 47 };
    expect(storeProblems(good, files, sizes).join("\n")).toMatch(/47 px, not 48/);
    expect(
      problemsWith(
        () => {},
        files.filter((f) => f !== "content.js"),
      ).join("\n"),
    ).toMatch(/content\.js is not in the build/);
    expect(problemsWith(() => {}, [...files, "dev-build.txt"]).join("\n")).toMatch(
      /development build/,
    );
  });
});

describe("versions", () => {
  it.each(["1", "0.1", "0.1.0", "1.2.3.4", "65535.0.0"])("%s is valid", (v) => {
    expect(validVersion(v)).toBe(true);
  });

  it.each(["", "0", "0.0.0", "1.02", "1.2.3.4.5", "65536", "1.-2", "1.a", "v1", 1])(
    "%s is not",
    (v) => {
      expect(validVersion(v)).toBe(false);
    },
  );

  it("compares as Chrome does", () => {
    expect(versionAfter("0.1.1", "0.1.0")).toBe(true);
    expect(versionAfter("0.2", "0.1.9")).toBe(true);
    expect(versionAfter("0.1.0", "0.1")).toBe(false);
    expect(versionAfter("0.10.0", "0.9.9")).toBe(true);
    expect(versionAfter("0.1.0", "0.1.0.1")).toBe(false);
  });
});

describe("code the store refuses", () => {
  it.each([
    ["eval('1')", /eval/],
    ["x = new Function('return 1')", /Function/],
    ["importScripts('https://cdn.example/x.js')", /imports scripts/],
    ['<script src="https://cdn.example/x.js"></script>', /remote script/],
  ])("%s", (text, expected) => {
    expect(codeProblems("x.js", text).join("\n")).toMatch(expected);
  });

  it("not ordinary code", () => {
    expect(codeProblems("x.js", "const evaluate = (a) => a; retrieval(1);")).toEqual([]);
    expect(codeProblems("x.html", '<script type="module" src="./options.js"></script>')).toEqual(
      [],
    );
  });
});

describe("the store version's settings page", () => {
  const html = read("../src/extension/options.html").toString();
  const parse = () => new DOMParser().parseFromString(html, "text/html");

  it("has no server address and no Test button, and takes an access key", () => {
    const page = parse();
    forStoreVersion(page);
    expect(page.getElementById("serverUrl")).toBeNull();
    expect(page.getElementById("test")).toBeNull();
    expect(page.getElementById("token")).not.toBeNull();
    expect(page.getElementById("advanced-title")?.textContent).toBe(STORE_FOLD_TITLE);
    expect(page.getElementById("fold-name")?.textContent).toBe(STORE_FOLD_TITLE);
    expect(page.getElementById("advanced")?.textContent).not.toMatch(/server/i);
  });

  it("keeps both in the hand-installed version", () => {
    const page = parse();
    expect(page.getElementById("serverUrl")).not.toBeNull();
    expect(page.getElementById("test")).not.toBeNull();
  });

  it("ignores a saved address other than our own, and what was kept for it", async () => {
    const store = new FakeStorage();
    store.data = { serverUrl: "https://mine.example", token: "otc_x", signedInAs: "a@b.test" };
    expect((await loadServerSettings(store)).serverUrl).toBe("https://mine.example");
    vi.stubGlobal("__OTC_WEBSTORE__", true);
    try {
      expect(await loadServerSettings(store)).toMatchObject({
        serverUrl: DEFAULT_SERVER_URL,
        token: "",
        signedInAs: "",
      });
      store.data = { serverUrl: DEFAULT_SERVER_URL, token: "otc_x" };
      expect((await loadServerSettings(store)).token).toBe("otc_x");
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
