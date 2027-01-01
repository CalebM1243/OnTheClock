// @vitest-environment happy-dom
/** "Drop someone else" under a free player: what is asked for and when, and what it shows. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  DropChoiceOut,
  DropChoicesAnswer,
  FreePlayerOut,
  FreePlayersAnswer,
  WaiverAdvice,
  WaiverPlayer,
} from "../src/core/api.gen";
import { groupDrops, orderDrops } from "../src/league/drop-groups";
import { DropChoices, DropKnown, dropGain, dropsLead } from "../src/league/DropChoices";
import { dropsPath, loadDrops } from "../src/league/drops-load";
import { forgetFree } from "../src/league/free-load";
import { FreePlayers } from "../src/league/FreePlayers";
import type { LeagueFetch } from "../src/league/load";
import { AdviceView } from "../src/league/Waivers";

afterEach(() => {
  cleanup();
  forgetFree();
  vi.unstubAllGlobals();
});

const player = (name: string, over: Partial<WaiverPlayer> = {}): WaiverPlayer => ({
  playerId: name,
  name,
  position: "WR",
  team: "NE",
  injury: null,
  perGame: 8,
  projected: 9.4,
  counted: null,
  averaged: false,
  statusChanged: false,
  updatedAt: null,
  ...over,
});

const choice = (name: string, gain: number | null, over: Partial<DropChoiceOut> = {}) => ({
  player: player(name),
  gain,
  reason: null,
  pages: false,
  ...over,
});

const answer = (over: Partial<DropChoicesAnswer> = {}): DropChoicesAnswer => ({
  add: player("Kenny Gainwell", { position: "RB", team: "PIT" }),
  week: 4,
  weeks: 4,
  reasons: [],
  choices: [
    choice("DeMario Douglas", 0.3, { pages: true }),
    choice("Joshua Palmer", 0.3),
    choice("Tony Pollard", -10.2),
  ],
  projectionsAt: null,
  ...over,
});

const reply = (status: number, body: unknown) => ({
  ok: status === 200,
  status,
  json: () => Promise.resolve(body),
});
type Reply = ReturnType<typeof reply>;

const settled = () => new Promise((done) => setTimeout(done, 0));

function server(replies: readonly (Reply | Promise<Reply>)[]) {
  const asked: string[] = [];
  const fetch = ((url: string) => {
    asked.push(url);
    return Promise.resolve(replies[asked.length - 1] ?? reply(500, null));
  }) as unknown as LeagueFetch;
  return { asked, fetch };
}

const asking = (fetch: LeagueFetch, platform: "sleeper" | "espn" = "sleeper") => ({
  fetch,
  serverUrl: "https://s",
  token: "t",
  platform,
  leagueId: "12",
  username: platform === "sleeper" ? "Me_1" : null,
});

function box(replies: readonly (Reply | Promise<Reply>)[]) {
  const { asked, fetch } = server(replies);
  const view = render(
    <DropChoices {...asking(fetch)} add={{ playerId: "77", name: "Kenny Gainwell" }} />,
  );
  // Its name starts with what it says, closed or open.
  const button = () => view.getByRole("button", { name: / for Kenny Gainwell$/ });
  const rows = () => [...view.container.querySelectorAll(".otl-drop")].map((li) => li.textContent);
  return { ...view, asked, button, rows };
}

describe("dropsPath", () => {
  it("names the Sleeper user and the player", () => {
    expect(dropsPath(asking(vi.fn() as unknown as LeagueFetch), "77")).toBe(
      "/api/v1/sleeper/leagues/12/drops?user=Me_1&add=77",
    );
  });

  it("has no user on ESPN and escapes the player", () => {
    expect(dropsPath(asking(vi.fn() as unknown as LeagueFetch, "espn"), "A B&c")).toBe(
      "/api/v1/espn/leagues/12/drops?add=A%20B%26c",
    );
  });
});

describe("loadDrops", () => {
  it("returns the server's answer", async () => {
    const { fetch } = server([reply(200, answer())]);
    const read = await loadDrops(asking(fetch), "77");
    expect(read.kind === "ok" && read.answer.choices).toHaveLength(3);
  });

  it.each([
    ["an error", reply(500, null)],
    ["something that isn't the answer", reply(200, { choices: "no" })],
    ["a 404", reply(404, { detail: "nobody" })],
  ])("fails on %s", async (_, answered) => {
    const { fetch } = server([answered]);
    expect((await loadDrops(asking(fetch), "77")).kind).toBe("failed");
  });
});

describe("dropGain", () => {
  it.each([
    [0.3, "+0.3"],
    [-10.2, "−10.2"],
    [0.04, "0.0"],
    [-0.04, "0.0"],
    [0, "0.0"],
  ])("writes %s as %s", (gain, text) => {
    expect(dropGain(gain)).toBe(text);
  });
});

describe("dropsLead", () => {
  it("says what the numbers are and for how long", () => {
    expect(dropsLead(answer())).toBe(
      "What adding Kenny Gainwell is worth to your team over the next 4 weeks, by who you drop:",
    );
    expect(dropsLead(answer({ weeks: 1 }))).toContain("this week, by who you drop:");
  });

  it("gives the server's reason when he can't be added", () => {
    expect(dropsLead(answer({ reasons: ["He is on Team 4."], choices: [] }))).toBe(
      "He is on Team 4.",
    );
  });

  it("says so when the roster is empty", () => {
    expect(dropsLead(answer({ choices: [] }))).toBe("There is nobody on your roster to drop.");
  });
});

describe("Drop someone else", () => {
  it("asks for nothing until it is opened", async () => {
    const view = box([reply(200, answer())]);
    await settled();
    expect(view.asked).toEqual([]);
    expect(view.button().getAttribute("aria-expanded")).toBe("false");
    expect(view.rows()).toEqual([]);
  });

  it("lists each drop with its number and marks the page's own", async () => {
    const view = box([reply(200, answer())]);
    fireEvent.click(view.button());
    expect(view.getByText("Working out each drop…")).toBeTruthy();
    await settled();
    expect(view.asked).toEqual(["https://s/api/v1/sleeper/leagues/12/drops?user=Me_1&add=77"]);
    expect(view.rows()).toEqual([
      "DeMario DouglasWR NE · 8.0 a game · Our pick",
      "Joshua PalmerWR NE · 8.0 a game",
      "Tony PollardWR NE · 8.0 a game−10.2 pts",
    ]);
    const head = view.container.querySelector(".otl-drop-head");
    expect(head?.textContent).toBe("Any of these: +0.3 pts");
    const tones = [...view.container.querySelectorAll(".otl-drop-gain")].map((n) =>
      n.getAttribute("data-tone"),
    );
    expect(tones).toEqual(["up", "down"]);
    expect(view.button().getAttribute("aria-expanded")).toBe("true");
    expect(view.button().textContent).toBe("Hide the other drops");
  });

  it("says why a player can't be dropped, without a number", async () => {
    const locked = choice("Jalen Hurts", null, { reason: "Jalen Hurts is locked." });
    const view = box([reply(200, answer({ choices: [choice("A", 0), locked] }))]);
    fireEvent.click(view.button());
    await settled();
    expect(view.rows()).toEqual([
      "AWR NE · 8.0 a game0.0 pts",
      "Jalen HurtsWR NE · 8.0 a gameJalen Hurts is locked.",
    ]);
    const last = view.container.querySelectorAll(".otl-drop")[1]!;
    expect(last.hasAttribute("data-cant")).toBe(true);
    expect(last.querySelector(".otl-drop-gain")).toBeNull();
    expect(view.container.querySelector('.otl-drop-gain[data-tone="flat"]')).toBeTruthy();
  });

  it("leaves out a missing position or team", async () => {
    const bare = {
      ...choice("Eagles", 1),
      player: player("Eagles", { position: "DEF", team: null }),
    };
    const view = box([reply(200, answer({ choices: [bare] }))]);
    fireEvent.click(view.button());
    await settled();
    expect(view.rows()).toEqual(["EaglesDEF · 8.0 a game+1.0 pts"]);
  });

  it("shows five at first and the rest on request", async () => {
    const many = Array.from({ length: 15 }, (_, i) => choice(`P${i}`, -i));
    const view = box([reply(200, answer({ choices: many }))]);
    fireEvent.click(view.button());
    await settled();
    expect(view.rows()).toHaveLength(5);
    fireEvent.click(view.getByRole("button", { name: "Show all 15 players" }));
    expect(view.rows()).toHaveLength(15);
  });

  it("closes and opens again without asking twice", async () => {
    const view = box([reply(200, answer())]);
    fireEvent.click(view.button());
    await settled();
    fireEvent.click(view.button());
    expect(view.button().getAttribute("aria-expanded")).toBe("false");
    expect(view.rows()).toEqual([]);
    fireEvent.click(view.button());
    await settled();
    expect(view.rows()).toHaveLength(3);
    expect(view.asked).toHaveLength(1);
  });

  it("says when the read failed and asks again on request", async () => {
    const view = box([reply(500, null), reply(200, answer())]);
    fireEvent.click(view.button());
    await settled();
    expect(view.container.textContent).toContain("The other drops didn't load.");
    expect(view.queryByRole("alert")).toBeNull(); // said in place, no second alert
    fireEvent.click(view.getByRole("button", { name: /again/i }));
    await settled();
    expect(view.asked).toHaveLength(2);
    expect(view.rows()).toHaveLength(3);
  });

  it("gives the reason when the player can't be added after all", async () => {
    const taken = answer({
      reasons: ["Kenny Gainwell is on Team 4, so he can't be added."],
      choices: [],
    });
    const view = box([reply(200, taken)]);
    fireEvent.click(view.button());
    await settled();
    expect(view.getByText("Kenny Gainwell is on Team 4, so he can't be added.")).toBeTruthy();
    expect(view.rows()).toEqual([]);
  });

  it("ignores an answer that comes after the row has gone", async () => {
    let finish: (value: Reply) => void = () => undefined;
    const late = new Promise<Reply>((done) => (finish = done));
    const view = box([late]);
    fireEvent.click(view.button());
    view.unmount();
    finish(reply(200, answer()));
    await settled();
    expect(screen.queryByText("DeMario Douglas")).toBeNull();
  });
});

describe("in the free players card", () => {
  const free = (over: Partial<FreePlayerOut>): FreePlayerOut => ({
    player: player("Kenny Gainwell", { position: "RB" }),
    thisWeek: 9.4,
    ahead: 36,
    addable: "now",
    gain: 3.3,
    drop: player("DeMario Douglas"),
    toIr: null,
    clearsFloor: true,
    kickoff: null,
    state: "unknown",
    ...over,
  });

  async function card(rows: readonly FreePlayerOut[]) {
    vi.stubGlobal("IntersectionObserver", undefined);
    const list: FreePlayersAnswer = {
      week: 4,
      weeks: 4,
      position: null,
      players: [...rows],
      positions: ["RB"],
      projectionsAt: null,
      inPlay: false,
    };
    const { asked, fetch } = server([reply(200, list), reply(200, answer())]);
    const view = render(<FreePlayers {...asking(fetch)} />);
    await settled();
    // His figures open the row, where he helps at all.
    const open = view.queryByRole("button", { name: /for you ?, |points over|points this week/ });
    if (open !== null) fireEvent.click(open);
    return { ...view, asked };
  }

  it("is offered under a player someone has to go for", async () => {
    const view = await card([free({})]);
    fireEvent.click(view.getByRole("button", { name: "Drop someone else for Kenny Gainwell" }));
    await settled();
    expect(view.asked[1]).toBe(
      "https://s/api/v1/sleeper/leagues/12/drops?user=Me_1&add=Kenny%20Gainwell",
    );
    expect(view.container.querySelectorAll(".otl-drop")).toHaveLength(3);
  });

  it.each([
    ["nobody has to go", free({ drop: null })],
    ["a player moves to IR instead", free({ drop: null, toIr: player("Hurt Guy") })],
    ["he wouldn't help", free({ gain: 0.02 })],
    ["the move isn't allowed", free({ gain: null, drop: null })],
  ])("is not offered when %s", async (_, row) => {
    const view = await card([row]);
    expect(view.queryByRole("button", { name: /^Drop someone else/ })).toBeNull();
  });

  it("is offered for a move that isn't worth a claim yet", async () => {
    const view = await card([free({ gain: 0.3, clearsFloor: false })]);
    expect(view.getByRole("button", { name: /^Drop someone else/ })).toBeTruthy();
  });
});

describe("under the page's first move", () => {
  const advice = (over: Partial<WaiverAdvice> = {}): WaiverAdvice => ({
    week: 16,
    season: 2026,
    played: [],
    lookAgain: null,
    guillotine: null,
    starters: [],
    roster: [],
    moves: [],
    budgetLeft: null,
    projectionsAt: null,
    resting: [],
    trending: [],
    trendingAt: "2026-12-22T00:00:00Z",
    newsWindow: null,
    refreshSeconds: null,
    alerts: [],
    irReturns: [],
    weeklySource: "sleeper",
    smallMoves: false,
    wednesdayForecast: false,
    lockHold: "",
    keepsPlayers: false,
    streams: [],
    linesAt: null,
    injuriesAt: null,
    hasDefenders: false,
    ...over,
  });

  const move = (add: string, drop: string | null) =>
    ({
      add: player(add, { position: "RB" }),
      drop: drop === null ? null : player(drop),
      gain: 4,
      bid: null,
      addable: "now",
      after: [],
      dropStarts: false,
      fromNextWeek: false,
      overLimit: null,
      toIr: null,
      weeksLeft: null,
    }) as WaiverAdvice["moves"][number];

  const list: FreePlayersAnswer = {
    week: 16,
    weeks: 4,
    position: null,
    players: [],
    positions: [],
    projectionsAt: null,
    inPlay: false,
  };

  /** The Waivers tab with the real free players card, or with none (Yahoo). */
  async function tab(given: WaiverAdvice, withCard = true) {
    const asked: string[] = [];
    const fetch = ((url: string) => {
      asked.push(url);
      return Promise.resolve(reply(200, url.includes("/drops") ? answer() : list));
    }) as unknown as LeagueFetch;
    const view = render(
      <AdviceView
        advice={given}
        now={0}
        onRefresh={() => undefined}
        find={<section />}
        {...(withCard ? { free: <FreePlayers {...asking(fetch)} /> } : {})}
      />,
    );
    await settled();
    const buttons = () => view.queryAllByRole("button", { name: /^(Other|Hide) drops for/ });
    return { ...view, asked, buttons };
  }

  it("offers the other drops for the first move and asks the league's own route", async () => {
    const view = await tab(advice({ moves: [move("Kenny Gainwell", "DeMario Douglas")] }));
    expect(view.buttons()).toHaveLength(1);
    fireEvent.click(view.buttons()[0]!);
    await settled();
    expect(view.asked.at(-1)).toBe(
      "https://s/api/v1/sleeper/leagues/12/drops?user=Me_1&add=Kenny%20Gainwell",
    );
    expect(view.container.querySelectorAll(".otl-drop")).toHaveLength(3);
  });

  it("says it in fewer words there, since it shares a line with the move's tags", async () => {
    const view = await tab(advice({ moves: [move("Kenny Gainwell", "DeMario Douglas")] }));
    expect(view.buttons()[0]!.textContent).toBe("Other drops");
    fireEvent.click(view.buttons()[0]!);
    expect(view.buttons()[0]!.textContent).toBe("Hide drops");
    expect(view.buttons()[0]!.getAttribute("aria-label")).toBe("Hide drops for Kenny Gainwell");
    expect(view.buttons()[0]!.getAttribute("aria-expanded")).toBe("true");
  });

  it("is the last thing in the move's row, under its numbers and its Done button", async () => {
    const view = await tab(advice({ moves: [move("Kenny Gainwell", "DeMario Douglas")] }));
    const row = view.container.querySelector(".otl-jobs li")!;
    expect(row.lastElementChild?.classList.contains("otl-drops-box")).toBe(true);
  });

  it("is not offered for a later move, which is priced after the first", async () => {
    const moves = [move("Kenny Gainwell", "DeMario Douglas"), move("Second Back", "Other Guy")];
    const view = await tab(advice({ moves }));
    expect(view.buttons().map((b) => b.getAttribute("aria-label"))).toEqual([
      "Other drops for Kenny Gainwell",
    ]);
  });

  it("is not offered when nobody has to go", async () => {
    const view = await tab(advice({ moves: [move("Kenny Gainwell", null)] }));
    expect(view.buttons()).toHaveLength(0);
  });

  it("is not offered while the team is over its roster limit", async () => {
    const overRoster = { count: 1, drop: [], ir: [], taxi: [], pickupsOnly: false };
    const moves = [move("Kenny Gainwell", "DeMario Douglas")];
    const view = await tab(advice({ moves, overRoster }));
    expect(view.buttons()).toHaveLength(0);
  });

  it("is not offered where the page has no league to ask about", async () => {
    const given = advice({ moves: [move("Kenny Gainwell", "DeMario Douglas")] });
    const view = await tab(given, false);
    expect(view.buttons()).toHaveLength(0);
  });
});

describe("equal drops (#3097)", () => {
  const at = (name: string, gain: number | null, perGame: number, pages = false) =>
    choice(name, gain, { pages, player: player(name, { perGame }) });
  const names = (list: readonly DropChoiceOut[]) => list.map((c) => c.player.name);

  it("groups equal numbers, our pick first and then the fewest points a game", () => {
    const list = [at("A", 6.5, 9), at("B", 6.5, 12, true), at("C", 6.5, 4), at("D", 2, 7)];
    const ordered = orderDrops(list);
    expect(names(ordered)).toEqual(["B", "C", "A", "D"]);
    expect(groupDrops(ordered).map(names)).toEqual([["B", "C", "A"], ["D"]]);
  });

  it("keeps different numbers apart and puts who can't go last, alone", () => {
    const list = [at("A", 3, 1), at("B", 2, 1), at("C", null, 1), at("D", null, 1)];
    expect(groupDrops(orderDrops(list)).map(names)).toEqual([["A"], ["B"], ["C"], ["D"]]);
  });

  it("leads with the page's own drop when its number isn't the best", () => {
    const list = [at("A", 3, 1), at("B", 2, 8, true), at("C", 2, 5)];
    expect(names(orderDrops(list))).toEqual(["B", "C", "A"]);
  });

  it("says the one word that matters", async () => {
    const list = [
      choice("A", 1, { player: player("A", { injury: "Out" }) }),
      choice("B", 1),
      choice("C", 1),
      choice("D", 1),
    ];
    const known = { starters: new Set(["A", "C"]), byes: new Set(["B"]) };
    const { fetch } = server([reply(200, answer({ choices: list, weeks: 1 }))]);
    const view = render(
      <DropKnown.Provider value={known}>
        <DropChoices {...asking(fetch)} add={{ playerId: "77", name: "Kenny Gainwell" }} />
      </DropKnown.Provider>,
    );
    fireEvent.click(view.getByRole("button", { name: / for Kenny Gainwell$/ }));
    await settled();
    expect(view.getByText(/this week, by who you drop/)).toBeTruthy();
    const rows = [...view.container.querySelectorAll(".otl-drop")].map((li) => li.textContent);
    expect(rows).toEqual([
      "AWR NE · 8.0 a game · Out",
      "BWR NE · 8.0 a game · On a bye",
      "CWR NE · 8.0 a game · Starts for you",
      "DWR NE · 8.0 a game",
    ]);
  });
});
