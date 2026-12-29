/** What is sent to ESPN for a confirmed lineup change, and when nothing is (issue #2010). */
import { describe, expect, it, vi } from "vitest";

import { sendLineup } from "../src/extension/espn-write";
import { isMade, type LineupChange, planChange } from "../src/extension/lineup-write";
import { LEAGUE_ID, OWNER, StandInEspn } from "./stand-in-espn";

const plan = (espn: StandInEspn, moves: Record<number, number>) =>
  planChange(espn.order(moves), espn.league());

function changeOf(espn: StandInEspn, moves: Record<number, number>): LineupChange {
  const planned = plan(espn, moves);
  if (!("change" in planned)) throw new Error(planned.refused);
  return planned.change;
}

describe("the moves", () => {
  it.each([
    ["a quarterback", { 10: 0, 1: 20 }],
    ["a running back", { 11: 2, 2: 20 }],
    ["a receiver", { 12: 4, 4: 20 }],
    ["a tight end", { 13: 6, 6: 20 }],
    ["a kicker", { 14: 17, 9: 20 }],
    ["a defense, whose number is below zero", { [-16002]: 16, [-16012]: 20 }],
    ["into one of two flex spots", { 12: 23, 7: 20 }],
    ["a swap that needs another starter to move first", { 11: 2, 2: 23, 8: 20 }],
    ["two starters who change places", { 2: 23, 7: 2 }],
    ["two swaps at once", { 10: 0, 1: 20, 13: 6, 6: 20 }],
  ])("%s", async (_what, moves) => {
    const espn = new StandInEspn();
    const order = espn.order(moves);
    const change = changeOf(espn, moves);
    expect(isMade(order, espn.league())).toBe(false);
    expect(await sendLineup(change, espn.write)).toBe("taken");
    expect(espn.requests).toHaveLength(1);
    expect(isMade(order, espn.league())).toBe(true);
    for (const [id, slot] of Object.entries(moves)) expect(espn.team[Number(id)]?.slot).toBe(slot);
  });

  it("fills an empty spot with nobody going out", () => {
    const espn = new StandInEspn();
    delete espn.team[7];
    expect(changeOf(espn, { 11: 23 }).items).toEqual([{ playerId: 11, from: 20, to: 23 }]);
  });

  it("are one request to one address, of one kind, with nothing but lineup moves", async () => {
    const espn = new StandInEspn();
    const send = vi.fn(espn.write);
    await sendLineup(changeOf(espn, { 10: 0, 1: 20 }), send);
    expect(send).toHaveBeenCalledTimes(1);
    const [url, init] = send.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe(
      `https://lm-api-writes.fantasy.espn.com/apis/v3/games/ffl/seasons/2026/segments/0/leagues/${LEAGUE_ID}/transactions/`,
    );
    expect(init).toMatchObject({ method: "POST", credentials: "include", redirect: "error" });
    const body = JSON.parse(init.body as string) as { items: { type: string }[] };
    expect(body).toMatchObject({
      isLeagueManager: false,
      teamId: 3,
      type: "ROSTER",
      memberId: OWNER,
      scoringPeriodId: 14,
      executionType: "EXECUTE",
    });
    expect(body.items.every((item) => item.type === "LINEUP")).toBe(true);
  });

  it("don't guess which of two managers it is", async () => {
    const espn = new StandInEspn();
    espn.owners = [OWNER, "{11111111-0000-4000-8000-ABCDEFABCDEF}"];
    await sendLineup(changeOf(espn, { 10: 0, 1: 20 }), espn.write);
    expect(espn.requests[0]?.body).not.toHaveProperty("memberId");
  });
});

describe("nothing is planned", () => {
  const SWAP = { 11: 2, 2: 20 };
  const after = (
    then: (espn: StandInEspn) => void,
    moves: Record<number, number> = SWAP,
  ): unknown => {
    const espn = new StandInEspn();
    const order = espn.order(moves);
    then(espn);
    return planChange(order, espn.league());
  };

  it.each<[string, string, (espn: StandInEspn) => void]>([
    ["the week moved on", "changed", (e) => (e.week = 15)],
    ["a named player moved", "changed", (e) => ((e.team[11] as { slot: number }).slot = 23)],
    ["someone else moved", "changed", (e) => ((e.team[8] as { slot: number }).slot = 20)],
    ["a named player is gone", "changed", (e) => delete e.team[11]],
    ["someone else is gone", "changed", (e) => delete e.team[14]],
    ["someone new is there", "changed", (e) => (e.team[99] = { slot: 20, eligible: [20] })],
    ["his game has started", "started", (e) => ((e.team[2] as { locked: boolean }).locked = true)],
    ["it is another team", "not_yours", (e) => (e.teamId = 4)],
    ["the spot is no longer in the league", "refused", (e) => delete e.counts[2]],
    ["the spots have become fewer", "refused", (e) => (e.counts[2] = 1)],
  ])("when %s", (_what, reason, then) => {
    expect(after(then)).toEqual({ refused: reason });
  });

  it.each<[string, Record<number, number>]>([
    ["injured reserve to a spot", { 15: 2, 2: 20 }],
    ["a player to injured reserve", { 11: 21 }],
    ["a spot he may not fill", { 12: 2, 2: 20 }],
    ["one more than the spot holds", { 11: 2 }],
    ["nothing", {}],
  ])("for %s", (_what, moves) => {
    expect(plan(new StandInEspn(), moves)).toEqual({ refused: "refused" });
  });

  it.each([
    ["not an object", null],
    ["no teams", { scoringPeriodId: 14 }],
    ["a player with no number", { broken: true }],
  ])("from an answer with %s", (_what, answer) => {
    const espn = new StandInEspn();
    const league = espn.league() as {
      teams: { roster: { entries: { playerPoolEntry: unknown }[] } }[];
    };
    if (answer !== null && "broken" in answer)
      (league.teams[0] as (typeof league.teams)[0]).roster.entries[3] = { playerPoolEntry: {} };
    const read = answer === null || !("broken" in answer) ? answer : league;
    expect(planChange(espn.order(SWAP), read)).toHaveProperty("refused");
  });

  it("from another league, or another season", () => {
    const espn = new StandInEspn();
    const order = espn.order(SWAP);
    expect(planChange({ ...order, leagueId: "77" }, espn.league())).toEqual({
      refused: "not_yours",
    });
    expect(planChange({ ...order, season: 2025 }, espn.league())).toEqual({ refused: "changed" });
  });
});

/** Repeatable numbers, so a failure can be run again. */
function random(seed: number): () => number {
  let a = seed;
  return () => {
    a = (a * 1664525 + 1013904223) >>> 0;
    return a / 2 ** 32;
  };
}

describe("any order at all", () => {
  it("is either refused, or one ESPN takes that leaves a legal lineup of the same players", async () => {
    let planned = 0;
    for (let seed = 0; seed < 8000; seed += 1) {
      const next = random(seed);
      const pick = <T>(from: readonly T[]): T => from[Math.floor(next() * from.length)] as T;
      const espn = new StandInEspn();
      const men = Object.keys(espn.team).map(Number);
      for (const id of men) (espn.team[id] as { locked: boolean }).locked = next() < 0.05;
      const moves: Record<number, number> = {};
      for (let n = 1 + Math.floor(next() * 4); n > 0; n -= 1) {
        // Two change places most of the time, as a swap does; else anywhere.
        const [a, b] = [pick(men), pick(men)];
        moves[a] =
          next() < 0.8 ? (espn.team[b]?.slot ?? 0) : pick([0, 2, 4, 6, 16, 17, 20, 21, 23]);
        if (next() < 0.8) moves[b] = espn.team[a]?.slot ?? 0;
      }
      const order = espn.order(moves);
      const reserve = espn.team[15]?.slot;
      const got = planChange(order, espn.league());
      if ("refused" in got) continue;
      planned += 1;
      expect(await sendLineup(got.change, espn.write), `seed ${seed}`).toBe("taken");
      expect(Object.keys(espn.team).map(Number)).toEqual(men);
      expect(espn.team[15]?.slot).toBe(reserve);
      expect(isMade(order, espn.league())).toBe(true);
    }
    expect(planned).toBeGreaterThan(200);
  });
});

describe("ESPN's answer", () => {
  const sent = (reply: () => Promise<{ status: number; json(): Promise<unknown> }>) =>
    sendLineup(changeOf(new StandInEspn(), { 10: 0, 1: 20 }), reply);
  const says = (status: number, body: unknown) => () =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });
  it.each([
    [200, {}, "taken"],
    [401, {}, "signed_out"],
    [403, {}, "signed_out"],
    [409, { details: [{ type: "TRAN_LINEUP_LOCKED" }] }, "started"],
    [409, { details: [{ type: "TRAN_INVALID_SCORINGPERIOD_NOT_CURRENT" }] }, "changed"],
    [409, { details: [{ type: "ANYTHING" }] }, "refused"],
    [400, "not what we expect", "refused"],
    [408, {}, "no_answer"],
    [500, {}, "no_answer"],
    [302, {}, "no_answer"],
  ])("%s %j is %s", async (status, body, expected) => {
    expect(await sent(says(status, body))).toBe(expected);
  });

  it("that isn't JSON is a no, and none at all is never taken for one", async () => {
    const broken = () => Promise.resolve({ status: 409, json: () => Promise.reject(new Error()) });
    expect(await sent(broken)).toBe("refused");
    expect(await sent(() => Promise.reject(new TypeError()))).toBe("no_answer");
  });
});
