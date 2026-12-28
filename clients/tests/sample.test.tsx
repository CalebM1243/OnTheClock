// The sample league (/app/sample/, issue #2533): its answers agree with each other, anything
// it has no answer for says so, and it keeps to its own storage.
import { cleanup, render } from "@testing-library/preact";
import { describe, expect, it } from "vitest";

import { AroundLeague } from "../src/league/AroundLeague";
import { NOT_IN_SAMPLE, sampleFetch } from "../src/sample/answers";
import { lineup, matchup } from "../src/sample/league/lineup";
import { stories } from "../src/sample/league/recap";
import { transactions } from "../src/sample/league/race";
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
      [`${ASK}/rivalries`, "GET", 404],
      [`${ASK}/story?week=99`, "GET", 404],
      ["/api/v1/yahoo/account", "GET", 404],
      [`${ASK}/followed/s1`, "PUT", 422],
      [`${ASK}/trade-analysis`, "POST", 422],
    ] as const) {
      const answer = await sampleFetch(address, { method });
      expect([address, answer.status]).toEqual([address, status]);
      expect(await answer.json()).toEqual({ detail: NOT_IN_SAMPLE });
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
