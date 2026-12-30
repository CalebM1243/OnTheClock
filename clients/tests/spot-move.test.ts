import { describe, expect, it } from "vitest";

import type {
  FreePlayerOut,
  FreePlayersAnswer,
  LineupHoleOut,
  WaiverAdvice,
} from "../src/core/api.gen";
import { seatName } from "../src/league/cover";
import { DROP_UNPLAYED, spotMove } from "../src/league/spot-move";

const player = (name: string, position = "K") => ({
  playerId: name,
  name,
  position,
  team: "MIA",
  injury: null,
  perGame: 7,
  projected: 7,
  counted: null,
  averaged: false,
  statusChanged: false,
  updatedAt: null,
  high: 12,
  low: 3,
});

const free = (over: Partial<FreePlayerOut> = {}, position = "K"): FreePlayerOut => ({
  player: player("Hollis Birch", position),
  thisWeek: 5.1,
  ahead: 20,
  addable: "now",
  gain: null,
  drop: null,
  toIr: null,
  clearsFloor: null,
  kickoff: "2027-11-15T19:15:00-05:00",
  state: "ahead",
  ...over,
});

const answer = (players: FreePlayerOut[], inPlay = true): FreePlayersAnswer => ({
  week: 10,
  weeks: 4,
  position: "K",
  players,
  positions: ["K"],
  projectionsAt: null,
  inPlay,
});

const hole = (over: Partial<LineupHoleOut> = {}, position = "K"): LineupHoleOut => ({
  slot: position,
  player: player("Teo Norwood", position),
  reason: "no game or no points projected",
  onBye: true,
  fix: null,
  ...over,
});

const advice = (drop: string) =>
  ({ moves: [{ drop: player(drop) }], streams: [] }) as unknown as WaiverAdvice;

const BYE = "Drop Teo Norwood: he is on a bye.";

describe("a spot's name", () => {
  it("says who may stand in a narrow flex spot, in words", () => {
    expect(["REC_FLEX", "WRRB_FLEX", "SUPER_FLEX", "K"].map(seatName)).toEqual([
      "WR/TE FLEX",
      "RB/WR FLEX",
      "SUPER FLEX",
      "K",
    ]);
  });
});

describe("a spot's whole move (#3074)", () => {
  it("is nothing outside the week's games", () => {
    expect(spotMove(hole(), answer([free()], false), null)).toBeNull();
  });

  it("names the player on a bye, for a kicker", () => {
    const move = spotMove(hole(), answer([free()]), null);
    expect(move?.line.best?.player.name).toBe("Hollis Birch");
    expect(move?.drop).toBe(BYE);
  });

  it("drops nobody where the roster has an open place", () => {
    expect(spotMove(hole(), answer([free({ gain: 3 })]), null)?.drop).toBeNull();
  });

  it("sends a player to injured reserve where that makes the room", () => {
    const found = spotMove(hole(), answer([free({ gain: 3, toIr: player("Sam Roe") })]), null);
    expect(found?.drop).toBe("First move Sam Roe to injured reserve.");
  });

  it("names no one for an empty spot, two at once, or a locked player", () => {
    const empty = hole({ player: null, reason: "empty", onBye: false });
    const locked = hole({ player: { ...player("Teo Norwood"), locked: true } });
    for (const spot of [empty, empty, locked])
      expect(spotMove(spot, answer([free()]), null)?.drop).toBe(DROP_UNPLAYED);
  });

  it("names no drop when nobody is free there", () => {
    expect(spotMove(hole(), answer([]), null)?.drop).toBeNull();
  });

  it("never tells a star on a bye to go, unless the list would drop him anyway", () => {
    const spot = hole({}, "QB");
    const list = (drop: string | null) =>
      answer([free(drop === null ? {} : { gain: 2, drop: player(drop, "QB") }, "QB")]);
    expect(spotMove(spot, list(null), null)?.drop).toBe(DROP_UNPLAYED);
    expect(spotMove(spot, list("Teo Norwood"), null)?.drop).toBe(BYE);
  });

  it("leaves a player a listed pickup already drops to that pickup", () => {
    expect(spotMove(hole(), answer([free()]), advice("Teo Norwood"))?.drop).toBe(DROP_UNPLAYED);
    expect(spotMove(hole(), answer([free()]), advice("Someone Else"))?.drop).toBe(BYE);
  });
});
