// The sample league (/app/sample/, issue #2533): its answers agree with each other, anything
// it has no answer for says so, and it keeps to its own storage.
import { cleanup, render } from "@testing-library/preact";
import { describe, expect, it } from "vitest";

import { AroundLeague } from "../src/league/AroundLeague";
import { OnlyPages } from "../src/league/limit";
import { NOT_IN_SAMPLE, sampleFetch } from "../src/sample/answers";
import { lineup, matchup } from "../src/sample/league/lineup";
import { stories } from "../src/sample/league/recap";
import { power, transactions } from "../src/sample/league/race";
import { SAMPLE_PAGES } from "../src/sample/pages";
import { sampleStore } from "../src/sample/SampleApp";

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

  it("lists only the pages it has", () => {
    expect([...SAMPLE_PAGES]).toEqual(["standings", "power", "odds", "story", "history"]);
  });
});
