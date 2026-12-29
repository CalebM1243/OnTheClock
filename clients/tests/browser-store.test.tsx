import { cleanup, render, screen } from "@testing-library/preact";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import { openStore } from "../src/site/browser-store";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.resetModules();
});

/** A stand-in `Storage`; `full` takes nothing new, but reads and removes. */
function storage(full = false, start: Record<string, string> = {}): Storage {
  const held = new Map(Object.entries(start));
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => {
      if (full) throw new Error("QuotaExceededError");
      held.set(key, value);
    },
    removeItem: (key: string) => void held.delete(key),
  } as Storage;
}

describe("the pages' storage", () => {
  it.each([
    [
      "blocked",
      () => {
        throw new Error("SecurityError");
      },
    ],
    ["null", () => null],
  ])("keeps what is written in memory when storage is %s", (_name, open) => {
    const { store, blocked } = openStore(open);
    expect(blocked).toBe(true);
    expect(store.getItem("a")).toBeNull();
    store.setItem("a", "1");
    expect(store.getItem("a")).toBe("1");
    store.removeItem("a");
    expect(store.getItem("a")).toBeNull();
  });

  it("reads what a full storage holds and keeps new writes in memory", () => {
    const { store, blocked } = openStore(() => storage(true, { old: "kept", gone: "x" }));
    expect(blocked).toBe(true);
    expect(store.getItem("old")).toBe("kept");
    store.setItem("old", "new");
    expect(store.getItem("old")).toBe("new");
    store.removeItem("gone");
    expect(store.getItem("gone")).toBeNull();
  });

  it("is the browser's own storage when that works, and leaves nothing behind", () => {
    const real = storage();
    const { store, blocked } = openStore(() => real);
    expect(blocked).toBe(false);
    store.setItem("a", "1");
    expect(real.getItem("a")).toBe("1");
    expect(real.getItem("ontheclock.probe")).toBeNull();
    store.removeItem("a");
    expect(real.getItem("a")).toBeNull();
  });
});

describe("the line about blocked storage", () => {
  const LINE = /Your browser blocks saved data/;

  async function header(page: "league" | "panel" | "practice" | "board", blocked: boolean) {
    if (blocked) {
      vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
        throw new Error("SecurityError");
      });
    }
    const { browserStore } = await import("../src/site/browser-store");
    const { PageHeader } = await import("../src/site/PageHeader");
    browserStore();
    render(<PageHeader page={page} />);
  }

  it.each(["league", "panel", "practice"] as const)("shows on the %s page", async (page) => {
    await header(page, true);
    expect(screen.getByText(LINE)).toBeTruthy();
  });

  it("is not on other pages", async () => {
    await header("board", true);
    expect(screen.queryByText(LINE)).toBeNull();
  });

  it("is not there when storage works", async () => {
    await header("league", false);
    expect(screen.queryByText(LINE)).toBeNull();
  });
});

const SRC = join(__dirname, "../src");
/** The files that may name the browser's storage: the helper, the ones that guard it
 * themselves before any page code runs, and the offline screen. The extension has its own. */
const ALLOWED = [
  "site/browser-store.ts",
  "site/theme.ts",
  "site/theme-init.js",
  "dashboard/public/offline.js",
  // Beside sw.js, with no modules: it reads one entry, inside a try.
  "dashboard/public/app-mode.js",
];

function files(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return files(path);
    return /\.(ts|tsx|js)$/.test(entry.name) ? [path] : [];
  });
}

describe("page code", () => {
  it("never reads localStorage itself", () => {
    const named = files(SRC).filter((path) => {
      const name = relative(SRC, path).replaceAll("\\", "/");
      if (name.startsWith("extension/") || ALLOWED.includes(name)) return false;
      const code = readFileSync(path, "utf8").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
      return /(?<![\w.])localStorage\b|window\.localStorage/.test(code);
    });
    expect(named.map((path) => relative(SRC, path))).toEqual([]);
  });
});

describe("the sign-in form with cookies blocked", () => {
  it("says Google sign-in can't work", async () => {
    vi.spyOn(navigator, "cookieEnabled", "get").mockReturnValue(false);
    vi.spyOn(window, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ google: true, signedIn: false })),
    );
    const { KeyForm } = await import("../src/site/KeyForm");
    render(<KeyForm wrongKey={false} onKey={() => undefined} />);
    expect(await screen.findByText(/Google sign-in can't work here/)).toBeTruthy();
  });
});
