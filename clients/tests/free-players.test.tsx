/** "Best free players" on Waivers: what is asked for and when, and what each answer shows. */
import { act, cleanup, fireEvent, render } from "@testing-library/preact";
import type { ComponentChildren } from "preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  FreePlayerOut,
  FreePlayersAnswer,
  WaiverAdvice,
  WaiverPlayer,
} from "../src/core/api.gen";
import { freeLead, FreePlayers, freeWorth } from "../src/league/FreePlayers";
import { takeFindWish, wishFind } from "../src/league/find-wish";
import { forgetFree, freePath, keptFree, loadFree, loadFreeKept } from "../src/league/free-load";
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
  position: "RB",
  team: "PIT",
  injury: null,
  perGame: 8,
  projected: 9.4,
  counted: null,
  averaged: false,
  statusChanged: false,
  updatedAt: null,
  ...over,
});

const row = (name: string, over: Partial<FreePlayerOut> = {}): FreePlayerOut => ({
  player: player(name),
  thisWeek: 9.4,
  ahead: 36,
  addable: "now",
  gain: null,
  drop: null,
  toIr: null,
  clearsFloor: null,
  kickoff: null,
  state: "unknown",
  ...over,
});

const answer = (over: Partial<FreePlayersAnswer> = {}): FreePlayersAnswer => ({
  week: 4,
  weeks: 4,
  position: null,
  players: [row("Kenny Gainwell")],
  positions: ["QB", "RB", "WR", "TE", "K", "DEF"],
  projectionsAt: null,
  inPlay: false,
  ...over,
});

const reply = (status: number, body: unknown) => ({
  ok: status === 200,
  status,
  json: () => Promise.resolve(body),
});
type Reply = ReturnType<typeof reply>;

const settled = () => new Promise((done) => setTimeout(done, 0));

/** The card with a server that answers by address; unknown addresses fail. */
function card(
  replies: Record<string, Reply | Promise<Reply>>,
  platform: "sleeper" | "espn" = "sleeper",
  suggested?: ReadonlySet<string>,
) {
  const asked: string[] = [];
  const fetch = ((url: string) => {
    asked.push(url);
    const key = Object.keys(replies).find((end) => url.endsWith(end));
    return Promise.resolve(key === undefined ? reply(500, null) : replies[key]);
  }) as unknown as LeagueFetch;
  const view = render(
    <FreePlayers
      fetch={fetch}
      serverUrl="https://s"
      token="t"
      platform={platform}
      leagueId="12"
      username={platform === "sleeper" ? "Me_1" : null}
      {...(suggested === undefined ? {} : { suggested })}
    />,
  );
  const tab = (name: string) => view.getByRole("button", { name });
  const rows = () => view.queryAllByRole("listitem").map((item) => item.textContent ?? "");
  return { ...view, asked, tab, rows };
}

describe("the address asked", () => {
  const asking = {
    fetch: (() => undefined) as unknown as LeagueFetch,
    serverUrl: "https://s",
    token: "",
    leagueId: "1 2",
  };
  it("names the Sleeper user and the position", () => {
    const sleeper = { ...asking, platform: "sleeper" as const, username: " Me_1 " };
    expect(freePath(sleeper, null)).toBe("/api/v1/sleeper/leagues/1%202/free?user=Me_1");
    expect(freePath(sleeper, "TE")).toBe(
      "/api/v1/sleeper/leagues/1%202/free?user=Me_1&position=TE",
    );
  });
  it("needs no user on ESPN", () => {
    const espn = { ...asking, platform: "espn" as const, username: null };
    expect(freePath(espn, null)).toBe("/api/v1/espn/leagues/1%202/free");
    expect(freePath(espn, "K")).toBe("/api/v1/espn/leagues/1%202/free?position=K");
  });
});

describe("reading the answer", () => {
  const ask = (said: Reply) =>
    loadFree(
      {
        fetch: () => Promise.resolve(said),
        serverUrl: "https://s",
        token: "t",
        platform: "sleeper",
        leagueId: "12",
        username: "me",
      },
      null,
    );
  it("takes a list", async () => {
    expect(await ask(reply(200, answer()))).toEqual({ kind: "ok", answer: answer() });
  });
  it.each([
    reply(200, { players: "no" }),
    reply(200, null),
    reply(404, { detail: "League not found" }),
    reply(409, { detail: "not ready" }),
    reply(500, null),
    reply(401, { detail: "key" }),
  ])("fails on anything else (%#)", async (said) => {
    expect((await ask(said)).kind).toBe("failed");
  });
  it("fails when the server can't be reached", async () => {
    const fetch = (() => Promise.reject(new Error("offline"))) as unknown as LeagueFetch;
    const read = await loadFree(
      { fetch, serverUrl: "https://s", token: "", platform: "espn", leagueId: "1", username: null },
      "QB",
    );
    expect(read.kind).toBe("failed");
  });
});

describe("what a player is worth to the team", () => {
  const drop = player("DeMario Douglas");
  it.each([
    [row("A"), ""],
    [row("A", { gain: 0 }), ""],
    [row("A", { gain: 0.04, clearsFloor: false }), ""],
    [row("A", { gain: -2, drop }), ""],
    [
      row("A", { gain: 3.26, drop, clearsFloor: true }),
      "+3.3 pts for you, dropping DeMario Douglas",
    ],
    [row("A", { gain: 3.2, clearsFloor: true }), "+3.2 pts for you"],
    [
      row("A", { gain: 3.2, toIr: drop, clearsFloor: true }),
      "+3.2 pts for you, moving DeMario Douglas to IR",
    ],
    [
      row("A", { gain: 3.2, drop, clearsFloor: null }),
      "+3.2 pts for you, dropping DeMario Douglas",
    ],
    [
      row("A", { gain: 0.9, drop, clearsFloor: false }),
      "+0.9 pts for you over the next 4 weeks, dropping DeMario Douglas. Not worth a claim yet",
    ],
  ])("%#", (given, words) => {
    expect(freeWorth(given, 4)).toBe(words);
  });
  it("says this week when only one counts", () => {
    expect(freeWorth(row("A", { gain: 0.9, clearsFloor: false }), 1)).toBe(
      "+0.9 pts for you this week. Not worth a claim yet",
    );
  });
});

describe("the line over the list", () => {
  const drop = player("Keon Coleman");
  const helps = (name: string, over: Partial<FreePlayerOut> = {}) =>
    row(name, { gain: 1, drop, clearsFloor: true, ...over });

  it("names the drop once when every helpful row has the same one", () => {
    const given = answer({ players: [helps("A"), helps("B"), row("C")] });
    expect(freeLead(given)).toBe("Gains are over the next 4 weeks, after dropping Keon Coleman.");
  });
  it("points to the row when the drops differ", () => {
    const given = answer({ players: [helps("A"), helps("B", { drop: player("Other") })] });
    expect(freeLead(given)).toBe(
      "Gains are over the next 4 weeks, after your best drop. Tap one to see it.",
    );
  });
  it("says when none is worth a claim", () => {
    const small = { gain: 0.4, clearsFloor: false };
    const given = answer({ weeks: 1, players: [helps("A", small), helps("B", small)] });
    expect(freeLead(given)).toBe(
      "Gains are for this week, after dropping Keon Coleman. None is worth a claim yet.",
    );
  });
  it("names a move to IR, and nothing where a spot is open", () => {
    const ir = answer({ players: [helps("A", { drop: null, toIr: drop })] });
    expect(freeLead(ir)).toBe("Gains are over the next 4 weeks, after moving Keon Coleman to IR.");
    const open = answer({ players: [helps("A", { drop: null })] });
    expect(freeLead(open)).toBe("Gains are over the next 4 weeks.");
  });
  it("says so when nobody helps", () => {
    expect(freeLead(answer({ players: [row("A", { gain: 0.01 }), row("B", { gain: -1 })] }))).toBe(
      "Nobody free would improve your lineup. Best by position:",
    );
  });
  it("says what one position's list is ordered by", () => {
    const at = (weeks: number, players: FreePlayerOut[]) =>
      freeLead(answer({ position: "RB", weeks, players }));
    expect(at(4, [row("A")])).toBe(
      "None of these would improve your lineup. In order of expected points over the next 4 weeks.",
    );
    expect(at(1, [row("A"), row("B", { state: "bye" })])).toBe(
      "None of these would improve your lineup. In order of expected points this week. Those done for this week are last.",
    );
  });
  it("says so when nobody is free", () => {
    expect(freeLead(answer({ players: [] }))).toMatch(/^Nobody we have numbers for/);
    expect(freeLead(answer({ players: [], position: "K" }))).toBe("Nobody free at this position.");
  });
});

describe("the card", () => {
  it("asks for a few of each position with the page, wherever the card stands", async () => {
    const view = card({ "/free?user=Me_1": reply(200, answer()) });
    expect(view.getByText("Reading the free players…")).toBeTruthy();
    await settled();
    expect(view.asked).toEqual(["https://s/api/v1/sleeper/leagues/12/free?user=Me_1"]);
    expect(view.rows()).toHaveLength(1);
    expect(view.rows()[0]).toContain("Kenny Gainwell");
    expect(view.rows()[0]).toContain("9.4");
    expect(view.rows()[0]).toContain("points this week");
    expect(view.tab("All").getAttribute("aria-pressed")).toBe("true");
  });

  it("leads to the free players over the rest of the season, the position kept", async () => {
    const view = card({ "/free?user=Me_1": reply(200, answer()) });
    await settled();
    const link = () => view.getByRole("link", { name: "Rest of the season" });
    expect(link().getAttribute("href")).toBe("/app/rankings/?show=free&span=rest");
    fireEvent.click(view.tab("RB"));
    expect(link().getAttribute("href")).toBe("/app/rankings/?show=free&span=rest&position=RB");
  });

  it("asks for a position when its button is pressed, once", async () => {
    const backs = answer({ position: "RB", players: [row("Kareem Hunt"), row("Rico Dowdle")] });
    const view = card({
      "/free?user=Me_1": reply(200, answer()),
      "position=RB": reply(200, backs),
    });
    await settled();
    fireEvent.click(view.tab("RB"));
    expect(view.tab("RB").getAttribute("aria-pressed")).toBe("true");
    expect(view.tab("All").getAttribute("aria-pressed")).toBe("false");
    await settled();
    expect(view.rows().map((text) => text.includes("Kareem Hunt"))).toEqual([true, false]);
    fireEvent.click(view.tab("All"));
    expect(view.rows()).toHaveLength(1); // kept: shown at once
    fireEvent.click(view.tab("RB"));
    expect(view.rows()).toHaveLength(2);
    await settled();
    expect(view.asked).toHaveLength(2);
  });

  it("shows the first eight of a position, and the rest when asked", async () => {
    const many = Array.from({ length: 25 }, (_, n) => row(`Back ${n}`));
    const view = card({
      "/free?user=Me_1": reply(200, answer({ players: many.slice(0, 18) })),
      "position=RB": reply(200, answer({ position: "RB", players: many })),
    });
    await settled();
    expect(view.rows()).toHaveLength(18); // a few of each position: never cut
    fireEvent.click(view.tab("RB"));
    await settled();
    expect(view.rows()).toHaveLength(8);
    fireEvent.click(view.getByRole("button", { name: "Show all 25 players" }));
    expect(view.rows()).toHaveLength(25);
  });

  it("offers only the positions with someone free", async () => {
    const view = card({ "/free?user=Me_1": reply(200, answer({ positions: ["RB", "K"] })) });
    expect(view.getAllByRole("button").map((b) => b.textContent)).toEqual([
      "All",
      "QB",
      "RB",
      "WR",
      "TE",
      "K",
      "DEF",
    ]);
    await settled();
    const tabs = view.getByRole("group", { name: "Position" }).querySelectorAll("button");
    expect([...tabs].map((b) => b.textContent)).toEqual(["All", "RB", "K"]);
  });

  it("shows a slim row, and opens it on its figures", async () => {
    const drop = player("DeMario Douglas");
    const helps = (name: string) =>
      row(name, { gain: 4.2, drop, clearsFloor: true, addable: "claim" });
    const players = [helps("Kenny Gainwell"), helps("Tank Bigsby"), row("B", { gain: -1 })];
    const view = card({ "/free?user=Me_1": reply(200, answer({ players })) });
    await settled();
    const [first, , third] = view.rows();
    expect(first).toContain("+4.2 for you");
    expect(first).toContain("On waivers");
    expect(first).not.toContain("dropping");
    expect(view.queryByRole("button", { name: "Drop someone else for Kenny Gainwell" })).toBeNull();
    expect(third).not.toContain("for you");
    // Every row opens, whether he helps or not.
    const opens = () => view.getAllByRole("button", { name: /points this week/ });
    expect(opens()).toHaveLength(3);
    const [one, two] = opens() as [HTMLElement, HTMLElement];
    expect(one.textContent?.startsWith("9.4 +4.2 for you")).toBe(true);
    expect(one.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(one);
    expect(one.getAttribute("aria-expanded")).toBe("true");
    expect(view.rows()[0]).toContain("+4.2 pts for you, dropping DeMario Douglas");
    expect(view.getByRole("button", { name: "Drop someone else for Kenny Gainwell" })).toBeTruthy();
    fireEvent.click(two);
    expect(one.getAttribute("aria-expanded")).toBe("false");
    expect(view.rows()[0]).not.toContain("dropping");
    expect(view.rows()[1]).toContain("dropping DeMario Douglas");
    fireEvent.click(two);
    expect(view.rows()[1]).not.toContain("dropping");
  });

  it("points to the move above for a player the page already suggests", async () => {
    const helps = row("Kenny Gainwell", { gain: 4.2, clearsFloor: true });
    const view = card(
      { "/free?user=Me_1": reply(200, answer({ players: [helps] })) },
      "sleeper",
      new Set(["Kenny Gainwell"]),
    );
    await settled();
    expect(view.rows()[0]).toContain("Suggested above");
    expect(view.rows()[0]).not.toContain("pts for you");
    expect(view.rows()[0]).toContain("+4.2 for you");
  });

  it("prints the number the other pages print", async () => {
    const shown = row("A", {
      player: { ...player("A", { projected: 4.4 }), shown: { projected: 5.1, counted: null } },
    });
    const doubt = row("B", {
      player: player("B", { projected: 12, counted: 7.2, injury: "Questionable" }),
    });
    const view = card({ "/free?user=Me_1": reply(200, answer({ players: [shown, doubt] })) });
    await settled();
    // The higher number stands first, whatever order the answer had them in.
    expect(view.rows()[1]).toContain("5.1");
    expect(view.rows()[1]).not.toContain("4.4");
    expect(view.rows()[0]).toContain("7.2");
    expect(view.rows()[0]).toContain("12.0 if he plays");
  });

  it("says so when nobody is free at a position", async () => {
    const view = card({
      "/free?user=Me_1": reply(200, answer()),
      "position=K": reply(200, answer({ position: "K", players: [] })),
    });
    await settled();
    fireEvent.click(view.tab("K"));
    await settled();
    expect(view.rows()).toEqual([]);
    expect(view.getByText("Nobody free at this position.")).toBeTruthy();
  });

  it("offers to try again when the read fails, and reads again", async () => {
    const replies: Record<string, Reply> = { "/free": reply(500, null) };
    const view = card(replies, "espn");
    await settled();
    // Said in place, in the card's own polite region: the page goes on without the list,
    // so it is no alert beside one the page itself may show.
    const lost = view.getByText(/The free players didn't load\./).closest(".ots-problem-row")!;
    expect(view.queryByRole("alert")).toBeNull();
    expect(lost.closest("[aria-live='polite']")).toBeTruthy();
    replies["/free"] = reply(200, answer());
    fireEvent.click(lost.querySelector("button") as HTMLButtonElement);
    expect(view.getByText("Reading the free players…")).toBeTruthy();
    await settled();
    expect(view.asked).toEqual([
      "https://s/api/v1/espn/leagues/12/free",
      "https://s/api/v1/espn/leagues/12/free",
    ]);
    expect(view.rows()).toHaveLength(1);
  });

  it("shows only the last position asked for, however late an earlier answer comes", async () => {
    let late: (said: Reply) => void = () => undefined;
    const slow = new Promise<Reply>((done) => (late = done));
    const view = card({
      "/free?user=Me_1": reply(200, answer()),
      "position=QB": slow,
      "position=TE": reply(200, answer({ position: "TE", players: [row("Juwan Johnson")] })),
    });
    await settled();
    fireEvent.click(view.tab("QB"));
    fireEvent.click(view.tab("TE"));
    await settled();
    late(reply(200, answer({ position: "QB", players: [row("Baker Mayfield")] })));
    await settled();
    expect(view.rows()).toHaveLength(1);
    expect(view.rows()[0]).toContain("Juwan Johnson");
  });

  it("is named, and its list is announced when it changes", async () => {
    const view = card({ "/free?user=Me_1": reply(200, answer()) });
    expect(view.getByRole("region", { name: "Best free players" })).toBeTruthy();
    expect(view.getByRole("group", { name: "Position" })).toBeTruthy();
    const live = view.container.querySelector("[aria-live]") as HTMLElement;
    expect(live.getAttribute("aria-busy")).toBe("true");
    await settled();
    expect(live.getAttribute("aria-busy")).toBe("false");
  });
});

describe("leaving the tab and coming back", () => {
  const address = "/free?user=Me_1";

  it("shows the list at once, as it was read, and reads it again", async () => {
    const before = card({ [address]: reply(200, answer()) });
    await settled();
    before.unmount();
    const newer = answer({ players: [row("Kenny Gainwell"), row("Tank Bigsby")] });
    const back = card({ [address]: reply(200, newer) });
    // No empty card that grows under the reader: the rows are there before the answer.
    expect(back.queryByText("Reading the free players…")).toBeNull();
    expect(back.rows().join()).toContain("Kenny Gainwell");
    expect(back.asked).toHaveLength(1);
    await settled();
    expect(back.rows().join()).toContain("Tank Bigsby");
  });

  it("keeps the list it had when the second read is lost", async () => {
    const before = card({ [address]: reply(200, answer()) });
    await settled();
    before.unmount();
    const back = card({ [address]: reply(503, null) });
    await settled();
    expect(back.rows().join()).toContain("Kenny Gainwell");
    expect(back.queryByText(/The free players didn't load/)).toBeNull();
  });

  it("keeps each position's list apart, and each league's", async () => {
    const backs = answer({ position: "RB", players: [row("Tank Bigsby")] });
    const before = card({ [address]: reply(200, answer()), "position=RB": reply(200, backs) });
    await settled();
    fireEvent.click(before.tab("RB"));
    await settled();
    before.unmount();
    const back = card({});
    expect(back.rows().join()).toContain("Kenny Gainwell");
    expect(back.rows().join()).not.toContain("Tank Bigsby");
    fireEvent.click(back.tab("RB"));
    expect(back.rows().join()).toContain("Tank Bigsby");
    back.unmount();
    // ESPN's league 12 is another league: nothing kept for it.
    const other = card({}, "espn");
    expect(other.getByText("Reading the free players…")).toBeTruthy();
  });

  it("a lost first read is not kept, and forgetting empties the memory", async () => {
    const asking = {
      fetch: (() => Promise.resolve(reply(503, null))) as unknown as LeagueFetch,
      serverUrl: "https://s",
      token: "",
      leagueId: "12",
      platform: "sleeper" as const,
      username: "Me_1",
    };
    expect((await loadFreeKept(asking, null)).kind).toBe("failed");
    expect(keptFree(asking, null)).toBeNull();
    const good = {
      ...asking,
      fetch: (() => Promise.resolve(reply(200, answer()))) as unknown as LeagueFetch,
    };
    expect((await loadFreeKept(good, null)).kind).toBe("ok");
    expect(keptFree(asking, null)?.kind).toBe("ok");
    expect(keptFree(asking, "RB")).toBeNull();
    forgetFree();
    expect(keptFree(asking, null)).toBeNull();
  });
});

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

/** Stands in for the card: says which players it was told are suggested above. */
function Stand(props: {
  readonly suggested?: ReadonlySet<string>;
  readonly find?: ComponentChildren;
  readonly foot?: ComponentChildren;
}) {
  return (
    <section data-testid="free">
      {props.find}
      <span data-testid="told">{[...(props.suggested ?? [])].join(",")}</span>
      <div data-testid="foot">{props.foot}</div>
    </section>
  );
}

function Look(props: { readonly inside?: boolean }) {
  return <div data-testid="find" data-inside={String(props.inside === true)} />;
}

const tab = (given: WaiverAdvice, free = true) =>
  render(
    <AdviceView
      advice={given}
      now={0}
      onRefresh={() => undefined}
      find={<Look />}
      {...(free ? { free: <Stand /> } : {})}
    />,
  );

const move = {
  add: player("Kenny Gainwell"),
  drop: player("DeMario Douglas"),
  gain: 4,
  bid: null,
  addable: "now",
  after: [],
  dropStarts: false,
  fromNextWeek: false,
  overLimit: null,
  toIr: null,
  weeksLeft: null,
} as WaiverAdvice["moves"][number];

describe("where the card stands on Waivers", () => {
  it("holds the look-up field, and stands before Trending", () => {
    const view = tab(advice());
    const card = view.getByTestId("free");
    expect(card.contains(view.getByTestId("find"))).toBe(true);
    expect(view.getByTestId("find").dataset.inside).toBe("true");
    const trending = view.getByRole("heading", { name: /Trending/ });
    const after = Node.DOCUMENT_POSITION_FOLLOWING;
    expect(card.compareDocumentPosition(trending) & after).toBeTruthy();
  });

  it("leaves the look-up its own card where there is no free list", () => {
    const view = tab(advice(), false);
    expect(view.getByTestId("find").dataset.inside).toBe("false");
  });

  it("stands in the wide column under the moves from two columns up", () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: true,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const view = tab(advice({ moves: [move] }));
    expect(view.getByTestId("free").closest(".otl-wv-left")).toBeTruthy();
  });

  it("is told who the moves above already suggest", () => {
    const view = tab(advice({ moves: [move] }));
    expect(view.getByTestId("told").textContent).toBe("Kenny Gainwell");
  });

  it.each([
    advice({ bestBall: true }),
    advice({ addsOff: true }),
    advice({ guillotine: { youAreOut: true, over: false, teams: [], gone: [] } as never }),
  ])("is not there with nothing to pick up (%#)", (given) => {
    expect(tab(given).queryByTestId("free")).toBeNull();
  });
});

describe("the moves card with nothing to claim", () => {
  const flat = (view: ReturnType<typeof tab>) => view.container.querySelector(".otl-flat");

  it("is one calm row, and its fold goes to the free players card", () => {
    const view = tab(advice());
    expect(flat(view)?.textContent).toContain("No add beats your roster");
    expect(flat(view)?.querySelector("details")).toBeNull();
    expect(view.getByTestId("foot").textContent).toContain("About these numbers");
    expect(view.getByRole("heading", { name: "Week 16 waiver moves" })).toBeTruthy();
  });

  it("keeps the money left to bid", () => {
    expect(flat(tab(advice({ budgetLeft: 37 })))?.textContent).toContain("$37 left to bid");
  });

  it("keeps its fold where there is no free list", () => {
    expect(flat(tab(advice(), false))?.querySelector("details")).toBeTruthy();
  });

  const stream = {
    add: player("Steelers", { position: "DEF" }),
    addPoints: 9,
    addable: "now",
    bid: null,
    current: null,
    currentPoints: 0,
    drop: null,
    needsDrop: false,
  } as const;
  const back = { player: player("Back"), drop: null, toIr: null, noRoom: false };

  it.each([
    ["a move", advice({ moves: [move] })],
    ["a defense to add", advice({ linesAt: "2026-12-22T00:00:00Z", streams: [stream] })],
    ["someone to move out of IR", advice({ irReturns: [back] as never })],
    ["a lock", advice({ lockHold: "ir" })],
    ["a note", advice({ notes: ["A note."] })],
    ["a time to look again", advice({ lookAgain: "2026-12-22T18:00:00Z" })],
    ["pickups switched off", advice({ addsOff: true })],
  ])("stays a whole card with %s", (_, given) => {
    const view = tab(given);
    expect(flat(view)).toBeNull();
    expect(view.queryByTestId("foot")?.textContent ?? "").toBe("");
  });
});

describe("how owned a free player is", () => {
  const listed = answer({
    players: [
      row("Kenny Gainwell", { owned: 62, started: 41, gain: 0.9, addable: "now" }),
      row("Not Listed", { gain: null }),
    ],
  });

  it("stands on his row, and with his starts in the opened one", async () => {
    const view = card({ "free?user=Me_1": reply(200, listed) });
    await settled();
    const [first, second] = view.rows();
    expect(first).toContain("62% owned");
    expect(second).not.toContain("owned");
    fireEvent.click(view.getByRole("button", { name: /points this week, Kenny Gainwell/ }));
    expect(view.rows()[0]).toContain("Owned in 62%, started in 41%.");
    expect(view.container.textContent).not.toContain("Owned is on Sleeper");
  });

  it("is called Sleeper's in an ESPN league", async () => {
    const view = card({ "leagues/12/free": reply(200, listed) }, "espn");
    await settled();
    expect(view.container.textContent).toContain("Owned is on Sleeper.");
    fireEvent.click(view.getByRole("button", { name: /points this week, Kenny Gainwell/ }));
    expect(view.rows()[0]).toContain("Owned on Sleeper in 62%, started in 41%.");
  });

  it("says nothing without a number", async () => {
    const view = card({ "leagues/12/free": reply(200, answer()) }, "espn");
    await settled();
    expect(view.container.textContent).not.toMatch(/owned|Owned/);
  });
});

describe("the groups", () => {
  const at = (name: string, position: WaiverPlayer["position"], points: number, over = {}) =>
    row(name, { player: player(name, { position, projected: points }), ...over });
  const players = [
    at("Low Back", "RB", 4),
    at("High Back", "RB", 11),
    at("Off Back", "RB", 15, { state: "bye" }),
    at("Done Catch", "WR", 9, { state: "started", kickoff: "2020-09-13T17:00:00Z" }),
    at("Helper", "WR", 6, { gain: 1.5, clearsFloor: true }),
    at("Big Helper", "TE", 5, { gain: 3, clearsFloor: true }),
  ];

  async function shown(over: Partial<FreePlayersAnswer> = {}) {
    const view = card({ "/free?user=Me_1": reply(200, answer({ players, ...over })) });
    await settled();
    const groups = () =>
      [...view.container.querySelectorAll(".otl-free-group")].map((group) => [
        group.querySelector("h3")?.textContent,
        ...[...group.querySelectorAll(".otl-job-title")].map((name) => name.textContent),
      ]);
    return { ...view, groups };
  }

  it("puts those who would help first, then each position by points, the done ones last", async () => {
    const view = await shown();
    expect(view.groups()).toEqual([
      ["Would help you", "Big Helper", "Helper"],
      ["Running backs", "High Back", "Low Back", "Off Back"],
      ["Receivers", "Done Catch"],
    ]);
    expect(view.rows()[4]).toMatch(/Bye\s+this week/);
    expect(view.rows()[4]).not.toContain("–");
    expect(view.rows()[5]).toMatch(/Played\s+this week/);
  });

  it("opens a position's tab from its group, as one plain list", async () => {
    const view = await shown();
    fireEvent.click(view.getByRole("button", { name: "All running backs" }));
    expect(view.tab("RB").getAttribute("aria-pressed")).toBe("true");
    expect(document.activeElement).toBe(view.tab("RB"));
    await settled();
    expect(view.groups()).toEqual([]);
    expect(view.asked[1]).toContain("position=RB");
  });

  it("keeps the look-up field shut until the magnifier or a name from site search", () => {
    const find = <input aria-label="field" />;
    const asking = {
      fetch: (() => Promise.resolve(reply(500, null))) as unknown as LeagueFetch,
      serverUrl: "https://s",
      token: "t",
      platform: "sleeper" as const,
      leagueId: "12",
      username: "Me_1",
    };
    const view = render(<FreePlayers {...asking} find={find} />);
    const field = () => view.container.querySelector<HTMLElement>(".otl-free-field")!;
    const look = view.getByRole("button", { name: "Look up a player" });
    expect(field().hidden).toBe(true);
    fireEvent.click(look);
    expect(field().hidden).toBe(false);
    expect(look.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(look);
    expect(field().hidden).toBe(true);
    void act(() => wishFind("Kenny"));
    expect(field().hidden).toBe(false);
    takeFindWish();
  });
});
