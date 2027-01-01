/** The end of the season on Standings (issue #2572). A made-up league. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BracketTeamOut, LuckOut, PlayoffOdds } from "../src/core/api.gen";
import { standingsText } from "../src/league/chat-text";
import { endFrom, groups, howFar, myEnd } from "../src/league/HowItEnded";
import type { LeagueFetch, Platform } from "../src/league/load";
import { LiveStandingsPanel } from "../src/league/Standings";

afterEach(cleanup);

const team = (id: number) => ({
  team: id,
  wins: 10 - id,
  losses: id + 3,
  ties: 0,
  allPlayWins: 0,
  allPlayLosses: 0,
  allPlayTies: 0,
  expectedWins: 1,
  luck: 0,
  pointsFor: 1000 - id,
  pointsAgainst: 900,
  byWeek: [],
});
const TEAMS = [1, 2, 3, 4, 5, 6, 7].map(team);
const luck = (weeks: number): LuckOut => ({
  weeks: Array.from({ length: weeks }, (_, i) => i + 1),
  teams: TEAMS,
});
const label = (id: number): string => `Team ${id}`;

const row = (id: number, state: BracketTeamOut["state"], outRound: string | null) =>
  ({ team: id, state, outRound }) as BracketTeamOut;

function odds(teams: readonly BracketTeamOut[], caveats: string[] = []): PlayoffOdds {
  return {
    weeks: [],
    teams: [],
    swings: [],
    playoffTeams: 6,
    regularWeeks: 14,
    mine: 3,
    teamNames: {},
    bracket: { teams, caveats, note: null },
  } as unknown as PlayoffOdds;
}

const ON = odds([1, 2, 3, 4, 5, 6].map((id) => row(id, "in", null)));
const DONE = odds(
  [
    row(2, "champion", null),
    row(1, "out", "final"),
    row(3, "out", "semifinals"),
    row(4, "out", "semifinals"),
    row(5, "out", "quarterfinals"),
    row(6, "out", "quarterfinals"),
  ],
  ["rebuilt from the seeds"],
);

describe("what the odds say about the end", () => {
  it("groups the teams by how far they came, and numbers none", () => {
    const end = endFrom(DONE, [1, 2, 3, 4, 5, 6, 7])!;
    expect(end.champion).toBe(2);
    expect(groups(end)).toEqual([
      ["Lost the final", [1]],
      ["Out in the semifinals", [3, 4]],
      ["Out in the quarterfinals", [5, 6]],
      ["Missed the playoffs", [7]],
    ]);
    expect([myEnd(end, 2), myEnd(end, 3), myEnd(end, 7), myEnd(end, 99)]).toEqual([
      "won the title",
      "out in the semifinals",
      "missed the playoffs",
      null,
    ]);
    expect(end.notes[0]).toContain("rebuilt from the seeds");
  });

  it("puts a later numbered round above an earlier one", () => {
    const end = endFrom(
      odds([row(1, "champion", null), row(2, "out", "round 1"), row(3, "out", "round 2")]),
      [1, 2, 3],
    )!;
    expect(groups(end).map(([words]) => words)).toEqual(["Out in round 2", "Out in round 1"]);
    expect(howFar("final")).toBe("Lost the final");
  });

  it("says only that the playoffs are on before there is a champion, and nothing without a bracket", () => {
    expect(endFrom(ON, [1])).toMatchObject({ champion: null });
    expect(endFrom({ ...ON, bracket: null }, [1])).toBeNull();
  });

  it("starts the chat text with the champion", () => {
    const head = { league: null, address: "https://s" };
    const said = standingsText(head, TEAMS, label, { after: 14, champion: 2 });
    expect(said.split("\n")[1]).toBe("Champion: Team 2");
    expect(standingsText(head, TEAMS, label, { after: 14 })).not.toContain("Champion");
  });
});

function show(
  answers: (url: string) => { status: number; body: unknown },
  options: { weeks?: number | null; mine?: number; platform?: Platform } = {},
) {
  const { weeks = 14, mine = 3, platform = "sleeper" } = options;
  const asked: string[] = [];
  const fetch = vi.fn<LeagueFetch>((url) => {
    asked.push(url);
    const { status, body } = answers(url);
    return Promise.resolve({
      status,
      ok: status === 200,
      json: () => Promise.resolve(body),
    });
  });
  const open = vi.fn();
  render(
    <LiveStandingsPanel
      luck={weeks === null ? null : luck(weeks)}
      label={label}
      mine={mine}
      platform={platform}
      asking={{ fetch, serverUrl: "", token: "k", platform, leagueId: "1", username: "me" }}
      page={{
        storage: { getItem: () => null, setItem: () => undefined },
        now: () => 0,
        onOpenTab: open,
      }}
      regularWeeks={14}
    />,
  );
  return { asked, open };
}

const oddsAnswer = (found: PlayoffOdds) => (url: string) =>
  url.includes("playoff-odds") ? { status: 200, body: found } : { status: 404, body: {} };
const oddsReads = (asked: readonly string[]) => asked.filter((u) => u.includes("playoff-odds"));

describe.each(["sleeper", "espn"] as const)("Standings around the playoffs on %s", (platform) => {
  it("says nothing about the end while the regular season goes on", () => {
    const { asked } = show(oddsAnswer(DONE), { weeks: 13, platform });
    // One read, for the chances beside the records (standings-chances.test.tsx).
    expect(oddsReads(asked)).toHaveLength(1);
    expect(screen.getByRole("heading", { name: "Standings after 13 weeks" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "How it ended" })).toBeNull();
  });

  it("says the playoffs are on and leads to the bracket", async () => {
    const { open } = show(oddsAnswer(ON), { platform });
    fireEvent.click(await screen.findByRole("button", { name: "See the bracket" }));
    expect(open).toHaveBeenCalledWith("odds");
    expect(screen.getByRole("heading", { name: "Regular season, 14 weeks" })).toBeTruthy();
    expect(screen.queryByRole("region", { name: "How it ended" })).toBeNull();
    expect(screen.getByRole("region", { name: "Your place" }).textContent).toContain("behind");
  });

  it("names the champion after the final and says how yours ended", async () => {
    show(oddsAnswer(DONE), { platform });
    const card = await screen.findByRole("region", { name: "How it ended" });
    expect(card.textContent).toContain("Team 2 won the title.");
    expect(within(card).getByText("Missed the playoffs")).toBeTruthy();
    // Every team below the champion has its mark beside its name.
    expect(card.querySelectorAll(".otl-ended-teams li .ots-team")).toHaveLength(6);
    const yours = screen.getByRole("region", { name: "Your place" });
    expect(yours.textContent).toContain("3rd in the regular season, out in the semifinals");
    expect(screen.queryByRole("button", { name: "See the bracket" })).toBeNull();
  });
});

describe("Standings at the end", () => {
  it("says so when the champion is yours", async () => {
    show(oddsAnswer(DONE), { mine: 2 });
    await screen.findByRole("region", { name: "How it ended" });
    expect(screen.getByRole("region", { name: "Your place" }).textContent).toContain(
      "won the title",
    );
  });

  it("is as before when the read fails or the league has no playoffs", async () => {
    for (const status of [500, 409]) {
      const { asked } = show(() => ({ status, body: { detail: "no" } }));
      await waitFor(() => expect(oddsReads(asked)).toHaveLength(1));
      await Promise.resolve();
      expect(screen.getByRole("heading", { name: "Standings after 14 weeks" })).toBeTruthy();
      expect(screen.queryByRole("region", { name: "How it ended" })).toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();
      cleanup();
    }
  });

  it("names a guillotine league's last one standing from its recap", async () => {
    const story = {
      guillotine: true,
      champion: { team: 4, name: "x" },
      finishes: [],
      mine: 3,
      week: 9,
      finishedWeeks: [9],
      games: [],
      table: [],
      awards: [],
      recap: { headline: "", chat: "", ai: "", games: [] },
    };
    const { asked } = show((url) => ({ status: url.includes("/story") ? 200 : 404, body: story }), {
      weeks: null,
    });
    await waitFor(() => expect(asked.some((u) => u.includes("/story"))).toBe(true));
    const card = await screen.findByRole("region", { name: "How it ended" });
    expect(card.textContent).toContain("Team 4 is the last one standing.");
  });
});
