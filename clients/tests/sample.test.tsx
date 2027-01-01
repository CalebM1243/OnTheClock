// The sample league (/app/sample/, issue #2533): its answers agree with each other, anything
// it has no answer for says so, and it keeps to its own storage.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { describe, expect, it } from "vitest";

import { AroundLeague } from "../src/league/AroundLeague";
import { OnlyPages } from "../src/league/limit";
import { NOT_IN_SAMPLE, sampleFetch } from "../src/sample/answers";
import { lineup, matchup } from "../src/sample/league/lineup";
import { nflGames, prizes, regret } from "../src/sample/league/newest";
import { stories } from "../src/sample/league/recap";
import { power, transactions } from "../src/sample/league/race";
import { SAMPLE_PAGES } from "../src/sample/pages";
import { SampleApp, sampleStore } from "../src/sample/SampleApp";
import { people } from "../src/sample/league/players";
import { tradeLeague } from "../src/sample/league/trade";
import { free, waivers } from "../src/sample/league/week";
import { playerList, playerView } from "../src/sample/player-views";

const ASK = "/api/v1/sleeper/leagues/100000000000000002";

describe("the sample league", () => {
  it("shows one player's points the same on Lineup and Matchups", () => {
    const onMatchup = new Map(
      matchup.seats.map((seat) => [seat.mine.playerId, seat.mine.projected]),
    );
    for (const { player } of lineup.setSeats) {
      expect(onMatchup.get(player.playerId)).toBe(player.projected);
    }
    expect(matchup.mine.projected).toBe(lineup.pointsSet);
    expect(matchup.theirs.projected).toBe(lineup.opponentPoints);
  });

  it("never says its made-up scores were read on ESPN", () => {
    const around = lineup.around;
    if (!around) throw new Error("the sample has no scores around the league");
    const page = render(
      <AroundLeague around={around} mine="1" now={Date.parse("2026-12-28T12:00:00Z")} />,
    ).container;
    expect(page.textContent).toContain("Around the league");
    expect(page.textContent).not.toMatch(/ago|read on ESPN/);
    cleanup();
  });

  it("offers the TV page to a real league, and not in the sample", () => {
    const around = lineup.around;
    const now = Date.parse("2026-12-28T12:00:00Z");
    const real = render(<AroundLeague around={around} mine="1" now={now} />).container;
    expect(real.textContent).toContain("Put these games on a TV");
    cleanup();
    const sample = render(
      <OnlyPages.Provider value={SAMPLE_PAGES}>
        <AroundLeague around={around} mine="1" now={now} />
      </OnlyPages.Provider>,
    ).container;
    expect(sample.textContent).not.toContain("Put these games on a TV");
    cleanup();
  });

  it("opens a rival's team without asking for the person's notes on it", async () => {
    const page = globalThis as { sampleMissed?: string[] };
    page.sampleMissed = [];
    render(<SampleApp serverUrl="https://otc.example" startHash="#standings" />);
    const discs = await screen.findAllByRole("button", { name: /team details$/ });
    const rival = discs.find((disc) => disc.dataset["team"] !== "1");
    if (rival === undefined) throw new Error("no rival on Standings");
    fireEvent.click(rival);
    // Its record comes with whose team is whose, which is when a note would be asked for.
    await within(await screen.findByRole("dialog")).findByText(/\d(st|nd|rd|th) of 12/);
    await new Promise((done) => setTimeout(done, 50));
    expect(page.sampleMissed.filter((asked) => asked.includes("mate-notes"))).toEqual([]);
    cleanup();
  });

  it("adds each recap's players up to the score the standings count", () => {
    const totals = new Map<number, number>();
    for (const story of Object.values(stories)) {
      for (const game of story.games) {
        for (const side of [game.first, game.second]) {
          const sum = side.starters.reduce((total, p) => total + p.points, 0);
          expect(sum).toBeCloseTo(side.points, 5);
          totals.set(side.team, (totals.get(side.team) ?? 0) + side.points);
        }
      }
    }
    for (const row of transactions.luck.teams) {
      expect(totals.get(row.team)).toBeCloseTo(row.pointsFor, 1);
    }
  });

  it("answers what it has, and says so for the rest", async () => {
    expect((await sampleFetch(`${ASK}/lineup?user=sundayscaries`)).status).toBe(200);
    expect((await sampleFetch(`${ASK}/story?week=3`)).status).toBe(200);
    const free = await (await sampleFetch(`${ASK}/free?position=QB`)).json();
    expect(free.players.every((p: { player: { position: string } }) => p.player.position === "QB"));

    for (const [address, method, status] of [
      [`${ASK}/followed/s1`, "PUT", 422],
      [`${ASK}/trade-analysis`, "POST", 422],
    ] as const) {
      const answer = await sampleFetch(address, { method });
      expect([address, answer.status]).toEqual([address, status]);
      expect(await answer.json()).toEqual({ detail: NOT_IN_SAMPLE });
    }
  });

  it("is loud about an address it has no answer for", async () => {
    for (const address of [`${ASK}/rules`, `${ASK}/story?week=99`, "/api/v1/yahoo/account"])
      await expect(sampleFetch(address)).rejects.toThrow(`no answer for GET`);
  });

  it("shows each of the six games with its own two teams, no player on two", async () => {
    const seen = new Map<string, string>();
    const games = lineup.around.games;
    expect(games).toHaveLength(6);
    for (const game of games) {
      const got = await sampleFetch(`${ASK}/lineup/matchup?team=${game.second.teamId}`);
      const both = (await got.json()) as typeof matchup;
      expect([both.mine.teamId, both.theirs.teamId].sort()).toEqual(
        [game.first.teamId, game.second.teamId].sort(),
      );
      for (const seat of both.seats)
        for (const [side, player] of [
          [both.mine, seat.mine],
          [both.theirs, seat.theirs],
        ] as const) {
          if (player === null) continue;
          expect(seen.get(player.playerId) ?? side.teamId).toBe(side.teamId);
          seen.set(player.playerId, side.teamId);
        }
    }
    expect(seen.size).toBe(6 * 2 * 9);
  });

  it("tells one story of records and points", () => {
    for (const team of transactions.luck.teams) {
      let wins = 0;
      let points = 0;
      for (const story of Object.values(stories))
        for (const game of story.games) {
          const side = [game.first, game.second].find((one) => one.team === team.team);
          if (side === undefined) continue;
          points += side.points;
          if (game.winner === team.team) wins += 1;
        }
      expect([team.team, team.wins]).toEqual([team.team, wins]);
      expect(team.pointsFor).toBeCloseTo(points, 1);
      const ranked = power.teams.find((one) => one.team === team.team);
      expect(ranked?.averagePoints).toBeCloseTo(points / transactions.luck.weeks.length, 0);
    }
  });

  it("keeps what is saved in a store of its own", () => {
    localStorage.setItem("ontheclock.league.platform.v1", "espn");
    const store = sampleStore();
    store.setItem("ontheclock.league.platform.v1", "yahoo");
    expect(localStorage.getItem("ontheclock.league.platform.v1")).toBe("espn");
    expect(sampleStore().getItem("ontheclock.league.platform.v1")).toBe("sleeper");
    localStorage.clear();
  });

  it("gives every player one set of numbers, on his page and everywhere else", () => {
    const shown = new Map<string, number>();
    for (const seat of lineup.setSeats) shown.set(seat.player.playerId, seat.player.projected);
    for (const seat of matchup.seats)
      for (const player of [seat.mine, seat.theirs])
        if (player !== null) shown.set(player.playerId, player.projected);
    for (const row of waivers.roster) shown.set(row.playerId, row.projected);
    for (const player of free.players) shown.set(player.player.playerId, player.thisWeek);
    const rest = new Map(
      tradeLeague.teams.flatMap((t) => t.players.map((p) => [p.playerId, p.rosPoints] as const)),
    );
    for (const person of people) {
      const view = playerView(person.id);
      const week = view?.ahead?.weeks[0]?.points;
      expect([person.id, shown.get(person.id) ?? week]).toEqual([person.id, week]);
      expect(view?.restPoints).toBeCloseTo(rest.get(person.id) ?? view?.restPoints ?? 0, 1);
      expect(view?.ahead?.weeks.slice(1).reduce((n, w) => n + w.points, 0)).toBeCloseTo(
        view?.restPoints ?? 0,
        0,
      );
      expect(view?.season?.points).toBeCloseTo(
        view?.games.reduce((n, g) => n + (g.points ?? 0), 0) ?? 0,
        1,
      );
    }
    // What the recaps count for a player is what his page says of that week.
    for (const [week, story] of Object.entries(stories))
      for (const game of story.games)
        for (const side of [game.first, game.second])
          for (const starter of side.starters)
            expect(playerView(starter.playerId)?.games[Number(week) - 1]?.points).toBe(
              starter.points,
            );
  });

  it("has a player on a bye and one who is out, and both read right", () => {
    const out = people.filter((p) => p.injury === "Out");
    const off = people.filter((p) => p.opponent === null);
    expect(out).toHaveLength(1);
    expect(off.length).toBeGreaterThan(0);
    for (const person of [...out, ...off]) expect(person.projected).toBe(0);
    const view = playerView(off[0]?.id ?? "");
    expect([view?.byeWeek, view?.matchup]).toEqual([10, null]);
  });

  it("lists every player, a page at a time", () => {
    const first = playerList(new URLSearchParams("over=season&sort=points&page=1"));
    expect(first.total).toBe(people.length);
    expect(first.more).toBe(true);
    const free = playerList(new URLSearchParams("who=free&position=QB&over=1"));
    expect(free.players.every((p) => p.status === "free" && p.position === "QB")).toBe(true);
  });

  it("lists only the pages it has", () => {
    expect([...SAMPLE_PAGES]).toEqual([
      "standings",
      "power",
      "odds",
      "story",
      "history",
      "players",
      "rosters",
      "weekly",
      "prizes",
    ]);
  });

  it("gives Week by week each week's best lineup, never below the score", async () => {
    const got = await sampleFetch(`${ASK}/transactions`);
    const { regret: best } = (await got.json()) as { regret: typeof regret };
    expect(best.teams).toHaveLength(12);
    for (const team of best.teams) {
      expect(team.weeks).toHaveLength(best.weeks);
      for (const week of team.weeks) expect(week.best).toBeGreaterThanOrEqual(week.actual);
    }
  });

  it("pays each finished week's prize to that week's best score", () => {
    const weekly = prizes.rows.filter((row) => row.kind === "weekly");
    const weeks = Array.from({ length: regret.weeks }, (_, i) => i + 1);
    expect(weekly.map((row) => row.week)).toEqual(weeks);
    for (const row of weekly) {
      const scores = regret.teams.map(
        (team) => team.weeks.find((w) => w.week === row.week)?.actual ?? 0,
      );
      expect(row.value).toBe(Math.max(...scores));
    }
    const decided = prizes.totals.reduce((total, t) => total + t.won, 0);
    expect(decided).toBe(weekly.reduce((total, row) => total + row.amount, 0));
  });

  it("answers Your Sunday: the week's games and the one league", async () => {
    const games = await (await sampleFetch("/api/v1/nfl/games")).json();
    expect(games).toEqual(nflGames);
    const clubs = nflGames.games.flatMap((game) => [game.home, game.away]);
    expect(new Set(clubs).size).toBe(clubs.length);
    // Each of your starters with a game this week is in one of them.
    for (const { player } of lineup.setSeats) {
      if (player.kickoff !== null && player.team !== null) expect(clubs).toContain(player.team);
    }
    const leagues = await sampleFetch("/api/v1/sleeper/users/sundayscaries/leagues");
    expect(((await leagues.json()) as unknown[]).length).toBe(1);
  });
});
