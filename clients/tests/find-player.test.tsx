/** "Look up a player" on Waivers (issue #1604): what each of the server's answers shows. */
import { cleanup, fireEvent, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { PlayerAnswer, WaiverAdvice } from "../src/core/api.gen";
import { FindPlayer } from "../src/league/FindPlayer";
import { takeFindWish, wishFind } from "../src/league/find-wish";
import type { LeagueFetch } from "../src/league/load";
import { AdviceView } from "../src/league/Waivers";

afterEach(cleanup);

const player = (over: Partial<PlayerAnswer["player"]> = {}): PlayerAnswer["player"] => ({
  playerId: "9",
  name: "Kenneth Gainwell",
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

const one = (over: Partial<PlayerAnswer> = {}): PlayerAnswer => ({
  week: 16,
  player: player(),
  status: "free",
  inReserve: false,
  owner: null,
  addable: "now",
  weeks: [{ week: 16, points: 9.4 }],
  thisWeekSource: "",
  laterWeeksSource: "",
  notes: [],
  projectionsAt: null,
  ...over,
});

const reply = (status: number, body: unknown) => ({
  ok: status === 200,
  status,
  json: () => Promise.resolve(body),
});

const choice = (name: string, team: string | null) => ({
  playerId: name,
  name,
  position: "WR",
  team,
});
const several = (...choices: ReturnType<typeof choice>[]) =>
  reply(422, { detail: { message: "fits more than one", choices } });
const NOBODY = reply(404, { detail: "No player in this league's numbers matches 'x'." });

type Reply = ReturnType<typeof reply>;

/** The card, with a server that answers each question in turn. */
function card(
  replies: (Reply | Promise<Reply>)[],
  platform: "sleeper" | "espn" | "yahoo" = "sleeper",
  defenders = false,
) {
  const asked: string[] = [];
  const fetch = ((url: string) => {
    asked.push(url);
    return Promise.resolve(replies[asked.length - 1] ?? NOBODY);
  }) as unknown as LeagueFetch;
  const view = render(
    <FindPlayer
      fetch={fetch}
      serverUrl="https://s"
      token="t"
      defenders={defenders}
      platform={platform}
      leagueId="12"
      username={platform === "sleeper" ? "Me_1" : null}
    />,
  );
  const field = view.getByRole("searchbox", { name: "Look up a player" }) as HTMLInputElement;
  const type = (name: string) => fireEvent.input(field, { target: { value: name } });
  const send = (name: string) => {
    type(name);
    fireEvent.submit(field.closest("form") as HTMLFormElement);
  };
  const said = () => view.getByRole("status").textContent;
  return { ...view, asked, field, type, send, said };
}

const settled = () => new Promise((done) => setTimeout(done, 0));

describe("looking a player up", () => {
  it("asks only when the name is sent, and not for an empty one", async () => {
    const view = card([reply(200, one())]);
    view.type("gainw");
    view.send("   ");
    expect(view.asked).toEqual([]);
    view.send(" gainw ");
    await settled();
    expect(view.asked).toEqual(["https://s/api/v1/sleeper/leagues/12/player?user=Me_1&name=gainw"]);
  });

  it("asks ESPN's address without a username", async () => {
    const view = card([NOBODY], "espn");
    view.send("A.J. Brown");
    await settled();
    expect(view.asked).toEqual(["https://s/api/v1/espn/leagues/12/player?name=A.J.%20Brown"]);
  });

  it.each([
    [{ addable: "now" as const }, "Free now"],
    [{ addable: "claim" as const }, "On waivers"],
    [{ addable: null }, "Free in your league"],
    [{ status: "taken" as const, owner: "Avery's Team" }, "On Avery's Team"],
    [{ status: "taken" as const }, "On another team"],
    [{ status: "yours" as const }, "On your team"],
  ])("shows one player and where he is (%o)", async (over, words) => {
    const view = card([reply(200, one({ player: player({ injury: "Questionable" }), ...over }))]);
    view.send("gainwell");
    await settled();
    const row = view.getByRole("listitem").textContent ?? "";
    for (const part of ["Kenneth Gainwell", "RB", "PIT", "9.4 pts this week", words])
      expect(row).toContain(part);
    expect(row).toMatch(/Q/);
    expect(view.said()).toBe("1 player found.");
  });

  it("prints the number the other pages print, where the server sends it", async () => {
    const shown = { projected: 12.5, counted: 6.2 };
    const view = card([reply(200, one({ player: { ...player(), shown } }))]);
    view.send("gainwell");
    await settled();
    expect(view.getByRole("listitem").textContent).toContain("6.2 pts this week");
  });

  it("lists several, leaving out those with no club", async () => {
    const view = card([several(choice("A Smith", "KC"), choice("B Smith", null))]);
    view.send("smith");
    await settled();
    expect(view.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      expect.stringContaining("A Smith"),
    ]);
    expect(view.said()).toBe("1 player fits. Tap him.");
  });

  it("lists them all when none has a club", async () => {
    const view = card([several(choice("A Smith", null), choice("B Smith", null))]);
    view.send("smith");
    await settled();
    expect(view.getAllByRole("listitem")).toHaveLength(2);
    expect(view.said()).toBe("2 players fit. Tap yours.");
  });

  it("asks for the first name when the server names as many as it will", async () => {
    const eight = Array.from({ length: 8 }, (_, i) => choice(`S${i} Smith`, "KC"));
    const view = card([several(...eight)]);
    view.send("smith");
    await settled();
    expect(view.said()).toBe("8 players fit. Tap yours. Add his first name to see fewer.");
  });

  it.each([
    ["sleeper", "Nobody by that name among the players we rate. We don't rate defenders."],
    ["yahoo", "Nobody by that name among the players we rate. We don't rate defenders."],
    ["espn", "No player by that name in your league's numbers."],
  ] as const)("says what a league with defenders lacks on %s", async (platform, words) => {
    const view = card([NOBODY], platform, true);
    view.send("zzz");
    await settled();
    expect(view.said()).toBe(words);
  });

  it("says when nobody has the name", async () => {
    const view = card([NOBODY]);
    view.send("zzz");
    await settled();
    expect(view.said()).toBe("No player by that name in your league's numbers.");
    expect(view.queryByRole("list")).toBeNull();
  });

  it.each([
    reply(503, { detail: "Sleeper isn't answering right now." }),
    reply(404, { detail: "League not found" }),
    // The account has too many calculations waiting (issue #1926).
    reply(429, { detail: "Your other leagues are still being worked out. Try again in a minute." }),
    reply(200, {}),
  ])("offers Try again after a failed read, keeping the name (%o)", async (failed) => {
    const view = card([failed, reply(200, one())]);
    view.send("gainwell");
    await settled();
    expect(view.getByRole("alert").textContent).toContain("That player didn't load.");
    expect(view.field.value).toBe("gainwell");
    view.type("something else");
    fireEvent.click(view.getByText("Try again"));
    await settled();
    expect(view.asked[1]).toContain("name=gainwell");
    expect(view.getByRole("listitem").textContent).toContain("Kenneth Gainwell");
  });

  it("shows the last search, however late the first answers", async () => {
    let answer: (value: Reply) => void = () => undefined;
    const slow = new Promise<Reply>((done) => (answer = done));
    const view = card([slow, NOBODY]);
    view.send("gainwell");
    view.send("zzz");
    await settled();
    answer(reply(200, one()));
    await settled();
    expect(view.said()).toBe("No player by that name in your league's numbers.");
    expect(view.queryByRole("list")).toBeNull();
  });

  it("replaces the rows on a new search", async () => {
    const view = card([reply(200, one()), NOBODY]);
    view.send("gainwell");
    await settled();
    view.send("zzz");
    expect(view.queryByRole("list")).toBeNull();
    await settled();
    expect(view.queryByRole("list")).toBeNull();
  });
});

describe("a name from site search", () => {
  // Cards of earlier tests stop listening a moment after they are taken down.
  beforeEach(settled);
  afterEach(() => void takeFindWish());

  it("is kept for a minute and handed over once", () => {
    wishFind("gainwell", 1_000);
    expect(takeFindWish(61_000)).toBe("gainwell");
    expect(takeFindWish(61_000)).toBeNull();
    wishFind("gainwell", 1_000);
    expect(takeFindWish(61_001)).toBeNull();
  });

  it("is looked up as the card opens, without a tap", async () => {
    wishFind("gainwell");
    const view = card([reply(200, one())]);
    await settled();
    expect(view.field.value).toBe("gainwell");
    expect(view.asked).toEqual([
      "https://s/api/v1/sleeper/leagues/12/player?user=Me_1&name=gainwell",
    ]);
    expect(view.getByRole("listitem").textContent).toContain("Kenneth Gainwell");
    expect(takeFindWish()).toBeNull();
  });

  it("is looked up on a card that is already open", async () => {
    const view = card([several(choice("A.J. Brown", "PHI"), choice("Amon-Ra St. Brown", "DET"))]);
    wishFind("brown");
    await settled();
    expect(view.field.value).toBe("brown");
    expect(view.asked.length).toBe(1);
    expect(view.getAllByRole("listitem").length).toBe(2);
  });

  it("brings the card onto the screen again once the answer is there", async () => {
    const shown: string[] = [];
    const had = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = function (this: Element) {
      shown.push(this.querySelector("ul") === null ? "asking" : "answered");
    };
    try {
      wishFind("brown");
      card([several(choice("A.J. Brown", "PHI"), choice("Amon-Ra St. Brown", "DET"))]);
      await settled();
      expect(shown.at(-1)).toBe("answered");
    } finally {
      Element.prototype.scrollIntoView = had;
    }
  });

  it("stops listening when the card goes", async () => {
    const view = card([]);
    view.unmount();
    await settled();
    wishFind("gainwell");
    expect(view.asked).toEqual([]);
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

const tab = (given: WaiverAdvice) =>
  render(
    <AdviceView
      advice={given}
      now={0}
      onRefresh={() => undefined}
      find={<section data-testid="find" />}
    />,
  );

describe("where the card stands on Waivers", () => {
  it("is after the moves and before Trending", () => {
    const view = tab(advice());
    const card = view.getByTestId("find");
    const moves = view.getByText("Week 16 waiver moves");
    const trending = view.getByRole("heading", { name: /Trending/ });
    const after = Node.DOCUMENT_POSITION_FOLLOWING;
    expect(moves.compareDocumentPosition(card) & after).toBeTruthy();
    expect(card.compareDocumentPosition(trending) & after).toBeTruthy();
  });

  it.each([
    advice({ bestBall: true }),
    advice({ addsOff: true }),
    advice({
      guillotine: { youAreOut: true, over: false, teams: [], gone: [] } as never,
    }),
  ])("is not there with nothing to pick up (%#)", (given) => {
    expect(tab(given).queryByTestId("find")).toBeNull();
  });
});

describe("inside the free players card", () => {
  it("is a field with no card or heading, named for screen readers", () => {
    const fetch = (() => Promise.resolve(NOBODY)) as unknown as LeagueFetch;
    const view = render(
      <FindPlayer
        inside
        fetch={fetch}
        serverUrl="https://s"
        token="t"
        platform="sleeper"
        leagueId="12"
        username="Me_1"
      />,
    );
    expect(view.queryByRole("heading")).toBeNull();
    expect(view.container.querySelector("section")).toBeNull();
    const field = view.getByRole("searchbox", { name: "Look up a player" }) as HTMLInputElement;
    expect(field.placeholder).toBe("Look up any player");
  });
});
