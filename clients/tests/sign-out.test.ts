/** Sign-out: this phone's alerts first (at most 2 s), then the session, then the device. */
import { CARRY_KEY } from "../src/core/trade-carry";
import { TRADE_KEY } from "../src/league/trade-key";
import { EXTENSION_NOTE } from "../src/site/signed-in-note";
import { LATELY_PAGES_KEY } from "../src/site/lately-pages";
import { PROGRESS_KEY } from "../src/this-or-that/key";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { REMEMBERED_KEY, type TextStore } from "../src/dashboard/remembered";
import {
  FRONT_PEEK_KEY,
  DRAFT_ORDER_KEY,
  SAVED_LEAGUE_KEYS,
  SEEN_KEYS,
} from "../src/site/saved-league";
import { openStore } from "../src/site/browser-store";
import {
  PHONE_WAIT_MS,
  SIGNED_IN_NOTE,
  endSession,
  forgetOnDevice,
  removeThisPhone,
  signOutHere,
  type PushHolder,
} from "../src/site/sign-out";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
  keys(): string[] {
    return [...this.data.keys()];
  }
}

afterEach(() => vi.useRealTimers());

function holder(log: string[], opts: { sub?: boolean } = {}): PushHolder {
  const subscription = {
    endpoint: "https://push.example/abc",
    unsubscribe: () => {
      log.push("unsubscribe");
      return Promise.resolve(true);
    },
  };
  return {
    serviceWorker: {
      getRegistration: (scope: string) => {
        log.push(`scope ${scope}`);
        return Promise.resolve({
          pushManager: {
            getSubscription: () => Promise.resolve(opts.sub === false ? null : subscription),
          },
        });
      },
    },
  };
}

describe("removing this phone", () => {
  it("unsubscribes in time when the server never answers the phone call", async () => {
    const log: string[] = [];
    const send = ((_url: string, init?: RequestInit) =>
      new Promise<Response>((_done, fail) => {
        init?.signal?.addEventListener("abort", () => fail(new Error("aborted")));
      })) as unknown as typeof fetch;
    const started = Date.now();
    await removeThisPhone("", holder(log), send);
    expect(log).toContain("unsubscribe");
    expect(Date.now() - started).toBeLessThan(PHONE_WAIT_MS);
  });

  it("tells the server first, then drops the browser's own subscription", async () => {
    const log: string[] = [];
    const send = vi.fn((_url: string, init?: RequestInit) => {
      log.push("remove");
      expect(JSON.parse(init?.body as string)).toEqual({ endpoint: "https://push.example/abc" });
      expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer otc_k");
      return Promise.resolve(new Response("{}"));
    }) as unknown as typeof fetch;
    await removeThisPhone("otc_k", holder(log), send);
    expect(log).toEqual(["scope /app/", "remove", "unsubscribe"]);
  });

  it("still unsubscribes when the server can't be reached", async () => {
    const log: string[] = [];
    const send = (() => Promise.reject(new Error("offline"))) as unknown as typeof fetch;
    await removeThisPhone("", holder(log), send);
    expect(log).toContain("unsubscribe");
  });

  it("does nothing without a push subscription or a service worker", async () => {
    const send = vi.fn() as unknown as typeof fetch;
    await removeThisPhone("", holder([], { sub: false }), send);
    await removeThisPhone("", {}, send);
    expect(send).not.toHaveBeenCalled();
  });
});

describe("signing out", () => {
  it("forgets that someone here signed in, so the next person gets the front page", async () => {
    const store = new Store();
    store.setItem("ontheclock.front.signedin.v1", "1");
    await signOutHere(
      store,
      () => Promise.resolve(),
      () => Promise.resolve(),
    );
    expect(store.getItem("ontheclock.front.signedin.v1")).toBeNull();
  });

  it("says whether the server ended the session, and a refusal is not an end", async () => {
    const off = () => Promise.resolve();
    expect(await signOutHere(new Store(), off, off)).toBe(true);
    expect(await signOutHere(new Store(), () => Promise.reject(new Error("offline")), off)).toBe(
      false,
    );
    vi.stubGlobal("fetch", () => Promise.resolve(new Response("", { status: 503 })));
    await expect(endSession()).rejects.toThrow("503");
    vi.unstubAllGlobals();
  });

  it("ends the session even when the phone step hangs, after at most 2 s", async () => {
    vi.useFakeTimers();
    const store = new Store();
    const end = vi.fn(() => Promise.resolve());
    const done = signOutHere(store, end, () => new Promise<void>(() => undefined));
    await vi.advanceTimersByTimeAsync(PHONE_WAIT_MS - 1);
    expect(end).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(2);
    await done;
    expect(end).toHaveBeenCalledOnce();
  });

  it("ends the session when the phone step fails, and when the session call fails", async () => {
    const end = vi.fn(() => Promise.reject(new Error("offline")));
    await signOutHere(new Store(), end, () => Promise.reject(new Error("no")));
    expect(end).toHaveBeenCalledOnce();
  });

  it("forgets the league, the practice drafts and the whole remembered entry", () => {
    const store = new Store();
    for (const key of [...SAVED_LEAGUE_KEYS, REMEMBERED_KEY]) store.setItem(key, "x");
    store.setItem(REMEMBERED_KEY, JSON.stringify({ token: "otc_secret" }));
    store.setItem("somebody.else", "kept");
    forgetOnDevice(store);
    // The count of forgettings stays: it says nothing about anyone.
    expect([...store.data.keys()]).toEqual(["somebody.else", "ontheclock.forgotten.v1"]);
    expect(SAVED_LEAGUE_KEYS).toContain("ontheclock.practice.v1");
    expect(SAVED_LEAGUE_KEYS).toContain("ontheclock.practice.hand.v1");
  });
});

describe("keys named after a league, a draft or a season", () => {
  const kept = [
    "otc.news-seen.espn.11111111",
    "otc.headlines-seen.sleeper.1",
    "otc.lately.seen.espn.11111111",
    "ontheclock.playoffpool.2026",
    "otc.next-picks.open",
  ];

  it("go with the person", () => {
    const store = new Store();
    for (const key of [...kept, "otc.somebody.else"]) store.setItem(key, "x");
    forgetOnDevice(store);
    expect(store.keys().sort()).toEqual(["ontheclock.forgotten.v1", "otc.somebody.else"]);
  });

  it("go from the browser's own storage, and from memory when it won't save", () => {
    for (const real of [localStorage, null]) {
      localStorage.clear();
      const { store } = openStore(() => real);
      for (const key of kept) store.setItem(key, "x");
      expect([...store.keys()].sort()).toEqual([...kept].sort());
      forgetOnDevice(store);
      expect(store.keys()).toEqual(["ontheclock.forgotten.v1"]);
    }
    localStorage.clear();
  });
});

/** Browser-storage keys that hold nothing about a person (a setting of the page itself). */
const HARMLESS: readonly string[] = [
  // Whether the draft night plan card is folded: a view choice.
  "ot:plan-folded",
  // An event of the page, not a key.
  "ot:plan-changed",
  // Addresses of pages opened lately on this device, for Everything's row.
  "ontheclock.opened.v1",
  // Addresses of pages pinned on this device (#2536): no league or name in them.
  "ontheclock.pinned.v1",
  // Sleeper's public list of players, for hosting a draft (#2236).
  "ontheclock.host.players.v1",
  // How many broken-page reports were sent today (#1345): a date and a number.
  "ontheclock.pageErrors.v1",
  // "Likely picks" over the draft board switched off (#3232): the word "off".
  "ontheclock.likely-picks",
  // Team names starred on this device: words from our own list (#2235).
  "ontheclock.teamnames.v1",
  // Tab session storage: the practice form's own choices, gone when the tab closes.
  "ontheclock.practice.before-sign-in.v1",
  // Tab session storage: a draft of a past year, a game against the computer (#3108).
  "ontheclock.past-year.v1",
  // The colour choice says nothing about who used the browser.
  "ontheclock.theme.v1",
  // The open League tab's name over a sign-in (session storage), and the storage probe.
  "ontheclock.league.return",
  "ontheclock.probe",
  // How many times a person was forgotten here: other windows compare it.
  "ontheclock.forgotten.v1",
  // Whether this device buzzes or sounds on a turn (#1346), and a choice about share
  // pictures on it (#1179): about the device, not a league.
  "ontheclock.turnsignal.v1",
  // How large the person made the window that keeps on top.
  "ontheclock.ontop.v1",
  // The voice the week recap is read in (#1106): plain, dry or warm.
  "ontheclock.recap-voice",
  "ontheclock.share.leave-out.v1",
  // "Not now" on the keep-it-on-your-phone card (#1192): about the phone.
  "ontheclock.add-to-phone.v1",
  // How far down the page was as it was reloaded (session storage).
  "ontheclock.place",
  // Tab session storage: that a lost page part was already tried again once.
  "ontheclock.league.moreReloaded",
  // Tab session storage: how far down a page was, for the way back.
  "ontheclock.place",
  // How this device likes it: a name left off shared pictures, and the sound for a turn.
  "ontheclock.share.leave-out.v1",
  "ontheclock.turnsignal.v1",
  // The day What's new was last opened on this device (#1349): about the page, not a league.
  "ontheclock.whatsnew.v1",
  // Which order the Board page lists players in: a view choice, not a league.
  "ontheclock.board.order.v1",
  // Fingerprints of the name sets drawn and how often (the draft order draw): no names.
  "ontheclock.draft-order.counts.v1",
  "ontheclock.board.kind.v1",
  // List or side by side on the Board: a view choice (#2954).
  "ontheclock.board.side.v1",
  // Whether the average picks had moves to show (#3155): nothing of the account.
  "ontheclock.board.movers.v1",
  // The number on the app's icon: sign-out empties its jobs; the switch is this device's.
  "ontheclock.badge.v1",
  // Whether this device's TV screens sound a pick: about the device (#2717).
  "ontheclock.tvsound.v1",
  // Who is it? results (#2880): a game's guesses and streak, not account data.
  "ontheclock.whoisit.v1",
];

describe("every browser key", () => {
  it("is cleared on sign-out or on the short list of harmless ones", () => {
    const found = new Set<string>();
    const walk = (dir: string): void => {
      for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (statSync(path).isDirectory()) {
          // The extension keeps its own settings in the browser's extension storage.
          if (path.replace(/\\/g, "/").endsWith("src/extension")) continue;
          walk(path);
        } else if (/\.tsx?$/.test(name) && name !== "api.gen.ts") {
          for (const m of readFileSync(path, "utf8").matchAll(
            // A key made with a league's id or a year ends where that is put in.
            /["'`]((?:ontheclock|otc)\.[A-Za-z0-9.-]+|ot:[a-z-]+)(?:["'`]|\$\{)/g,
          ))
            if (m[1] !== undefined) found.add(m[1]);
        }
      }
    };
    walk(resolve("src"));
    const cleared = new Set([
      ...SAVED_LEAGUE_KEYS,
      FRONT_PEEK_KEY,
      DRAFT_ORDER_KEY,
      LATELY_PAGES_KEY,
      REMEMBERED_KEY,
      SIGNED_IN_NOTE,
      // The tab's own store, emptied of it by signing out (trade-kept.test.tsx).
      TRADE_KEY,
      CARRY_KEY,
      PROGRESS_KEY,
      EXTENSION_NOTE,
      ...HARMLESS,
    ]);
    const left = [...found].filter((key) => !cleared.has(key) && !SEEN_KEYS.test(key));
    expect(left.sort()).toEqual([]);
    expect(found.size).toBeGreaterThan(10);
  });
});
