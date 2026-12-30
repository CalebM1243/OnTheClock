/** A new person's first pages: finding the league, how an ESPN league gets here, and the
 * page of a league that hasn't drafted (their draft's date, their pick, who goes around it). */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { BoardOut, BoardPlayer } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { AroundPickCard } from "../src/league/AroundPick";
import { BeforeDraft, BeforeDraftTab } from "../src/league/BeforeDraft";
import { aroundPick, standInWords, loadDraftDay, SHOWN } from "../src/league/draft-day";
import { EspnSteps } from "../src/league/EspnSteps";
import { LeagueApp } from "../src/league/LeagueApp";
import { keepFirstYear } from "../src/league/more-facts";
import { loadChoice, saveChoice, type LeagueFetch } from "../src/league/load";
import { loadSetup, saveSetup } from "../src/site/league-setup";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const NOW = new Date(2027, 7, 15, 12).getTime();
const DAY_MS = 24 * 3600 * 1000;

class Store implements TextStore {
  readonly data = new Map<string, string>([
    ["ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN })],
  ]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const reply = (body: unknown, status = 200) =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

const player = (n: number, adp: number | null): BoardPlayer => ({
  adp,
  adpChange: null,
  adpGap: null,
  injury: null,
  bye: null,
  label: null,
  name: `Player ${String(n)}`,
  overallTier: 1,
  playerId: String(1000 + n),
  points: 200,
  position: "RB",
  positionTier: 1,
  team: "DAL",
  value: 100 - n,
  valueRank: n,
});

const BOARD = {
  adpDays: 1,
  historyDays: 3,
  players: Array.from({ length: 20 }, (_, i) => player(20 - i, 20 - i)),
  replacement: {},
  season: "2027",
  teams: 12,
  ppr: 1,
} as unknown as BoardOut;

const read = (more: object = {}) => ({
  league: {
    teams: 12,
    scoring: "ppr",
    lineup: "1qb",
    flex: 1,
    bench: 6,
    kicker: true,
    tePremium: 0,
    passTd: 4,
    draftType: "snake",
    budget: 200,
    slot: 3,
    draftDate: NOW + 13 * DAY_MS,
    drafted: false,
    ...more,
  },
  players: [],
});

/** A server that knows one Sleeper league; `more` is said of its settings. */
function server(more: object = {}) {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url) => {
    urls.push(url);
    if (url.includes("/keepers/sleeper/")) return reply(read(more));
    if (url.includes("/board")) return reply(BOARD);
    return reply({}, 404);
  };
  return { urls, fetch };
}

describe("the players around a pick", () => {
  const names = (slot: number | null): string[] => aroundPick(BOARD, slot).map((p) => p.name);

  it("starts one pick before the person's, earliest first", () => {
    expect(names(5)).toEqual([4, 5, 6, 7, 8, 9].map((n) => `Player ${String(n)}`));
  });

  it("is who goes first while there is no order, and the most valuable in an auction", () => {
    expect(names(0)[0]).toBe("Player 1");
    expect(names(null)[0]).toBe("Player 1");
    expect(names(0)).toHaveLength(SHOWN);
  });

  it("leaves out players without a usual pick, and is empty past the last one", () => {
    const board = { ...BOARD, players: [player(1, null), player(2, 9)] };
    expect(aroundPick(board, 0).map((p) => p.name)).toEqual(["Player 2"]);
    expect(names(40)).toEqual([]);
  });
});

describe("reading the league's draft", () => {
  const ask = (store: Store, fetch: LeagueFetch) =>
    loadDraftDay({
      fetch,
      serverUrl: "https://x.test",
      token: TOKEN,
      storage: store,
      now: () => NOW,
      league: { kind: "sleeper", id: LEAGUE, user: "me" },
    });

  it("fills in Your league, so the Board and Practice open on it", async () => {
    const store = new Store();
    const day = await ask(store, server().fetch);
    expect(day?.facts.dateMs).toBe(NOW + 13 * DAY_MS);
    expect(day?.setup.slot).toBe(3);
    expect(loadSetup(store)).toMatchObject({
      source: { kind: "sleeper", id: LEAGUE },
      teams: 12,
      slot: 3,
      settingsRead: true,
    });
  });

  it("leaves what the person set for this league as it is", async () => {
    const store = new Store();
    await ask(store, server().fetch);
    saveSetup(store, { ...loadSetup(store), slot: 9 });
    await ask(store, server().fetch);
    expect(loadSetup(store).slot).toBe(9);
  });

  it("keeps nothing when the league can't be read", async () => {
    const store = new Store();
    const before = [...store.data.keys()];
    expect(await ask(store, () => reply({}, 503))).toBeNull();
    expect([...store.data.keys()]).toEqual(before);
  });
});

describe("the page before a draft", () => {
  function page(fetch: LeagueFetch, more: Partial<Parameters<typeof BeforeDraft>[0]> = {}) {
    const store = more.storage ?? new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "casey", name: "Office" });
    const Page = more.tab === undefined ? BeforeDraft : BeforeDraftTab;
    return render(
      <Page
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        token={TOKEN}
        now={() => NOW}
        platform="sleeper"
        state={{ kind: "pre-draft", draftId: "9001" }}
        tab="week"
        leagueId={LEAGUE}
        espnId={null}
        {...more}
      />,
    );
  }
  const amber = (): (string | null)[] =>
    [...document.querySelectorAll('[data-kind="primary"]')].map((e) => e.textContent);

  it("says when and which pick in one row to the Draft page", async () => {
    page(server().fetch);
    const row = await screen.findByRole("link", { name: /Draft in 13 days, you pick 3rd/ });
    expect(row.getAttribute("href")).toBe("/app/");
    expect(amber()).toEqual([]);
    expect(screen.getByRole("link", { name: "Practice this draft" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Scouting your leaguemates" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Play it out" })).toBeNull();
  });

  it.each([
    ["lineup", "Your lineup opens after your draft"],
    ["waivers", "Waivers open after your draft"],
    ["trade", "Trades open after your draft"],
  ])("%s says when it opens, and leads to the draft", async (tab, heading) => {
    const onOpenTab = vi.fn();
    page(server().fetch, { tab, onOpenTab });
    screen.getByRole("heading", { name: heading });
    expect(await screen.findByText(/Your draft is in 13 days.*(AM|PM)/)).toBeTruthy();
    expect(amber()).toEqual(["Go to your draft"]);
    expect(screen.getByRole("link", { name: "Go to your draft" }).getAttribute("href")).toBe(
      "/app/",
    );
  });

  it("offers last season until it is known that there was none", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: LEAGUE, username: "casey", name: "Office" });
    const row = async () => {
      page(server().fetch, { storage: store });
      await screen.findByRole("link", { name: "League rules" });
      const there = screen.queryByRole("link", { name: "Last season" }) !== null;
      cleanup();
      return there;
    };
    expect(await row()).toBe(true);
    const said = { platform: "sleeper", leagueId: LEAGUE, undrafted: true } as const;
    const reader = { storage: store, token: TOKEN, platform: "sleeper", now: () => NOW } as const;
    for (const renewed of [{ renewedFrom: "11800" }, {}]) {
      keepFirstYear(reader, [{ ...said, ...renewed }]);
      expect(await row()).toBe(true);
    }
    keepFirstYear(reader, [{ ...said, renewedFrom: null }]);
    expect(await row()).toBe(false);
  });

  it("without a date the closed tabs say so", async () => {
    page(server({ draftDate: null }).fetch, { tab: "trade", onOpenTab: vi.fn() });
    expect(await screen.findByText(/Your draft has no date on Sleeper yet\./)).toBeTruthy();
    expect(amber()).toEqual(["Go to your draft"]);
  });

  it("without an order: the row says so", async () => {
    page(server({ slot: null }).fetch);
    expect(
      await screen.findByRole("heading", { name: "Draft in 13 days, order not set yet" }),
    ).toBeTruthy();
  });

  it("on the day: following the draft is the one amber button", async () => {
    page(server({ draftDate: NOW + 3 * 3600 * 1000 }).fetch);
    await screen.findByRole("heading", { name: "Draft today, you pick 3rd" });
    expect(amber()).toEqual(["Follow this league's draft"]);
    expect(
      screen.getByRole("link", { name: "Follow this league's draft" }).getAttribute("href"),
    ).toBe("/app/?draft=9001");
  });

  const MINUTE = 60 * 1000;
  const HOUR = 60 * MINUTE;
  const DAY = 24 * HOUR;
  it.each([
    ["21 days before", 21 * DAY, "Draft in 21 days", []],
    ["4 days before", 4 * DAY, "Draft in 4 days", []],
    ["just over an hour before", HOUR + MINUTE, "Draft today", ["Follow this league's draft"]],
    ["within the last hour", HOUR - MINUTE, "Draft today", ["Go to your draft"]],
    ["at the start", 0, "Starting now", ["Go to your draft"]],
    ["an hour after", -HOUR, "Not started yet", ["Go to your draft"]],
  ])("%s: the one amber button", async (_, ahead, heading, button) => {
    page(server({ draftDate: NOW + ahead }).fetch);
    await screen.findByRole("heading", { name: new RegExp(`^${heading}`) });
    expect(amber()).toEqual(button);
    // Practice stays one tap away, always as a small link.
    const practice = screen.getByRole("link", { name: "Practice this draft" });
    expect(practice.classList.contains("ots-asked")).toBe(true);
  });

  it("an ESPN draft that is on leads to the Draft page", async () => {
    render(
      <BeforeDraft
        serverUrl="https://x.test"
        storage={new Store()}
        fetch={() => reply({}, 503)}
        token={TOKEN}
        now={() => NOW}
        platform="espn"
        state={{ kind: "drafting", draftId: null }}
        tab="week"
        leagueId={null}
        espnId="123"
      />,
    );
    const go = await screen.findByRole("link", { name: "Go to your draft" });
    expect(go.getAttribute("href")).toBe("/app/");
  });

  it("without a date, or with nothing read, still leads to practice", async () => {
    page(server({ draftDate: null }).fetch);
    expect(await screen.findByText("No date set on Sleeper yet.")).toBeTruthy();
    await screen.findByRole("link", { name: "Practice this draft" });
    expect(screen.queryByRole("button", { name: "Add to calendar" })).toBeNull();
    cleanup();
    page(() => reply({}, 503));
    await screen.findByRole("heading", { name: "Not drafted yet" });
    await screen.findByRole("link", { name: "Practice this draft" });
  });

  it("an answer that never comes doesn't hold the page back", async () => {
    vi.useFakeTimers();
    page(() => new Promise(() => undefined));
    expect(screen.queryByRole("link", { name: "Practice this draft" })).toBeNull();
    await vi.advanceTimersByTimeAsync(3_100);
    expect(screen.getByRole("link", { name: "Practice this draft" })).toBeTruthy();
  });
});

describe("who usually goes around the pick", () => {
  async function around(fetch: LeagueFetch) {
    const storage = new Store();
    const day = await loadDraftDay({
      fetch,
      serverUrl: "https://x.test",
      token: TOKEN,
      storage,
      now: () => NOW,
      league: { kind: "sleeper", id: LEAGUE, user: "casey" },
    });
    render(<AroundPickCard fetch={fetch} serverUrl="https://x.test" token={TOKEN} day={day!} />);
  }

  it("shows who should be there at the first pick, and who is probably gone", async () => {
    await around(server().fetch);
    const card = await screen.findByRole("region", {
      name: "Who usually goes around your pick",
    });
    await within(card).findAllByRole("tab");
    const open = card.querySelector("[role=tabpanel]:not([data-off])") as HTMLElement;
    const [still, gone] = [...open.querySelectorAll("ul")].map((ul) => ul.textContent ?? "");
    expect(still).toContain("Player 2");
    expect(still).not.toContain("Player 1usual");
    expect(gone).toContain("Player 1");
    expect(screen.getByText("Usual pick")).toBeTruthy();
    expect(screen.getAllByText("usual pick")).not.toHaveLength(0); // for screen readers
  });

  it("without an order shows who usually goes first", async () => {
    await around(server({ slot: null }).fetch);
    expect(await screen.findByRole("heading", { name: "Who usually goes first" })).toBeTruthy();
  });
});

describe("the steps for an ESPN league", () => {
  it("on a computer: three steps, and the page looks again when the person comes back", () => {
    vi.useFakeTimers();
    const look = vi.fn();
    render(<EspnSteps onLook={look} phone={false} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByRole("link", { name: "Get the extension" })).toBeTruthy();
    window.dispatchEvent(new Event("focus"));
    expect(look).not.toHaveBeenCalled(); // just opened: nothing can have changed
    vi.advanceTimersByTime(6_000);
    window.dispatchEvent(new Event("focus"));
    document.dispatchEvent(new Event("visibilitychange"));
    expect(look).toHaveBeenCalledTimes(1); // one return, one look
    cleanup();
    vi.advanceTimersByTime(6_000);
    window.dispatchEvent(new Event("focus"));
    expect(look).toHaveBeenCalledTimes(1);
  });

  it("on a phone: sends the link instead of offering an install that can't work", () => {
    render(<EspnSteps onLook={() => undefined} phone />);
    expect(screen.getByRole("button", { name: "Send the link to my computer" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Get the extension" })).toBeNull();
  });
});

describe("finding the team", () => {
  const listed = (status: string, id = LEAGUE) => ({
    leagueId: id,
    name: `League ${id.slice(-2)}`,
    teams: 12,
    guillotine: false,
    status,
  });

  function app(sleeper: unknown[], espn: unknown[] = [], store = new Store()) {
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/users/")) return reply(sleeper);
      if (url.endsWith("/espn/leagues")) return reply(espn);
      return reply({}, 404);
    };
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => NOW} />);
    return store;
  }

  function find(user = "me"): void {
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: user } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
  }

  it("opens the only league by itself", async () => {
    const store = app([listed("pre_draft")]);
    find();
    await waitFor(() => expect(loadChoice(store)?.leagueId).toBe(LEAGUE));
    expect(await screen.findByRole("button", { name: "Switch league" })).toBeTruthy();
  });

  it("shows them all when there are several, and asks when the only one is over", async () => {
    const store = app([listed("pre_draft"), listed("in_season", "1180208371531350017")]);
    find();
    await screen.findByRole("heading", { level: 1, name: "Your leagues" });
    expect(loadChoice(store)).toBeNull();
    cleanup();
    const over = app([listed("complete")]);
    find();
    expect(
      (await screen.findByRole("list", { name: "Your Sleeper leagues" })).textContent,
    ).toContain("season over");
    expect(loadChoice(over)).toBeNull();
  });

  it("goes straight to an ESPN league the extension already sent", async () => {
    const store = app([], [{ leagueId: "1249989", season: 2027, readAt: "2027-08-15T10:00:00Z" }]);
    await waitFor(() => expect(store.getItem("ontheclock.league.espn.v1")).toBe("1249989"));
    expect(store.getItem("ontheclock.league.platform.v1")).toBe("espn");
  });

  it("stays with Sleeper once the person has started typing", async () => {
    const store = new Store();
    let answer: (value: unknown) => void = () => undefined;
    const fetch: LeagueFetch = (url) =>
      url.endsWith("/espn/leagues")
        ? new Promise((resolve) => {
            answer = (body) => {
              resolve({ status: 200, json: () => Promise.resolve(body) });
            };
          })
        : reply({}, 404);
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => NOW} />);
    const box = screen.getByLabelText("Your Sleeper username");
    fireEvent.input(box, { target: { value: "me" } });
    answer([{ leagueId: "1249989", season: 2027, readAt: "2027-08-15T10:00:00Z" }]);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.getByLabelText("Your Sleeper username")).toBe(box);
    expect(store.getItem("ontheclock.league.espn.v1")).toBeNull();
  });
});

describe("whose numbers the usual picks are", () => {
  it.each([
    [{ season: "2027", standsInFor: null }, null],
    [{ season: "2026", standsInFor: "2027" }, "By 2026 projections, until 2027's are out."],
    [
      { season: "2026", standsInFor: "2027", unread: true },
      "By 2026 projections, because 2027's couldn't be read.",
    ],
  ])("says so only when another season's stand in: %o", (more, words) => {
    expect(standInWords({ ...BOARD, ...more })).toBe(words);
  });
});
