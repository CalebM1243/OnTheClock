// @vitest-environment happy-dom
/**
 * Getting the extension (issue #953): the page /app/extension/, the links to it from every
 * "no ESPN league" text, the zip the image serves, and the out-of-date notice of a copy
 * installed by hand.
 */
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { pageInputs } from "../scripts/pages.mjs";
import { extensionFingerprint, extensionSources } from "../scripts/extension-fingerprint.mjs";
import { installList, installSteps } from "../scripts/install-steps.mjs";
import { publishExtension } from "../scripts/publish-extension.mjs";
import { sourceFingerprint } from "../scripts/source-fingerprint.mjs";
import {
  Freshness,
  HAND_OUT_OF_DATE,
  fetchBuildId,
  remoteSource,
  type FreshnessDeps,
} from "../src/extension/freshness";
import { GetExtensionApp } from "../src/getext/GetExtensionApp";
import { ESPN_STEPS } from "../src/getext/espn-words";
import { isPhone, readInfo, shareLink, sizeText } from "../src/getext/load";

afterEach(cleanup);

const root = resolve(".");
const VERSION = (
  JSON.parse(readFileSync(join(root, "package.json"), "utf8")) as { version: string }
).version;
const INFO = { version: VERSION, size: 140_421, sha256: "a".repeat(64) };
const fetchInfo = () => Promise.resolve({ ok: true, json: () => Promise.resolve(INFO) });

describe("the extension page", () => {
  it("does not tell someone who signed up themself that they were invited", () => {
    const settings = readFileSync("src/extension/options.html", "utf8").replace(/\s+/g, " ");
    for (const text of [installList("the folder").join(" "), settings])
      expect(text).not.toContain("you were invited with");
  });

  it("offers the zip, its version and size, and the install steps from the zip's own list", async () => {
    render(<GetExtensionApp origin="https://x.test" phone={false} fetch={fetchInfo} />);
    const link = screen.getByRole("link", { name: "Download the extension" });
    expect(link.getAttribute("href")).toBe("./ontheclock-extension.zip");
    expect(link.getAttribute("download")).toBe("handcuff-extension.zip");
    expect(link.hasAttribute("download")).toBe(true);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Get the Chrome extension");
    await screen.findByText(new RegExp(`Version ${VERSION.replace(/\./g, "\\.")}, 140 KB`));
    const steps = [...document.querySelectorAll(".ote-steps li")].map((li) => li.textContent);
    expect(steps).toEqual(installList(`Handcuff-${VERSION}`));
    // The fingerprint is there for whoever wants it, in a closed fold.
    const fold = document.querySelector("details.ote-check");
    expect(fold?.hasAttribute("open")).toBe(false);
    expect(fold?.textContent).toContain(`SHA-256 ${INFO.sha256}`);
    expect(document.getElementById("ote-version")?.textContent).not.toContain("SHA-256");
    // The text file in the zip carries the same steps (wrapped).
    const flat = installSteps(VERSION, `Handcuff-${VERSION}`).replace(/\r\n\s*/g, " ");
    for (const step of steps) expect(flat).toContain(step);
    expect(screen.getByText("Check it worked")).toBeTruthy();
    expect(screen.getByText("Updating it")).toBeTruthy();
    expect(screen.queryByText("ESPN needs a computer, once.")).toBeNull();
  });

  it("still offers the download when the info file can't be read", async () => {
    render(
      <GetExtensionApp
        origin="https://x.test"
        phone={false}
        fetch={() => Promise.reject(new Error("offline"))}
      />,
    );
    await screen.findByText("A small zip file.");
    expect(screen.getByRole("link", { name: "Download the extension" })).toBeTruthy();
  });

  it("says a computer is needed on a phone, and shares the link", async () => {
    const shared: { title: string; url: string }[] = [];
    render(
      <GetExtensionApp
        origin="https://x.test"
        phone
        fetch={fetchInfo}
        share={(data) => {
          shared.push(data);
          return Promise.resolve();
        }}
      />,
    );
    screen.getByText("ESPN needs a computer, once.");
    expect(screen.getByRole("link", { name: "See a sample league" }).getAttribute("href")).toBe(
      "../sample/",
    );
    fireEvent.click(screen.getByRole("button", { name: "Send the link to my computer" }));
    await screen.findByText("Link shared.");
    expect(shared[0]?.url).toBe("https://x.test/app/extension/");
  });

  it("keeps the download and the steps closed on a phone, and open on a computer", async () => {
    const page = (phone: boolean) =>
      render(<GetExtensionApp origin="https://x.test" phone={phone} fetch={fetchInfo} />);
    const { container } = page(true);
    await screen.findByText(/SHA-256/);
    // The download's own "For checking the download" stands inside the second.
    const [steps, closed, ...more] =
      container.querySelectorAll<HTMLDetailsElement>("details:not(.ote-check)");
    expect([steps?.open, closed?.open, more.length]).toEqual([false, false, 0]);
    // The steps that the League page lists after signing in.
    expect([...(steps?.querySelectorAll("li strong") ?? [])].map((one) => one.textContent)).toEqual(
      Object.values(ESPN_STEPS).map((step) => step.title),
    );
    // Nothing about a zip file or developer mode outside the two.
    const open = container.cloneNode(true) as HTMLElement;
    open.querySelectorAll("details").forEach((one) => one.remove());
    expect(open.textContent).not.toMatch(/zip|developer|chrome:/i);
    expect(closed?.querySelector("summary")?.textContent).toBe("Install it on this device anyway");
    expect(closed?.querySelector("a[download]")).not.toBeNull();
    expect(closed?.querySelector(".ote-steps")).not.toBeNull();
    expect(container.querySelectorAll("a[download]")).toHaveLength(1);
    cleanup();
    const computer = page(false);
    expect(computer.container.querySelector("details")).toBeNull();
    const link = computer.container.querySelector("a[download]");
    expect(link?.getAttribute("data-kind")).toBe("primary");
  });

  it("falls back to copying the link, then to showing it", async () => {
    const copied: string[] = [];
    const url = "https://x.test/app/extension/";
    expect(await shareLink({ url, copy: (t) => (copied.push(t), Promise.resolve()) })).toBe(
      "Link copied. Open it on your computer.",
    );
    expect(copied).toEqual([url]);
    expect(
      await shareLink({
        url,
        share: () => Promise.reject(new Error("no")),
        copy: () => Promise.reject(new Error("no")),
      }),
    ).toBe(`Open this on your computer: ${url}`);
    const abort = Object.assign(new Error("closed"), { name: "AbortError" });
    expect(await shareLink({ url, share: () => Promise.reject(abort) })).toBe("");
  });

  it("knows a phone, and reads only a proper info file", () => {
    expect(isPhone("Mozilla/5.0 (iPhone; CPU iPhone OS 17)", false)).toBe(true);
    expect(isPhone("Mozilla/5.0 (X11; Linux x86_64)", false)).toBe(false);
    expect(isPhone("Mozilla/5.0 (X11; Linux x86_64)", true)).toBe(true);
    expect(readInfo(INFO)).toEqual(INFO);
    for (const bad of [
      null,
      "x",
      {},
      { ...INFO, version: "v1" },
      { ...INFO, size: 0 },
      { ...INFO, sha256: "z" },
    ]) {
      expect(readInfo(bad)).toBeNull();
    }
    expect(sizeText(2_500_000)).toBe("2.5 MB");
  });
});

describe("every 'no ESPN league' text links to the page", () => {
  const FILES = [
    "src/league/LeagueChooser.tsx",
    "src/league/Moves.tsx", // Lineup, Trades, Power rankings, Rivalries and the rest
    "src/league/NoEspnLeague.tsx", // Waivers, Sunday on the TV, Defenses and kickers
    "src/league/Note.tsx", // Best of the week, Schedule
    "src/dashboard/espn-drafts.tsx", // the Draft page's ESPN line
    "src/practice/Setup.tsx",
    "src/scouting/ScoutingApp.tsx",
    "src/account/AccountApp.tsx",
  ];
  it.each(FILES)("%s has the link", (file) => {
    // The Draft page's sentence says what the extension is for itself: only the link.
    expect(readFileSync(join(root, file), "utf8")).toMatch(/<GetExtension (linkOnly )?\/>/);
  });

  it("is one component with the address of the page", () => {
    const component = readFileSync(join(root, "src/ui/GetExtension.tsx"), "utf8");
    expect(component).toContain("EXTENSION_PAGE");
    expect(component).toContain("which you install once on a computer");
    expect(readFileSync(join(root, "src/getext/load.ts"), "utf8")).toContain(
      'EXTENSION_PAGE = "/app/extension/"',
    );
  });

  it("the guide links to the page too, and the page is a build input", () => {
    expect(readFileSync(join(root, "src/dashboard/guide/index.html"), "utf8")).toContain(
      'href="/app/extension/"',
    );
    expect(Object.keys(pageInputs())).toContain("extension");
  });
});

describe("what goes into the extension's fingerprint", () => {
  function copy(): string {
    const dir = mkdtempSync(join(tmpdir(), "otc-fingerprint-"));
    cpSync(join(root, "src"), join(dir, "src"), { recursive: true });
    cpSync(join(root, "package-lock.json"), join(dir, "package-lock.json"));
    return dir;
  }

  it("follows the entry points' imports, and no dashboard page", () => {
    const files = extensionSources(root).map((f) => f.slice(root.length + 1));
    expect(files).toContain("src/extension/background.ts");
    expect(files).toContain("src/core/espn-waivers.ts");
    expect(files.some((f) => f.startsWith("src/stats/") || f.startsWith("src/league/"))).toBe(
      false,
    );
  });

  it("is the same after a change only to dashboard files, and different after one to the extension's", () => {
    const dir = copy();
    try {
      const before = extensionFingerprint(dir);
      const whole = sourceFingerprint(dir);
      expect(before).toBe(extensionFingerprint(root));
      writeFileSync(join(dir, "src/stats/styles.ts"), "export const X = 1;\n", { flag: "a" });
      writeFileSync(join(dir, "src/dashboard/guide/index.html"), "<!-- x -->\n", { flag: "a" });
      expect(extensionFingerprint(dir)).toBe(before);
      expect(sourceFingerprint(dir)).not.toBe(whole); // the home build's fingerprint does change
      writeFileSync(join(dir, "src/core/format.ts"), "export const Y = 1;\n", { flag: "a" });
      const afterCore = extensionFingerprint(dir);
      expect(afterCore).not.toBe(before);
      writeFileSync(join(dir, "src/extension/options.html"), "<!-- y -->\n", { flag: "a" });
      expect(extensionFingerprint(dir)).not.toBe(afterCore);
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });

  it("ignores Windows line endings", () => {
    const dir = copy();
    try {
      const file = join(dir, "src/extension/settings.ts");
      const text = readFileSync(file, "utf8");
      writeFileSync(file, text.replace(/\n/g, "\r\n"));
      expect(extensionFingerprint(dir)).toBe(extensionFingerprint(root));
    } finally {
      rmSync(dir, { recursive: true, force: true });
    }
  });
});

describe("the zip the image serves", () => {
  it("is byte for byte what package:extension makes, carries the pinned key and the extension fingerprint, and the build fails without it", () => {
    const dist = join(root, "dist");
    execFileSync("node", ["scripts/package-extension.mjs"], {
      cwd: root,
      stdio: "ignore",
      timeout: 170_000,
    });
    const made = readFileSync(join(dist, `ontheclock-extension-${VERSION}.zip`));
    const work = mkdtempSync(join(tmpdir(), "otc-publish-"));
    try {
      // A throwaway "dist": the zip and a built dashboard page, as the image has them.
      mkdirSync(join(work, "dashboard", "extension"), { recursive: true });
      writeFileSync(join(work, "dashboard", "extension", "index.html"), "<html></html>");
      expect(() => publishExtension(root, work)).toThrow(/package:extension first/);
      writeFileSync(join(work, `ontheclock-extension-${VERSION}.zip`), made);
      const info = publishExtension(root, work);
      const served = readFileSync(join(work, "dashboard", "extension", "ontheclock-extension.zip"));
      expect(served.equals(made)).toBe(true);
      expect(info.sha256).toBe(createHash("sha256").update(made).digest("hex"));
      expect(info.size).toBe(made.length);
      expect(info.source).toBe(extensionFingerprint(root));
      expect(
        JSON.parse(readFileSync(join(work, "dashboard", "extension", "extension.json"), "utf8")),
      ).toEqual(info);
      // The hand-install build: it has its key (Google sign-in) and the fingerprint, and it
      // is not the web store zip.
      const text = made.toString("latin1");
      expect(text).toContain(`Handcuff-${VERSION}/manifest.json`);
      // The folder the zip was made from: the pinned key, and the extension's fingerprint.
      const packaged = join(dist, "package", "extension");
      expect(JSON.parse(readFileSync(join(packaged, "manifest.json"), "utf8")).key).toMatch(
        /^MIIB/,
      );
      expect(readFileSync(join(packaged, "background.js"), "utf8")).toContain(info.source);
      expect(readInfo(info)).not.toBeNull();
      // Same source, same zip.
      execFileSync("node", ["scripts/package-extension.mjs"], {
        cwd: root,
        stdio: "ignore",
        timeout: 170_000,
      });
      expect(readFileSync(join(dist, `ontheclock-extension-${VERSION}.zip`)).equals(made)).toBe(
        true,
      );
    } finally {
      rmSync(work, { recursive: true, force: true });
    }
  }, 400_000);

  it("the image build runs the packaging, serves the hand-install zip and fails if it is missing", () => {
    const docker = readFileSync(resolve("..", "backend/Dockerfile"), "utf8");
    expect(docker).toContain("npm run package:extension");
    expect(docker).toContain("publish-extension.mjs");
    expect(docker).toContain("test -s dist/dashboard/extension/ontheclock-extension.zip");
    expect(docker).not.toContain("--webstore");
  });
});

describe("a hand-installed copy that is out of date", () => {
  const HOUR = 3_600_000;
  const MINE = "a".repeat(64);
  const NEWER = "b".repeat(64);

  function copy(over: Partial<FreshnessDeps>, remote: { value: string | null }) {
    const data: Record<string, unknown> = {};
    let now = 1_000 * HOUR;
    const badges: string[] = [];
    const f = new Freshness({
      local: {
        get: (keys) =>
          Promise.resolve(
            Object.fromEntries(keys.filter((k) => k in data).map((k) => [k, data[k]])),
          ),
        set: (items) => {
          Object.assign(data, JSON.parse(JSON.stringify(items)) as object);
          return Promise.resolve();
        },
      },
      now: () => now,
      builtSource: MINE,
      kind: "hand",
      fetchRemote: () => Promise.resolve(remote.value),
      accessStatus: () => Promise.resolve(200),
      setBadge: (text) => (badges.push(text), Promise.resolve()),
      ...over,
    });
    return { f, badges, advance: (ms: number) => (now += ms) };
  }

  it("says nothing at 23 hours, and at 25 shows '!' and tells how to update", async () => {
    const t = copy({}, { value: NEWER });
    expect(await t.f.check()).toEqual([]);
    t.advance(23 * HOUR);
    expect(await t.f.check()).toEqual([]);
    expect(t.badges.at(-1)).toBe("");
    t.advance(2 * HOUR);
    const lines = await t.f.check();
    expect(lines).toEqual([{ kind: "out-of-date", text: HAND_OUT_OF_DATE, link: "extension" }]);
    expect(HAND_OUT_OF_DATE).toBe(
      "A newer Handcuff is ready. Download it, replace the folder's contents, then press the round arrow on chrome://extensions.",
    );
    expect(t.badges.at(-1)).toBe("!");
  });

  it("says nothing when the server can't be reached", async () => {
    const t = copy({}, { value: null });
    await t.f.check();
    t.advance(30 * HOUR);
    expect(await t.f.check()).toEqual([]);
    expect(t.badges.at(-1)).toBe("");
  });

  it("never asks in a web store build", async () => {
    const t = copy({ builtSource: null }, { value: NEWER });
    await t.f.check();
    t.advance(100 * HOUR);
    expect(await t.f.check()).toEqual([]);
  });

  it("stops asking once the copy is the same as the server's", async () => {
    const remote = { value: NEWER as string | null };
    const t = copy({}, remote);
    await t.f.check();
    t.advance(30 * HOUR);
    expect((await t.f.check()).length).toBe(1);
    remote.value = MINE;
    expect(await t.f.check()).toEqual([]);
  });

  it("the home build keeps its own text", async () => {
    const t = copy({ kind: "home" }, { value: NEWER });
    await t.f.check();
    t.advance(25 * HOUR);
    const [line] = await t.f.check();
    expect(line?.text).toMatch(/Your PC should have updated it/);
    expect(line?.link).toBeUndefined();
  });

  it("reads the extension's fingerprint from the server's file, not the whole source's", async () => {
    const body = { source: "c".repeat(64), extension: NEWER };
    expect(remoteSource(body)).toBe("c".repeat(64));
    expect(remoteSource(body, "extension")).toBe(NEWER);
    expect(remoteSource({ source: "c".repeat(64) }, "extension")).toBeNull(); // an older server
    const server = { ok: true as const, url: "https://x", token: "" };
    const answer = { status: 200, ok: true, json: () => Promise.resolve(body) };
    expect(await fetchBuildId(server, () => Promise.resolve(answer), "extension")).toBe(NEWER);
  });
});

describe("the settings page waits for nobody", () => {
  it("waitFor sanity: the page renders in one pass", async () => {
    render(<GetExtensionApp origin="https://x.test" phone={false} fetch={fetchInfo} />);
    await waitFor(() =>
      expect(screen.getByText(new RegExp(`Version ${VERSION.replace(/\./g, "\\.")}`))).toBeTruthy(),
    );
  });
});
