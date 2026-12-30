/** Ways to start a draft, compared (#3230). Every league and player is made up. */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { OpeningOut, OpeningsOut } from "../src/core/api.gen";
import { FirstRounds } from "../src/league/FirstRounds";
import { comparable, planOf, share, titled, verdict, type Opening } from "../src/league/starts";
import type { PracticeFetch } from "../src/practice/load";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const start = (opening: Opening, behind: number | null, there = 24): OpeningOut => ({
  opening,
  behind,
  there: behind === null ? 0 : there,
  turns:
    behind === null
      ? []
      : [1, 2].map((round) => ({
          pickNo: round * 10,
          round,
          position: opening === "player" ? "WR" : opening,
          times: 300,
          of: 384,
          players: [
            {
              playerId: `${opening}${round}`,
              name: `${opening} Able ${round}`,
              position: "WR",
              nflTeam: "KC",
              times: 192,
            },
            {
              playerId: `${opening}${round}b`,
              name: `${opening} Baker ${round}`,
              position: "WR",
              nflTeam: null,
              times: 1,
            },
          ],
        })),
});
const FOUR = [start("RB", 0), start("WR", 9), start("QB", 10), start("TE", 52)];
const answer = (starts: readonly OpeningOut[] = FOUR): OpeningsOut => ({
  state: "done",
  done: 24,
  total: 24,
  tries: 16,
  playedAt: null,
  starts,
  message: null,
  leftOut: ["Traded picks are not used."],
});
const setup = (more: Partial<LeagueSetup> = {}): LeagueSetup => ({
  ...DEFAULT_SETUP,
  teams: 12,
  slot: 4,
  ...more,
});

describe("what a start's points say", () => {
  it("calls nine points about the same, and ten a difference", () => {
    expect(FOUR.map((s) => verdict(s, FOUR))).toEqual([
      "About the same",
      "About the same",
      "10 points fewer",
      "52 points fewer",
    ]);
  });

  it("names the best only when nothing is close to it", () => {
    const apart = [start("RB", 0), start("WR", 10), start("player", null)];
    expect(apart.map((s) => verdict(s, apart))).toEqual([
      "Most points",
      "10 points fewer",
      "Gone by your pick",
    ]);
  });

  it("names the rows, and never says 0%", () => {
    expect(titled("WR", null)).toBe("Receiver first");
    expect(titled("player", { id: "1", name: "Ann Able" })).toBe("Ann Able");
    expect(share(1, 384)).toBe("1%");
    expect(share(192, 384)).toBe("50%");
  });

  it("fills My plan with each round's players", () => {
    expect(planOf(FOUR[0]!).map((r) => [r.round, r.players.map((p) => p.playerId)])).toEqual([
      [1, ["sleeper:RB1", "sleeper:RB1b"]],
      [2, ["sleeper:RB2", "sleeper:RB2b"]],
    ]);
  });
});

describe("whose starts can be compared", () => {
  it.each([
    ["a one-year snake", {}, true],
    ["one named so", { formatName: "redraft" }, true],
    ["an auction", { auction: true }, false],
    ["the same order every round", { linear: true }, false],
    ["a keeper league", { formatName: "keeper" }, false],
    ["best ball", { formatName: "best ball" }, false],
    ["guillotine", { formatName: "guillotine" }, false],
  ] as const)("%s", (_, more, can) => expect(comparable(setup(more))).toBe(can));
});

/** The Board's list for the league, where a player is named. */
const BOARD = {
  season: "2027",
  source: "madeup",
  teams: 12,
  ppr: 1,
  passTd: 4,
  superflex: false,
  listField: "adp_ppr",
  unread: false,
  researchUsed: false,
  adpDays: 8,
  historyDays: 8,
  replacement: {},
  players: [
    {
      playerId: "sleeper:77",
      name: "Cy Carter",
      position: "WR",
      team: "KC",
      points: 200,
      value: 40,
      valueRank: 1,
      overallTier: 1,
      positionTier: 1,
      adp: 9.1,
    },
  ],
};

interface Sent {
  method: string;
  url: string;
  body: { player?: string | null; after?: string | null; settings?: object } | null;
}

function draw(
  answers: (body: Sent["body"]) => [number, unknown],
  { league = setup(), spot = 4 }: { league?: LeagueSetup; spot?: number } = {},
): Sent[] {
  const sent: Sent[] = [];
  const fetch: PracticeFetch = (url, init) => {
    const body = init.body === undefined ? null : (JSON.parse(init.body) as Sent["body"]);
    sent.push({ method: init.method ?? "GET", url, body });
    const [status, said]: [number, unknown] = url.includes("/starts")
      ? answers(body)
      : url.includes("/board")
        ? [200, BOARD]
        : url.includes("/first-rounds")
          ? [200, { state: "working", done: 1, total: 40, rounds: 6, runs: [] }]
          : [200, { teams: [{ teamId: "u7", name: "casey" }] }];
    return Promise.resolve({ status, ok: status < 300, json: () => Promise.resolve(said) });
  };
  render(
    <FirstRounds
      client={{ fetch, baseUrl: "https://x.test", token: "k" }}
      asked={{ platform: "sleeper", leagueId: "55", user: "casey", spot, teams: 12 }}
      setup={league}
    />,
  );
  return sent;
}

const settle = () => act(async () => void (await vi.advanceTimersByTimeAsync(0)));
const press = async (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
  await settle();
};
const compare = async () => {
  vi.useFakeTimers();
  await press("Compare ways to start");
  await press("Compare");
};
const starts = (sent: readonly Sent[]) =>
  sent.filter((s) => s.url.includes("/starts")).map((s) => [s.body?.player, s.body?.after]);

describe("the card", () => {
  it("keeps to one way to look where starts can't be compared", () => {
    draw(() => [200, answer()], { league: setup({ formatName: "keeper" }) });
    expect(screen.queryByRole("button", { name: "Compare ways to start" })).toBeNull();
    expect(screen.getByRole("button", { name: "Play it out" })).toBeTruthy();
  });

  it("compares from the person's spot, and opens a start to its rounds", async () => {
    const sent = draw(() => [200, answer()]);
    await compare();
    expect(sent.at(-1)?.body?.settings).toMatchObject({ sleeperLeague: "55", team: "u7", slot: 4 });
    const row = screen.getByRole("button", { name: /^Tight end first 52 points fewer/ });
    expect(row.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(row);
    const list = row.closest("li")!;
    expect(within(list).getByText("TE Able 1 50%")).toBeTruthy();
    expect(within(list).getByText("Round 1: TE in 78%")).toBeTruthy();
    expect(within(list).getByRole("button", { name: "Use as my plan" })).toBeTruthy();
    expect(screen.getByText(/played out in 384 drafts, not from results/)).toBeTruthy();
    expect(screen.getByText("Traded picks are not used.")).toBeTruthy();
  });

  it("goes on to the second pick, and back at once", async () => {
    const sent = draw((body) => [
      200,
      answer(body?.after === "WR" ? [start("RB", 0), start("WR", 31)] : FOUR),
    ]);
    await compare();
    await press(/^Receiver first/);
    await press("Compare the second pick");
    expect(
      screen.getByRole("heading", { name: "Your second pick, after a receiver" }),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Then a running back Most points/ })).toBeTruthy();
    await press(/^Then a receiver/);
    expect(screen.queryByRole("button", { name: "Compare the second pick" })).toBeNull();
    await press("Back to the first pick");
    expect(screen.getByRole("button", { name: /^Quarterback first/ })).toBeTruthy();
    expect(starts(sent)).toEqual([
      [null, null],
      [null, "WR"],
    ]);
  });

  it("adds a player by name, and says when he is always gone", async () => {
    const sent = draw((body) => [
      200,
      answer((body?.player ?? null) === null ? FOUR : [...FOUR, start("player", null)]),
    ]);
    await compare();
    await press("Add a player to compare");
    fireEvent.input(screen.getByRole("searchbox"), { target: { value: "cart" } });
    await press(/Cy Carter/);
    expect(starts(sent).at(-1)).toEqual(["77", null]);
    expect(screen.getByText("Gone by your pick")).toBeTruthy();
    expect(screen.getByText("He was taken before your pick in all 24 drafts.")).toBeTruthy();
  });

  it("says how often he was there, when not always", async () => {
    draw(() => [200, answer([start("RB", 0), start("QB", 20, 7)])]);
    await compare();
    await press(/^Quarterback first/);
    expect(screen.getByText(/Still there in 7 of 24 drafts/)).toBeTruthy();
  });

  it("stops what is being played when the other way to look is chosen", async () => {
    const working = { ...answer([]), state: "working", done: 3 };
    const sent = draw(() => [200, working]);
    await compare();
    expect(screen.getByRole("status").textContent).toBe("Comparing: 3 of 24 drafts");
    await press("What we'd do");
    expect(sent.at(-1)?.method).toBe("DELETE");
    await press("Play it out");
    await press("Compare ways to start");
    expect(sent.at(-1)?.method).toBe("DELETE");
    expect(screen.getByRole("button", { name: "Compare" })).toBeTruthy();
  });

  it("says why it can't, and tries again", async () => {
    let tries = 0;
    draw(() => {
      tries += 1;
      return tries === 1 ? [429, { detail: "Others are being played out." }] : [200, answer()];
    });
    await compare();
    expect(screen.getByRole("alert").textContent).toContain("Others are being played out");
    await press("Try again");
    expect(screen.getByRole("button", { name: /^Running back first/ })).toBeTruthy();
  });

  it("asks for the spot first, and forgets the answers of another", async () => {
    const sent = draw(() => [200, answer()], { spot: 0 });
    vi.useFakeTimers();
    await press("Compare ways to start");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Compare" }).disabled).toBe(true);
    const spot = screen.getByRole("combobox", { name: "Your draft spot" });
    for (const value of ["7", "8"]) {
      fireEvent.change(spot, { target: { value } });
      await press("Compare");
    }
    const asked = sent.filter((s) => s.url.includes("/starts"));
    expect(asked.map((s) => s.body?.settings)).toMatchObject([{ slot: 7 }, { slot: 8 }]);
  });
});
