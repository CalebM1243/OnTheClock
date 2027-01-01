/** The cheat sheet kept on the phone (#1985): the page, where it lies, the button, the worker's
 * answer and what removes it. */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { keptHtml, type KeptSheet } from "../src/cheatsheet/kept-sheet";
import { KeepSheet, type Keeper } from "../src/cheatsheet/KeepSheet";
import type { Row, Window } from "../src/cheatsheet/sheet";
import {
  dropKeptSheet,
  keepSheet,
  keptSheetMade,
  MADE_HEADER,
  SHEET_CACHE,
  SHEET_PATH,
} from "../src/site/kept-sheet-store";
import { clearSavedLeague } from "../src/site/saved-league";

const PUBLIC = join(import.meta.dirname, "../src/dashboard/public");
const read = (file: string): string => readFileSync(join(PUBLIC, file), "utf8");

const row = (name: string, more: Partial<Row> = {}): Row => ({
  id: name,
  name,
  position: "RB",
  team: "DET",
  value: 10,
  points: 200,
  price: null,
  bidUpTo: null,
  adp: 1,
  ...more,
});

const WINDOW: Window = {
  pickNo: 3,
  round: 1,
  roundPick: 3,
  basis: "model",
  targets: [row("Ann Runner")],
  ifFalls: [],
};

const SHEET: KeptSheet = {
  title: "Sunday Crew, pick 3",
  facts: ["12 teams, 15 rounds, snake"],
  made: "Saturday, August 28, 2027 at 6:10 PM",
  auction: false,
  groups: [
    {
      position: "RB",
      tiers: [{ number: 1, rows: [row("Ann Runner")] }],
      out: [row("Hurt Back", { injury: "IR" })],
    },
  ],
  windows: [WINDOW],
  placed: [],
  notes: [],
  file: { name: "handcuff-cheat-sheet-2027-08-28.csv", text: 'Rank,Player\r\n1,Ann "A"\r\n' },
  markOf: (r) => (r.name === "Ann Runner" ? "target" : undefined),
};

describe("the page that is kept", { timeout: 5000 }, () => {
  it("saves the spreadsheet from the kept page itself, with no script", () => {
    const page = new DOMParser().parseFromString(keptHtml(SHEET), "text/html");
    const link = page.querySelector("a[download]");
    expect(link?.textContent).toBe("Save as a spreadsheet");
    expect(link?.getAttribute("download")).toBe(SHEET.file.name);
    const data = link?.getAttribute("href")?.replace("data:text/csv;charset=utf-8,", "") ?? "";
    expect(decodeURIComponent(data)).toBe(SHEET.file.text);
    expect(page.querySelector("script")).toBeNull();
  });
  it("has the title, when it was made, the picks, the tiers and the marks", () => {
    const html = keptHtml(SHEET);
    expect(html).toContain("Sunday Crew, pick 3");
    expect(html).toContain("Made Saturday, August 28, 2027 at 6:10 PM");
    expect(html).toContain("1.03 <small>#3</small>");
    expect(html).toContain('<b aria-label="on my list">★</b> Ann Runner');
    expect(html).toContain("<h3>Tier 1</h3>");
    expect(html).toContain("Hurt Back <small>DET (IR)</small>");
    expect(html).not.toContain("$");
  });

  it("writes an auction's prices and no picks", () => {
    const html = keptHtml({
      ...SHEET,
      auction: true,
      windows: [],
      groups: [
        {
          position: "RB",
          tiers: [{ number: 1, rows: [row("A", { price: 40, bidUpTo: 45 })] }],
          out: [],
        },
      ],
    });
    expect(html).toContain("<em>$40–$45</em>");
    expect(html).not.toContain("Your picks");
  });

  it("escapes every name", () => {
    const html = keptHtml({
      ...SHEET,
      title: "<b>Us & Them</b>",
      groups: [{ position: "RB", tiers: [{ number: 1, rows: [row("<img src=x>")] }], out: [] }],
    });
    expect(html).toContain("&lt;b&gt;Us &amp; Them&lt;/b&gt;");
    expect(html).toContain("&lt;img src=x&gt;");
    expect(html).not.toContain("<img");
  });

  it("holds with no tiers, and has no script or outside address", () => {
    const empty = keptHtml({ ...SHEET, groups: [], windows: [] });
    expect(empty).toContain("Sunday Crew");
    for (const html of [keptHtml(SHEET), empty]) {
      expect(html).not.toMatch(/<script|<link|<img|https?:|\/\/|url\(|@import| on[a-z]+=/i);
    }
  });
});

/** A browser's caches, in memory. */
function fakeCaches() {
  const all = new Map<string, Map<string, Response>>();
  const store = {
    keys: () => Promise.resolve([...all.keys()]),
    delete: (name: string) => Promise.resolve(all.delete(name)),
    open: (name: string) => {
      const kept = all.get(name) ?? new Map<string, Response>();
      all.set(name, kept);
      return Promise.resolve({
        put: (path: string, answer: Response) => Promise.resolve(void kept.set(path, answer)),
        match: (path: string) => Promise.resolve(kept.get(path)?.clone()),
      });
    },
  };
  return { store: store as unknown as CacheStorage, all };
}

describe("where it lies", () => {
  it("keeps one sheet, says when it was made, and forgets it", async () => {
    const { store, all } = fakeCaches();
    expect(await keptSheetMade(store)).toBeNull();
    const at = new Date("2027-08-28T23:10:00Z");
    await keepSheet("<p>one</p>", new Date(0), store);
    await keepSheet("<p>two</p>", at, store);
    expect(all.get(SHEET_CACHE)?.size).toBe(1);
    expect(await all.get(SHEET_CACHE)?.get(SHEET_PATH)?.clone().text()).toBe("<p>two</p>");
    expect(await keptSheetMade(store)).toEqual(at);
    await dropKeptSheet(store);
    expect(await keptSheetMade(store)).toBeNull();
  });

  it("goes when the person is forgotten here", () => {
    const deleted = vi.fn(() => Promise.resolve(true));
    vi.stubGlobal("caches", { delete: deleted });
    clearSavedLeague({ getItem: () => null, setItem: () => undefined }, null);
    expect(deleted).toHaveBeenCalledWith(SHEET_CACHE);
    vi.unstubAllGlobals();
  });

  it("is spelled the same in the worker and the No signal screen", () => {
    for (const file of ["sw.js", "offline.js"]) expect(read(file)).toContain(`"${SHEET_CACHE}"`);
    expect(read("offline.js")).toContain(`"${SHEET_PATH}"`);
    expect(read("offline.js")).toContain(`"${MADE_HEADER}"`);
    expect(read("offline.html")).toContain(`href="${SHEET_PATH}"`);
    expect(SHEET_CACHE.startsWith("otc-offline-")).toBe(false);
  });
});

describe("the button", { timeout: 10_000 }, () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  /** A screen narrower than the white sheet's: a phone. */
  const onAPhone = () =>
    vi.spyOn(window, "matchMedia").mockReturnValue({ matches: false } as MediaQueryList);

  function browser(): Keeper & { register: ReturnType<typeof vi.fn> } {
    const register = vi.fn(() => Promise.resolve());
    return {
      register,
      caches: fakeCaches().store,
      workers: { register, ready: Promise.resolve() } as unknown as Keeper["workers"],
    };
  }

  it("keeps the sheet, says so, and removes it", async () => {
    onAPhone();
    const b = browser();
    const page = vi.fn(() => "<p>sheet</p>");
    render(<KeepSheet page={page} browser={b} />);
    fireEvent.click(await screen.findByRole("button", { name: "Keep on this phone" }));
    await screen.findByText(/Kept on this phone, made .*\. Open it once on draft day to check\./);
    expect(b.register).toHaveBeenCalledWith("../sw.js", { scope: "../" });
    expect(await keptSheetMade(b.caches)).not.toBeNull();
    expect(screen.getByRole("button", { name: "Update" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    await screen.findByRole("button", { name: "Keep on this phone" });
    expect(await keptSheetMade(b.caches)).toBeNull();
  });

  it("calls a wide screen this device", async () => {
    render(<KeepSheet page={() => "<p>sheet</p>"} browser={browser()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Keep on this device" }));
    await screen.findByText(/Kept on this device, made /);
  });

  it("says so when the browser won't keep it", async () => {
    onAPhone();
    const b = browser();
    b.register.mockReturnValue(Promise.reject(new Error("no")));
    render(<KeepSheet page={() => ""} browser={b} />);
    fireEvent.click(await screen.findByRole("button", { name: "Keep on this phone" }));
    await screen.findByText("This browser couldn't keep it. Print it instead.");
  });

  it("is not there without a worker, or where storage is refused", async () => {
    render(<KeepSheet page={() => ""} browser={null} />);
    const refused = browser();
    const caches = { keys: () => Promise.reject(new Error("private")) } as unknown as CacheStorage;
    render(<KeepSheet page={() => ""} browser={{ ...refused, caches }} />);
    await waitFor(() => expect(screen.queryByRole("button")).toBeNull());
  });
});

/** sw.js with a stand-in network and caches: what it answers at the kept sheet's address. */
function worker(kept: Record<string, Record<string, Response>>) {
  const handlers = new Map<string, (event: any) => void>();
  const names = new Set([...Object.keys(kept), "otc-offline-old"]);
  const caches = {
    open: (name: string) =>
      Promise.resolve({
        match: (url: string) => Promise.resolve(kept[name]?.[url]?.clone()),
        addAll: () => Promise.resolve(),
      }),
    keys: () => Promise.resolve([...names]),
    delete: (name: string) => Promise.resolve(names.delete(name)),
  };
  const fetch = vi.fn();
  const self = {
    registration: { scope: "https://s/app/" },
    clients: { claim: () => Promise.resolve() },
    addEventListener: (type: string, f: (event: any) => void) => void handlers.set(type, f),
  };
  // eslint-disable-next-line @typescript-eslint/no-implied-eval
  new Function("self", "caches", "fetch", read("sw.js"))(self, caches, fetch);
  const ask = (url: string, mode = "navigate"): Promise<Response> => {
    let answer: Promise<Response> | undefined;
    handlers.get("fetch")?.({
      request: { url, method: "GET", mode },
      respondWith: (p: Promise<Response>) => (answer = p),
      waitUntil: () => undefined,
    });
    if (answer === undefined) throw new Error(`untouched: ${url}`);
    return answer;
  };
  const update = async (): Promise<void> => {
    let work: Promise<unknown> = Promise.resolve();
    handlers.get("activate")?.({ waitUntil: (p: Promise<unknown>) => (work = p) });
    await work;
  };
  return { ask, update, fetch, names };
}

const SCREEN = "otc-offline-";
const cacheName = /const CACHE = "([^"]+)"/.exec(read("sw.js"))?.[1] ?? SCREEN;
const URL_OF = "https://s/app/kept-sheet.html";

describe("the worker", () => {
  const sheet = { [SHEET_CACHE]: { [URL_OF]: new Response("<p>my sheet</p>") } };

  it("answers from the cache only, with rules that let nothing load", async () => {
    const w = worker(sheet);
    for (const url of [URL_OF, `${URL_OF}#RB`, `${URL_OF}?x=1`]) {
      const answer = await w.ask(url);
      expect(answer.status).toBe(200);
      expect(await answer.text()).toBe("<p>my sheet</p>");
      expect(answer.headers.get("Content-Security-Policy")).toBe(
        "default-src 'none'; style-src 'unsafe-inline'",
      );
    }
    expect((await w.ask(URL_OF, "cors")).status).toBe(200);
    expect(w.fetch).not.toHaveBeenCalled();
  });

  it("shows the No signal screen with nothing kept", async () => {
    const screenPage = { "https://s/app/offline.html": new Response("<h1>No signal</h1>") };
    const answer = await worker({ [cacheName]: screenPage }).ask(URL_OF);
    expect(answer.status).toBe(404);
    expect(await answer.text()).toContain("No signal");
    expect((await worker({}).ask(URL_OF)).status).toBe(404);
  });

  it("keeps the sheet through an update", async () => {
    const w = worker(sheet);
    await w.update();
    expect([...w.names]).toEqual([SHEET_CACHE]);
    expect(await (await w.ask(URL_OF)).text()).toBe("<p>my sheet</p>");
  });
});

describe("the No signal screen", () => {
  async function screenWith(made: string | null) {
    const page = new DOMParser().parseFromString(read("offline.html"), "text/html");
    document.body.replaceChildren(...page.body.childNodes);
    const onLoad: (() => void)[] = [];
    const answer =
      made === null ? undefined : new Response("", { headers: { [MADE_HEADER]: made } });
    const window = {
      addEventListener: (type: string, f: () => void) => void (type === "load" && onLoad.push(f)),
      caches: { open: () => Promise.resolve({ match: () => Promise.resolve(answer) }) },
    };
    // eslint-disable-next-line @typescript-eslint/no-implied-eval
    new Function("window", "document", "localStorage", "setInterval", read("offline.js"))(
      window,
      document,
      { getItem: () => null },
      () => 0,
    );
    onLoad.forEach((run) => run());
    await new Promise((done) => setTimeout(done, 0));
    return document.querySelector<HTMLAnchorElement>("[data-sheet]")!;
  }

  it("offers the kept sheet with when it was made", async () => {
    const link = await screenWith("2027-08-28T12:10:00Z");
    expect(link.hidden).toBe(false);
    expect(link.getAttribute("href")).toBe(SHEET_PATH);
    expect(link.textContent).toMatch(/Open your cheat sheet\s*made Aug 28, /);
  });

  it("offers nothing when none is kept", async () => {
    expect((await screenWith(null)).hidden).toBe(true);
  });
});
