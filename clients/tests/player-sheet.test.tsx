/** The player view: a row's picture opens it, on every League tab the same way. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlayerView } from "../src/core/api.gen";
import type { LeagueFetch, Platform } from "../src/league/load";
import { Half } from "../src/league/PlayerRow";
import { browserTabHistory, type TabHistory } from "../src/league/tab-history";
import { PlayerOpener, Tap } from "../src/player/Tap";
import { takeTradeWish } from "../src/player/trade-wish";
import { loggedWeeks } from "../src/player/GameLog";
import { agoWords, latestWords } from "../src/player/latest";
import { dots } from "../src/player/SteadyStrip";
import { weeksOf } from "../src/player/WeekBars";

const HIM = { playerId: "77", name: "Ann Runner", position: "RB", team: "DET", injury: null };
const OPEN = { name: "Ann Runner, player details" };

const VIEW: PlayerView = {
  opponents: {},
  playerId: "77",
  status: "yours",
  owner: "My Team",
  closed: null,
  restPoints: 24.6,
  restWeeks: 2,
  bodyPart: "Knee",
  byeWeek: 3,
  matchup: {
    opponent: "GB",
    home: false,
    kickoff: "2026-10-04T17:00:00Z",
    started: false,
    over: false,
    scored: null,
    scoredAt: null,
  },
  games: [
    { week: 1, points: 21.4, bye: false },
    { week: 2, points: null, bye: false },
    { week: 3, points: null, bye: true },
    { week: 4, points: null, bye: false },
  ],
  season: { games: 1, points: 21.4, perGame: 21.4, rank: 4, ranked: 80 },
  ahead: {
    week: 4,
    player: {
      ...HIM,
      injury: "Questionable",
      projected: 13.2,
      perGame: 13,
      counted: null,
      averaged: false,
      statusChanged: false,
      updatedAt: null,
    },
    status: "yours",
    inReserve: false,
    owner: "My Team",
    addable: null,
    weeks: [
      { week: 4, points: 13.2 },
      { week: 5, points: 12.1 },
      { week: 6, points: 12.5 },
    ],
    thisWeekSource: "Sleeper's projection for this week",
    laterWeeksSource: "Sleeper's season projection per game (from Sleeper alone)",
    notes: [],
    projectionsAt: null,
  },
};
const FREE: PlayerView = {
  ...VIEW,
  status: "free",
  owner: null,
  ahead: { ...VIEW.ahead!, status: "free", owner: null, addable: "now" },
};
const TAKEN: PlayerView = { ...VIEW, status: "taken", owner: "Punt Intended" };

function answers(...replies: readonly unknown[]) {
  let n = 0;
  return vi.fn<LeagueFetch>(() => {
    const reply = replies[Math.min(n++, replies.length - 1)];
    return Promise.resolve(
      typeof reply === "number"
        ? { status: reply, json: () => Promise.resolve({}) }
        : { status: 200, json: () => Promise.resolve(reply) },
    );
  });
}

const store = (data: Record<string, string>) => ({ getItem: (key: string) => data[key] ?? null });
const SLEEPER = store({
  "ontheclock.league.v1": JSON.stringify({ leagueId: "1190000000000000500", username: "me" }),
});

interface Options {
  readonly fetch?: LeagueFetch;
  readonly platform?: Platform;
  readonly view?: string;
  readonly storage?: { getItem(key: string): string | null };
  readonly tabHistory?: TabHistory;
}

async function open(options: Options = {}) {
  const onOpenTab = vi.fn();
  render(
    <PlayerOpener
      serverUrl="https://x.test"
      storage={options.storage ?? SLEEPER}
      fetch={options.fetch ?? answers(VIEW)}
      token="k"
      platform={options.platform ?? "sleeper"}
      view={options.view ?? "week"}
      tabHistory={options.tabHistory}
      onOpenTab={onOpenTab}
    >
      <Tap player={HIM} />
    </PlayerOpener>,
  );
  const button = screen.getByRole("button", OPEN);
  button.focus();
  fireEvent.click(button);
  const sheet = await screen.findByRole("dialog", { name: "Ann Runner" });
  return { button, sheet, onOpenTab };
}

afterEach(cleanup);

describe("a rostered player we have no numbers for", () => {
  it("says who he is, and that defenders aren't rated (issue #1599)", async () => {
    const view: PlayerView = {
      ...TAKEN,
      ahead: null,
      season: null,
      games: [],
      restPoints: null,
      restWeeks: 0,
      bodyPart: null,
      unrated: { position: "LB", team: "DEN" },
    };
    const { sheet } = await open({ fetch: answers(view) });
    await within(sheet).findByText("Handcuff doesn't rate defenders.");
    within(sheet).getByText("LB");
    within(sheet).getByText("DEN");
    within(sheet).getByText("On Punt Intended");
  });
});

describe("the picture that opens him", () => {
  it("is only a picture where nothing opens him, or his id is not known", () => {
    render(<Tap player={HIM} />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("stands in a row's half, and never asks the server before it is tapped", () => {
    const fetch = answers(VIEW);
    render(
      <PlayerOpener
        serverUrl=""
        storage={SLEEPER}
        fetch={fetch}
        token=""
        platform="sleeper"
        view="lineup"
        onOpenTab={vi.fn()}
      >
        <Half player={HIM} text="Start Ann Runner" />
        <Half player={{ ...HIM, playerId: "" }} text="Sit nobody" out />
      </PlayerOpener>,
    );
    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe("the player view", () => {
  it("shows what the row knows while it waits, then the numbers", async () => {
    let send: (body: unknown) => void = () => undefined;
    const body = new Promise((resolve) => (send = resolve));
    const { sheet } = await open({
      fetch: () => Promise.resolve({ status: 200, json: () => body }),
    });
    expect(sheet.textContent).toContain("DET");
    expect(within(sheet).getByText("Reading his numbers…")).toBeTruthy();
    send(VIEW);
    await within(sheet).findByText("On your team");
    expect(sheet.textContent).toContain("Questionable · Knee");
    const tiles = [...sheet.querySelectorAll(".otv-tile")].map((t) =>
      t.textContent.replace(/\s+/g, " ").trim(),
    );
    expect(tiles[0]).toMatch(/^This week13\.2 at GB \w{3} \d/);
    expect(tiles[1]).toBe("Weeks 5–624.6 expected");
    expect(tiles[2]).toBe("This seasonRB4 21.4 a game");
    expect(sheet.textContent).toContain(
      "This week: Sleeper's projection. Later weeks: Sleeper's season projection per game.",
    );
  });

  it("asks for him in the league that is open", async () => {
    const fetch = answers(VIEW);
    await open({ fetch });
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(fetch.mock.calls[0]![0]).toBe(
      "https://x.test/api/v1/sleeper/leagues/1190000000000000500/players/77?user=me",
    );
  });

  it("uses the first ESPN league when none was chosen here", async () => {
    const league = { leagueId: "123", season: 2026, readAt: "2026-10-01T00:00:00Z" };
    const fetch = answers([league], VIEW);
    const { sheet } = await open({ fetch, platform: "espn", storage: store({}) });
    await within(sheet).findByText("On your team");
    expect(fetch.mock.calls[1]![0]).toBe("https://x.test/api/v1/espn/leagues/123/players/77");
  });

  it("asks for him in a Yahoo league without a name", async () => {
    const fetch = answers(VIEW);
    const leagueId = "461000006288";
    const storage = store({ "ontheclock.league.yahoo.v1": JSON.stringify({ leagueId }) });
    const { sheet } = await open({ fetch, platform: "yahoo", storage });
    await within(sheet).findByText("On your team");
    expect(fetch.mock.calls[0]![0]).toBe(
      `https://x.test/api/v1/yahoo/leagues/${leagueId}/players/77`,
    );
  });

  it("closes with its button, Escape and the shade, and gives focus back", async () => {
    const { button, sheet } = await open();
    fireEvent.click(within(sheet).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(button));
    for (const close of [
      (el: HTMLElement) => fireEvent(el, new Event("cancel", { cancelable: true })),
      (el: HTMLElement) => fireEvent.click(el),
    ]) {
      fireEvent.click(button);
      close(await screen.findByRole("dialog"));
      expect(screen.queryByRole("dialog")).toBeNull();
    }
  });

  it("moves away first where the device animates, and then does what was asked, once", async () => {
    let over: () => void = () => undefined;
    const finished = new Promise<void>((done) => (over = done));
    const running = vi.fn(() => [{ finished }] as unknown as Animation[]);
    Element.prototype.getAnimations = running;
    try {
      const { sheet, onOpenTab } = await open();
      fireEvent.click(await within(sheet).findByRole("button", { name: "Your lineup" }));
      expect(sheet.hasAttribute("data-leaving")).toBe(true);
      fireEvent.click(within(sheet).getByRole("button", { name: "Close" }));
      fireEvent(sheet, new Event("cancel", { cancelable: true }));
      expect(screen.queryByRole("dialog")).toBe(sheet);
      expect(onOpenTab).not.toHaveBeenCalled();
      over();
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      expect(onOpenTab.mock.calls).toEqual([["lineup"]]);
      expect(running).toHaveBeenCalledTimes(1);
    } finally {
      Reflect.deleteProperty(Element.prototype, "getAnimations");
    }
  });

  it("is closed by the phone's Back button, which leaves the tab alone", async () => {
    const page = new EventTarget() as unknown as Window & EventTarget;
    const entries: unknown[] = [{ "ontheclock-league-tab": "lineup" }];
    const history = {
      get state() {
        return entries.at(-1);
      },
      pushState: (state: unknown) => void entries.push(state),
      replaceState: () => undefined,
      back: () => {
        entries.pop();
        page.dispatchEvent(Object.assign(new Event("popstate"), { state: entries.at(-1) }));
      },
    };
    const tabHistory = browserTabHistory(Object.assign(page, { history }));
    const tabs: unknown[] = [];
    tabHistory.listen((tab) => tabs.push(tab));
    const { sheet, button, onOpenTab } = await open({ tabHistory });
    expect(entries).toHaveLength(2);
    history.back();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    // Closed by its own button, the entry goes too; a tab is opened only after that.
    fireEvent.click(button);
    const again = await screen.findByRole("dialog");
    fireEvent.click(await within(again).findByRole("button", { name: "Your lineup" }));
    await waitFor(() => expect(onOpenTab).toHaveBeenCalledWith("lineup"));
    expect(entries).toHaveLength(1);
    expect(tabs).toEqual(["lineup", "lineup"]);
    expect(sheet.isConnected).toBe(false);
  });

  it("is closed by Back off the League page too, which stays on the page", async () => {
    await open();
    window.history.back();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("offers the ways on that fit who has him and where you are", async () => {
    const buttons = async (view: PlayerView, tab: string): Promise<string[]> => {
      const { sheet } = await open({ fetch: answers(view), view: tab });
      await within(sheet).findByText("Points each week", { selector: "h3" });
      const found = [...sheet.querySelectorAll(".otv-actions > *")].map((b) => b.textContent);
      cleanup();
      return found;
    };
    expect(await buttons(VIEW, "week")).toEqual(["Your lineup", "Find a trade", "Compare"]);
    expect(await buttons(VIEW, "lineup")).toEqual(["Find a trade", "Compare"]);
    expect(await buttons(TAKEN, "trade")).toEqual(["Compare"]);
    expect(await buttons(FREE, "week")).toEqual([
      "Open your team on Sleeper",
      "See him on Waivers",
      "Compare",
    ]);
    const locked = { ...FREE, ahead: { ...FREE.ahead!, addable: "no" as const } };
    expect(await buttons(locked, "waivers")).toEqual(["Compare"]);
  });

  it("hands him to the Trades tab, once", async () => {
    const { sheet, onOpenTab } = await open({ fetch: answers(TAKEN) });
    await within(sheet).findByText("On Punt Intended");
    fireEvent.click(within(sheet).getByRole("button", { name: "Find a trade" }));
    expect(onOpenTab).toHaveBeenCalledWith("trade");
    expect(takeTradeWish()).toEqual({ kind: "get", playerId: "77", name: "Ann Runner" });
    expect(takeTradeWish()).toBeNull();
  });

  it("shows a player who is out as out, with why, and never a 0", async () => {
    const out: PlayerView = {
      ...VIEW,
      ahead: {
        ...VIEW.ahead!,
        player: { ...VIEW.ahead!.player, injury: "Out" },
        weeks: [{ week: 4, points: 0 }, ...VIEW.ahead!.weeks.slice(1)],
      },
    };
    const { sheet } = await open({ fetch: answers(out) });
    await within(sheet).findByText("On your team");
    expect(sheet.querySelector(".otv-tile")!.textContent.trim()).toBe("This weekOut Knee");
  });

  it("goes to his row on Waivers once that page has drawn it", async () => {
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = scrolled;
    const { sheet, onOpenTab } = await open({ fetch: answers(FREE) });
    fireEvent.click(await within(sheet).findByRole("button", { name: "See him on Waivers" }));
    expect(onOpenTab).toHaveBeenCalledWith("waivers");
    const row = document.createElement("button");
    row.className = "ot-tap";
    row.dataset.player = "77";
    document.body.replaceChildren(row);
    await waitFor(() => expect(scrolled).toHaveBeenCalledWith({ block: "center" }));
    row.remove();
  });

  it("slides away when its head is pulled down far enough on a phone", async () => {
    vi.stubGlobal("innerWidth", 390);
    const { sheet } = await open();
    const head = sheet.querySelector(".otv-head")!;
    const pull = (to: number): void => {
      fireEvent.pointerDown(head, { pointerType: "touch", clientY: 100 });
      fireEvent.pointerMove(head, { pointerType: "touch", clientY: to });
      fireEvent.pointerUp(head, { pointerType: "touch", clientY: to });
    };
    pull(140);
    expect(sheet.style.transform).toBe("");
    pull(200);
    expect(screen.queryByRole("dialog")).toBeNull();
    vi.unstubAllGlobals();
  });

  it("tries again after a failure, and says calmly when a league has no numbers", async () => {
    const { sheet } = await open({ fetch: answers(500, VIEW) });
    fireEvent.click(await within(sheet).findByRole("button", { name: "Try again" }));
    await within(sheet).findByText("On your team");
    cleanup();
    const none = await open({ fetch: answers(404) });
    await within(none.sheet).findByText("This league's numbers don't have him.");
    expect(within(none.sheet).queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("keeps his games when the season is over, with nothing to do", async () => {
    const over: PlayerView = {
      ...VIEW,
      status: null,
      owner: null,
      ahead: null,
      matchup: null,
      restPoints: null,
      restWeeks: 0,
      closed: "this league's season is over",
    };
    const { sheet } = await open({ fetch: answers(over) });
    await within(sheet).findByRole("group", { name: "Points each week" });
    const tiles = [...sheet.querySelectorAll(".otv-tile")].map((tile) => tile.textContent);
    expect(tiles).toEqual(["This seasonRB4 of 80 ", "Points21.4 21.4 a game ", "Games1 played "]);
    // His season stands there whole: that it is over needs no words.
    expect(within(sheet).queryByText(/season is over/)).toBeNull();
    expect(sheet.querySelectorAll(".otv-col")).toHaveLength(4);
    const ways = [...sheet.querySelectorAll(".otv-actions button")].map((b) => b.textContent);
    expect(ways).toEqual(["Compare"]);
    // The seasons it is held against come first.
    expect(sheet.querySelector(".otv-folds summary")?.textContent).toBe("Earlier seasons");
  });
});

describe("a player view with nothing to show", () => {
  it("draws no chart of dashes, and says a season without him is over without a way that isn't here", async () => {
    const none: PlayerView = {
      ...VIEW,
      status: null,
      owner: null,
      ahead: null,
      matchup: null,
      season: null,
      games: [{ week: 1, points: null, bye: false }],
      restPoints: null,
      restWeeks: 0,
      closed: "This league's season ended after week 17. The pages under More still work.",
    };
    const { sheet } = await open({ fetch: answers(none) });
    await within(sheet).findByText("This season is over, and we have no games of his from it.");
    expect(sheet.textContent).not.toContain("under More");
    expect(within(sheet).queryByRole("group", { name: "Points each week" })).toBeNull();
  });

  it("says a defense with no week ahead of it is on its bye", async () => {
    const off: PlayerView = { ...VIEW, ahead: null, matchup: null, restPoints: null, byeWeek: 10 };
    const { sheet } = await open({ fetch: answers(off) });
    await within(sheet).findByText("On your team");
    expect(sheet.querySelector(".otv-tile")?.textContent).toContain("This weekBye");
  });

  it("says a suspension once", async () => {
    const out: PlayerView = {
      ...VIEW,
      bodyPart: "Suspension",
      ahead: { ...VIEW.ahead!, player: { ...VIEW.ahead!.player, injury: "Sus" } },
    };
    const { sheet } = await open({ fetch: answers(out) });
    await within(sheet).findByText("On your team");
    expect(sheet.textContent).toContain("Suspended");
    expect(sheet.textContent).not.toContain("Suspension");
  });
});

describe("the weeks", () => {
  it("come once each: played, then ahead", () => {
    expect(weeksOf(VIEW).map((w) => [w.week, w.points, w.ahead])).toEqual([
      [1, 21.4, false],
      [2, null, false],
      [3, null, false],
      [4, 13.2, true],
      [5, 12.1, true],
      [6, 12.5, true],
    ]);
    const played = VIEW.games.map((g) => (g.week === 4 ? { ...g, points: 9 } : g));
    expect(weeksOf({ ...VIEW, games: played })[3]).toMatchObject({ points: 9, ahead: false });
  });

  it("are read with the arrow keys, and stand in a list", async () => {
    const { sheet } = await open();
    const bars = await within(sheet).findByRole("group", { name: "Points each week" });
    const read = (): string => sheet.querySelector(".otv-read")!.textContent;
    expect(read()).toBe("Best: 21.4 in week 1");
    const said = ["Home", "ArrowRight", "ArrowRight", "ArrowRight"].map((key) => {
      fireEvent.keyDown(bars, { key });
      return read();
    });
    expect(said).toEqual([
      "Week 1: 21.4 points",
      "Week 2: didn't play",
      "Week 3: bye week",
      "Week 4: 13.2 expected",
    ]);
    expect(sheet.querySelectorAll("ul.ot-sr li")).toHaveLength(6);
    // An answer without what he did in each game has no line for it.
    expect(sheet.querySelector(".otv-did")).toBeNull();
  });

  it("say what he did in the game: the best week's first, then the one being read", async () => {
    const DID = "6 rec (8 tgt), 94 yds, 1 TD";
    const games = [
      { ...VIEW.games[0]!, line: DID },
      { week: 2, points: 3.1, bye: false, line: "1 car, 2 yds" },
      ...VIEW.games.slice(2),
    ];
    const { sheet } = await open({ fetch: answers({ ...VIEW, games }) });
    const bars = await within(sheet).findByRole("group", { name: "Points each week" });
    const did = (): string => sheet.querySelector(".otv-did")!.textContent;
    expect(did()).toBe(DID);
    fireEvent.keyDown(bars, { key: "Home" });
    fireEvent.keyDown(bars, { key: "ArrowRight" });
    expect(did()).toBe("1 car, 2 yds");
    fireEvent.keyDown(bars, { key: "ArrowRight" });
    expect(did()).toBe(""); // a bye: the line stays, empty, so nothing below it jumps
    const list = within(sheet)
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(list).toContain(`Week 1: 21.4 points. ${DID}`);
    expect(list).toContain("Week 3: bye week");
  });
});

describe("his game log", () => {
  const PLAYED: PlayerView = {
    ...VIEW,
    opponents: { 1: "vs GB", 2: "@ CHI", 4: "@ GB" },
    games: [
      { week: 1, points: 21.4, bye: false, line: "19 car, 121 yds, 1 TD" },
      { week: 2, points: null, bye: false },
      { week: 3, points: null, bye: true },
      { week: 4, points: null, bye: false },
    ],
  };

  it("lists the weeks behind us, newest first, closed until asked for", async () => {
    const { sheet } = await open({ fetch: answers(PLAYED) });
    const log = (await within(sheet).findByText("Game log")).closest("details")!;
    expect(log.open).toBe(false);
    expect(within(log).getByText("3 weeks")).toBeTruthy();
    const rows = within(log)
      .getAllByRole("listitem")
      .map((row) => row.textContent);
    expect(rows).toEqual([
      "Week 3Bye",
      "Week 2at CHIDidn't play",
      "Week 1vs GB21.419 car, 121 yds, 1 TD",
    ]);
  });

  it("leaves out the week ahead and a game still on", () => {
    const weeks = weeksOf({
      ...PLAYED,
      matchup: { ...PLAYED.matchup!, started: true, scored: 4.2, scoredAt: "2026-10-04T18:00:00Z" },
    });
    expect(loggedWeeks(weeks).map((week) => week.week)).toEqual([3, 2, 1]);
  });

  it("is not there for a player who has not played", async () => {
    const none: PlayerView = { ...VIEW, games: [{ week: 4, points: null, bye: false }] };
    const { sheet } = await open({ fetch: answers(none) });
    await within(sheet).findByText("Points each week");
    expect(within(sheet).queryByText("Game log")).toBeNull();
  });
});

describe("what is new about him", () => {
  const NOW = Date.parse("2026-12-27T12:00:00Z");

  it("says how long ago, to the hour and then the day", () => {
    expect(agoWords("2026-12-27T11:40:00Z", NOW)).toBe("just now");
    expect(agoWords("2026-12-27T12:20:00Z", NOW)).toBe("just now"); // a clock a little behind
    expect(agoWords("2026-12-27T09:00:00Z", NOW)).toBe("3h ago");
    expect(agoWords("2026-12-25T11:00:00Z", NOW)).toBe("2d ago");
    expect(agoWords("2026-12-13T11:00:00Z", NOW)).toBeNull(); // no longer news
    expect(agoWords("2026-12-27T14:00:00Z", NOW)).toBeNull();
    expect(agoWords("soon", NOW)).toBeNull();
    expect(agoWords(null, NOW)).toBeNull();
  });

  it("puts each fact in a few words and leaves out what is not known", () => {
    const all = { newsAt: "2026-12-27T09:00:00Z", adds: 112400, depth: "2nd RB" };
    expect(latestWords(all, NOW)).toEqual([
      "Depth chart: 2nd RB",
      "Added 112,400 times today",
      "News 3h ago",
    ]);
    expect(latestWords({ newsAt: null, adds: 1, depth: null }, NOW)).toEqual([
      "Added 1 time today",
    ]);
    expect(latestWords({ newsAt: null, adds: 0, depth: null }, NOW)).toEqual([]);
    expect(latestWords(undefined, NOW)).toEqual([]);
  });

  it("stands under his tiles, and not at all when there is nothing", async () => {
    const latest = { newsAt: null, adds: 5200, depth: "1st slot WR" };
    const { sheet } = await open({ fetch: answers({ ...VIEW, latest }) });
    await within(sheet).findByRole("group", { name: "Points each week" });
    const parts = [...sheet.querySelectorAll(".otv-latest span")].map((s) => s.textContent);
    expect(parts).toEqual(["Depth chart: 1st slot WR", "Added 5,200 times today"]);
    cleanup();
    const plain = await open();
    await within(plain.sheet).findByRole("group", { name: "Points each week" });
    expect(plain.sheet.querySelector(".otv-latest")).toBeNull();
  });
});

describe("who he played, week by week (issue #1504)", () => {
  const AGAINST = { 1: "vs LV", 2: "@ KC", 4: "@ GB", 5: "vs DEN" };
  const cols = (sheet: HTMLElement): string[] =>
    [...sheet.querySelectorAll(".otv-col")].map((col) =>
      [".otv-pts", ".otv-wk", ".otv-vs"]
        .map((part) => col.querySelector(part)?.textContent ?? "-")
        .join(" "),
    );

  it("stands under each bar, his points over it, and in the words read out", async () => {
    const { sheet } = await open({ fetch: answers({ ...VIEW, opponents: AGAINST }) });
    await within(sheet).findByRole("group", { name: "Points each week" });
    expect(cols(sheet)).toEqual([
      "21.4 1 LV",
      "- 2 @KC", // he didn't play, his team did
      "- 3 bye",
      "13.2 4 @GB",
      "12.1 5 DEN",
      "12.5 6 ", // not known: left out, never guessed
    ]);
    expect([...sheet.querySelectorAll("ul.ot-sr li")].map((li) => li.textContent)).toEqual([
      "Week 1: 21.4 points vs LV",
      "Week 2: didn't play at KC",
      "Week 3: bye week",
      "Week 4: 13.2 expected at GB",
      "Week 5: 12.1 expected vs DEN",
      "Week 6: 12.5 expected",
    ]);
  });

  it("is left out whole when the server doesn't say", async () => {
    const { opponents: _, ...older } = VIEW;
    const { sheet } = await open({ fetch: answers(older) });
    await within(sheet).findByRole("group", { name: "Points each week" });
    expect(cols(sheet)[0]).toBe("21.4 1 ");
  });

  it("scrolls from nine weeks on, not before", async () => {
    const long = (weeks: number): PlayerView => ({
      ...VIEW,
      ahead: null,
      games: Array.from({ length: weeks }, (_, i) => ({ week: i + 1, points: 10, bye: false })),
    });
    for (const [weeks, scrolls] of [
      [1, "false"],
      [8, "false"],
      [9, "true"],
      [17, "true"],
    ] as const) {
      const { sheet } = await open({ fetch: answers(long(weeks)) });
      const bars = await within(sheet).findByRole("group", { name: "Points each week" });
      expect(bars.dataset.long, String(weeks)).toBe(scrolls);
      expect(sheet.querySelectorAll(".otv-col")).toHaveLength(weeks);
      cleanup();
    }
  });
});

describe("once his game has started (issue #1440)", () => {
  type Game = NonNullable<PlayerView["matchup"]>;
  const during = (game: Partial<Game>, view: Partial<PlayerView> = {}): PlayerView => ({
    ...VIEW,
    ...view,
    matchup: { ...VIEW.matchup!, started: true, ...game },
    ahead: {
      ...VIEW.ahead!,
      weeks: [{ week: 4, points: 0 }, ...VIEW.ahead!.weeks.slice(1)],
      ...view.ahead,
    },
  });
  const show = async (view: PlayerView) => {
    const { sheet } = await open({ fetch: answers(view) });
    const tile = (await within(sheet).findByText("This week")).parentElement!;
    return { sheet, tile: tile.querySelector("dd")!.textContent.trim() };
  };

  it("shows the points he has, how far the game is and when ESPN was read", async () => {
    expect((await show(during({ scored: 17.4 }))).tile).toBe("17.4 so far, at GB");
    cleanup();
    expect((await show(during({ scored: 0 }))).tile).toBe("0.0 so far, at GB");
    cleanup();
    expect((await show(during({ scored: 17.4, over: true }))).tile).toBe("17.4 final, at GB");
    cleanup();
    const read = during({ scored: 17.4, over: true, scoredAt: "2026-10-04T18:40:00Z" });
    expect((await show(read)).tile).toMatch(/^17\.4 so far, at GB read \d+:40 [AP]M$/);
  });

  it("never says 0 for points nobody has told us", async () => {
    expect((await show(during({}))).tile).toBe("Playing at GB");
    cleanup();
    expect((await show(during({ over: true }))).tile).toBe("Played at GB");
    cleanup();
    const after = { games: [...VIEW.games.slice(0, 3), { week: 4, points: 8, bye: false }] };
    expect((await show(during({ over: true }, after))).tile).toBe("8.0 final, at GB");
  });

  it("keeps the words for a player ruled out before kickoff", async () => {
    const player = { ...VIEW.ahead!.player, injury: "Out", projected: 0 };
    const view = during({ scored: 0 }, { ahead: { ...VIEW.ahead!, player } });
    expect((await show(view)).tile).toBe("Out Knee");
    expect(weeksOf(during({ scored: 6 }, { ahead: { ...VIEW.ahead!, player } }))[3]).toMatchObject({
      points: 6,
      live: true,
    });
  });

  it("draws the week as scored, apart until it is final, and never as his best", async () => {
    const { sheet } = await show(during({ scored: 30 }));
    expect(sheet.querySelectorAll('.otv-col[data-live="true"] .otv-bar')).toHaveLength(1);
    expect(sheet.textContent).toContain("Best: 21.4 in week 1");
    expect(sheet.textContent).toContain("Week 4: 30.0 so far");
    expect(sheet.textContent).toContain("Points as your league scores them. Later weeks:");
    expect(sheet.textContent).not.toContain("This week: Sleeper");
    expect(weeksOf(during({ scored: 30, over: true }))[3]).toMatchObject({
      points: 30,
      ahead: false,
      live: false,
    });
    expect(weeksOf(during({}))[3]).toMatchObject({ points: null, live: true });
  });
});

describe("the club's letters (issue #2040)", () => {
  it("link to that club's depth chart", async () => {
    const { sheet } = await open();
    const link = within(sheet).getByRole("link", { name: "DET depth chart" });
    expect(link.getAttribute("href")).toBe("/app/teams/#team/DET");
  });

  it("only close the card on that club's own page", async () => {
    window.history.replaceState(null, "", "/app/teams/#team/DET");
    const { sheet } = await open();
    const link = within(sheet).getByRole("link", { name: "DET depth chart" });
    expect(fireEvent.click(link)).toBe(false);
    window.history.replaceState(null, "", "/app/teams/#team/GB");
    expect(fireEvent.click(link)).toBe(true);
    window.history.replaceState(null, "", "/");
  });
});

describe("how owned he is", () => {
  const owned: PlayerView = { ...FREE, owned: 62, started: 41, ownedChange: 12 };
  const tile = (sheet: HTMLElement, name: string) =>
    within(sheet).getByText(name, { selector: "dt" }).parentElement!.textContent;

  it("is a tile of its own, with his starts and a change worth naming", async () => {
    const { sheet } = await open({ fetch: answers(owned) });
    await within(sheet).findByText("Owned", { selector: "dt" });
    expect(tile(sheet, "Owned")).toBe("Owned62% Started in 41% Up 12 since last week ");
  });

  it("is called Sleeper's in an ESPN league", async () => {
    const league = { leagueId: "123", season: 2026, readAt: "2026-10-01T00:00:00Z" };
    const fetch = answers([league], owned);
    const { sheet } = await open({ fetch, platform: "espn", storage: store({}) });
    await within(sheet).findByText("Owned on Sleeper", { selector: "dt" });
  });

  it("is left out without a number", async () => {
    const { sheet } = await open({ fetch: answers(FREE) });
    await within(sheet).findByText("This season", { selector: "dt" });
    expect(within(sheet).queryByText(/^Owned/, { selector: "dt" })).toBeNull();
  });
});

describe("what a week's points are made of (#2043)", () => {
  const PARTS = {
    week: 1,
    parts: [
      { what: "6 catches", points: 6 },
      { what: "263 passing yards", points: 10.52 },
    ],
    total: 16.52,
    differs: false,
  };

  it("lists the parts under a tapped week of the game log, and takes them away again", async () => {
    const fetch = answers(VIEW, PARTS);
    const { sheet } = await open({ fetch });
    const tap = await within(sheet).findByRole("button", { name: /^21\.4 points in week 1/ });
    expect(fetch).toHaveBeenCalledTimes(1);
    fireEvent.click(tap);
    const list = await within(sheet).findByRole("status", { name: "Week 1 points" });
    await waitFor(() => expect(list.textContent).toContain("Total16.52"));
    expect(list.textContent).toContain("6 catches6.0");
    expect(list.textContent).not.toContain("differently");
    // His injuries are asked for as the view opens, so the order of the asks isn't fixed.
    expect(fetch.mock.calls.map((call) => call[0])).toContainEqual(
      expect.stringContaining("/players/77/weeks/1/points"),
    );
    fireEvent.click(tap);
    expect(within(sheet).queryByRole("status", { name: "Week 1 points" })).toBeNull();
  });

  it("says when the site counts it differently, or it can't be taken apart", async () => {
    const differs = await open({ fetch: answers(VIEW, { ...PARTS, differs: true }) });
    fireEvent.click(await within(differs.sheet).findByRole("button", { name: /in week 1/ }));
    await within(differs.sheet).findByText("The site counts it a little differently.");
    cleanup();
    const none = await open({
      fetch: answers(VIEW, { week: 1, parts: [], total: null, differs: false }),
    });
    fireEvent.click(await within(none.sheet).findByRole("button", { name: /in week 1/ }));
    await within(none.sheet).findByText("His points for that week can’t be taken apart.");
  });

  it("opens this week's from the tile during his game, as a total so far", async () => {
    const view: PlayerView = {
      ...VIEW,
      matchup: { ...VIEW.matchup!, started: true, scored: 17.4 },
    };
    const { sheet } = await open({ fetch: answers(view, { ...PARTS, week: 4, total: 17.4 }) });
    fireEvent.click(await within(sheet).findByRole("button", { name: /^17\.4 points:/ }));
    const list = await within(sheet).findByRole("status", { name: "Week 4 points" });
    await waitFor(() => expect(list.textContent).toContain("So far17.4"));
  });

  it("offers nothing on the tile before his game", async () => {
    const { sheet } = await open();
    await within(sheet).findByText("This week");
    expect(sheet.querySelector(".otv-tile button")).toBeNull();
  });
});

describe("his good weeks (#2077)", () => {
  const games = [12, 8, 22, 16].map((points, i) => ({ week: i + 1, points, bye: false }));

  it("says under the bars how often he reached the level", async () => {
    const { sheet } = await open({ fetch: answers({ ...VIEW, games }) });
    await within(sheet).findByText(/^10 or more in 3 of 4 games\./);
    // The bars already show each week: no second drawing of them.
    expect(sheet.querySelector(".otv-steady-dot")).toBeNull();
  });

  it("says nothing under four games, or before the first", async () => {
    const few = await open({ fetch: answers({ ...VIEW, games: games.slice(0, 2) }) });
    await within(few.sheet).findByRole("group", { name: "Points each week" });
    expect(few.sheet.querySelector(".otv-steady-words")).toBeNull();
    cleanup();
    const none = await open({ fetch: answers({ ...VIEW, games: [] }) });
    await within(none.sheet).findByText("This week");
    expect(none.sheet.querySelector(".otv-steady-words")).toBeNull();
  });

  it("stacks dots that would sit on each other", () => {
    const found = dots(
      [
        { week: 1, points: 10 },
        { week: 2, points: 10 },
        { week: 3, points: 20 },
      ],
      [0, 20],
    );
    expect(found.map((dot) => dot.up)).toEqual([0, 1, 0]);
    expect(found.map((dot) => dot.at)).toEqual([50, 50, 100]);
  });
});

describe("the order he is read in", () => {
  it("is what is ahead, what to do, his weeks, what stands out, then the folds", async () => {
    const usage = [{ week: 1, snaps: 60 }];
    const standsOut = [{ kind: "ahead", way: "most", count: 2, of: 3 }] as const;
    const { sheet } = await open({ fetch: answers({ ...VIEW, usage, standsOut }) });
    const body = await waitFor(() => {
      const found = sheet.querySelector(".otv-body[data-came]");
      expect(found).not.toBeNull();
      return found!;
    });
    const parts = [".otv-tiles", ".otv-actions", ".otv-chart", ".otv-stands", ".otv-folds"];
    // All there with the numbers: nothing comes later and pushes them down.
    const found = parts.map((part) => body.querySelector(part)!);
    expect(found.every(Boolean)).toBe(true);
    found.slice(1).forEach((part, i) => {
      const after = found[i]!.compareDocumentPosition(part) & Node.DOCUMENT_POSITION_FOLLOWING;
      expect(after, parts[i + 1]).toBeTruthy();
    });
    expect([...body.querySelectorAll("details")].every((fold) => !fold.open)).toBe(true);
  });

  it("points the arrow down for one who has less to do", async () => {
    const less = {
      kind: "role", way: "down", by: "snaps", snapsBefore: 78, snapsNow: 55,
      targetsBefore: 4, targetsNow: 4, carriesBefore: 0, carriesNow: 0,
    } as const; // prettier-ignore
    const { sheet } = await open({ fetch: answers({ ...VIEW, standsOut: [less] }) });
    const row = (await within(sheet).findByText(/^On the field for 55%/)).closest("li");
    expect(row?.getAttribute("data-down")).toBe("true");
  });
});

describe("links where the view raises a question (#2535)", () => {
  const HOW_LONG = { name: "How long this usually takes" };

  it("offers how long for an injury to a part of the body, on his position", async () => {
    const hurt: PlayerView = { ...VIEW, injuryPart: "knee" };
    const { sheet } = await open({ fetch: answers(hurt) });
    const link = await within(sheet).findByRole("link", HOW_LONG);
    expect(link.getAttribute("href")).toBe("/app/how-long-out/?part=knee&position=RB");
  });

  it("offers nothing when the injury names no part", async () => {
    const { sheet } = await open();
    await waitFor(() => expect(sheet.querySelector(".otv-body[data-came]")).not.toBeNull());
    expect(within(sheet).queryByRole("link", HOW_LONG)).toBeNull();
  });

  it("links who is playing more under how he is used, only while the season is on", async () => {
    const usage = [{ week: 1, snaps: 60 }];
    const { sheet } = await open({ fetch: answers({ ...VIEW, usage }) });
    const fold = (await within(sheet).findByText("60% of snaps in week 1")).closest("details")!;
    expect(fold.open).toBe(false);
    expect(within(sheet).queryByRole("link", { name: /playing more/ })).toBeNull();
    fold.open = true;
    fireEvent(fold, new Event("toggle"));
    const link = await within(sheet).findByRole("link", { name: "Who is playing more or less" });
    expect(link.getAttribute("href")).toBe("/app/roles/");
  });
});

describe("what stands out (#2539)", () => {
  const TD = { kind: "touchdowns", scored: 9, expected: 6.2, thrown: false } as const;
  const ROLE = {
    kind: "role", way: "up", by: "snaps", snapsBefore: 55, snapsNow: 78,
    targetsBefore: 4, targetsNow: 8, carriesBefore: 0, carriesNow: 0,
  } as const; // prettier-ignore
  const AHEAD = { kind: "ahead", way: "most", count: 2, of: 3 } as const;
  const block = (sheet: HTMLElement) =>
    within(sheet).findByRole("region", { name: "What stands out" });
  const view = (standsOut: NonNullable<PlayerView["standsOut"]>): PlayerView => ({
    ...VIEW,
    standsOut,
  });

  it("says each fact with a link to its page, and credits the touchdown numbers", async () => {
    const { sheet } = await open({ fetch: answers(view([TD, ROLE, AHEAD])) });
    const stands = await block(sheet);
    const rows = [...stands.querySelectorAll("li")].map((li) => li.textContent);
    expect(rows).toEqual([
      "9 touchdowns on chances worth about 6. Touchdown luck",
      "On the field for 78% of plays in the last two games, 55% before. Playing time",
      "Two of his next three opponents are among the ten that give up the most to running backs. What defenses give up",
    ]);
    const hrefs = [...stands.querySelectorAll("li a")].map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(["/app/touchdowns/", "/app/roles/", "/app/league/#allowed"]);
    expect(stands.textContent).toContain("CC BY-SA 4.0");
  });

  it("has no credit without the touchdown row, and says touches when they changed", async () => {
    const role = { ...ROLE, by: "touches" } as const;
    const { sheet } = await open({ fetch: answers(view([role])) });
    const stands = await block(sheet);
    expect(stands.textContent).toContain("8 targets and carries a game in the last two, 4 before.");
    expect(stands.textContent).not.toContain("CC BY-SA");
  });

  it("opens the defenses tab from League", async () => {
    const { sheet, onOpenTab } = await open({ fetch: answers(view([AHEAD])) });
    const stands = await block(sheet);
    fireEvent.click(within(stands).getByRole("link", { name: "What defenses give up" }));
    await waitFor(() => expect(onOpenTab).toHaveBeenCalledWith("allowed"));
  });

  it("is not there when nothing stands out", async () => {
    const { sheet } = await open();
    await waitFor(() => expect(sheet.querySelector(".otv-body[data-came]")).not.toBeNull());
    expect(within(sheet).queryByText("What stands out")).toBeNull();
  });
});

describe("earlier seasons of a player a page knows by its own key (#2773)", () => {
  it("asks by the number the answer gives, not the Board's `sleeper:` id", async () => {
    const asked: string[] = [];
    const fetch = vi.fn<LeagueFetch>((url) => {
      asked.push(url);
      return Promise.resolve({ status: 200, json: () => Promise.resolve(VIEW) });
    });
    render(
      <PlayerOpener
        serverUrl="https://x.test"
        storage={SLEEPER}
        fetch={fetch}
        token="k"
        platform="sleeper"
        view="week"
      >
        <Tap player={{ ...HIM, playerId: "sleeper:77" }} />
      </PlayerOpener>,
    );
    fireEvent.click(screen.getByRole("button", OPEN));
    const summary = await screen.findByText("Earlier seasons");
    const box = summary.closest("details")!;
    box.open = true;
    fireEvent(box, new Event("toggle"));
    await waitFor(() => expect(asked.some((url) => url.includes("/seasons"))).toBe(true));
    expect(asked.find((url) => url.includes("/seasons"))).toContain("/players/77/seasons");
  });
});

describe("the way to the stats table (issue #2879)", () => {
  it("opens it at his row, among his position", async () => {
    const { sheet } = await open();
    const link = await within(sheet).findByRole("link", { name: "See him among all backs" });
    const address = new URL(link.getAttribute("href") ?? "", "https://x.test");
    expect(address.pathname).toBe("/app/player-stats/");
    expect(address.searchParams.get("position")).toBe("RB");
    expect(address.searchParams.get("player")).toBe(VIEW.playerId);
  });
});
