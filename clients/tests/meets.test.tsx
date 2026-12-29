/** Whom a player plays, and the mark after it for that defense (#2947). */
import { cleanup, fireEvent, render, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AllowedOut, LineupOut, LineupPlayerOut } from "../src/core/api.gen";
import { takePosition } from "../src/league/allowed-ask";
import { BestLineupTable } from "../src/league/BestLineup";
import type { LeagueFetch } from "../src/league/load";
import { DefensesFor, meetsOf } from "../src/league/Meets";
import { forgetDefenses, markOf } from "../src/league/MeetsMark";

afterEach(() => {
  cleanup();
  forgetDefenses();
  takePosition();
});

/** 32 defenses, `T1` giving up the most. */
const found: AllowedOut = {
  unread: false,
  early: false,
  weeks: 4,
  missing: [],
  week: 5,
  opponents: {},
  positions: [
    {
      position: "RB",
      defenses: Array.from({ length: 32 }, (_, i) => ({
        team: `T${i + 1}`,
        games: 4,
        perGame: 30 - i / 2,
        place: i + 1,
        recent: 10,
      })),
    },
  ],
};

const league = (fetch: LeagueFetch) => ({
  serverUrl: "https://s",
  fetch,
  token: "t",
  platform: "sleeper" as const,
  leagueId: "1",
});

const answering = (body: unknown, status = 200) =>
  vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status }))) as LeagueFetch &
    ReturnType<typeof vi.fn>;

describe("markOf", () => {
  it("shades the ten at each end and counts the low end from the fewest", () => {
    expect(markOf(found, 5, "RB", "T3")).toEqual({
      shade: "most",
      short: "3rd",
      said: "gives up the 3rd most points to running backs",
    });
    expect(markOf(found, 5, "RB", "T32")?.said).toBe("gives up the fewest points to running backs");
    expect(markOf(found, 5, "RB", "T30")).toMatchObject({ shade: "fewest", short: "3rd" });
    expect(markOf(found, 5, "RB", "T11")).toMatchObject({ shade: "plain", short: "11th" });
  });

  it("says nothing where it can't", () => {
    expect(markOf(null, 5, "RB", "T1")).toBeNull();
    expect(markOf({ ...found, early: true }, 5, "RB", "T1")).toBeNull();
    expect(markOf({ ...found, unread: true }, 5, "RB", "T1")).toBeNull();
    expect(markOf(found, 6, "RB", "T1")).toBeNull();
    expect(markOf({ ...found, week: 3 }, 3, "RB", "T1")).toBeNull();
    expect(markOf(found, 5, "K", "T1")).toBeNull();
    expect(markOf(found, 5, "RB", "ZZZ")).toBeNull();
  });
});

const PLAYER: LineupPlayerOut = {
  playerId: "p1",
  name: "Good One",
  position: "RB",
  team: "ARI",
  injury: null,
  projected: 13,
  low: 5,
  high: 23,
  counted: null,
  kickoff: "2026-12-27T21:05:00Z",
  meets: { opponent: "T3", home: false },
};

const lineup = (player: LineupPlayerOut) =>
  ({
    holes: [],
    changes: [],
    noOdds: null,
    opponent: "Rams",
    week: 5,
    best: [{ slot: "RB", player }],
  }) as unknown as LineupOut;

function draw(player: LineupPlayerOut, fetch: LeagueFetch, onOpenTab?: (id: string) => void) {
  return render(
    <DefensesFor league={league(fetch)} week={5} onOpenTab={onOpenTab}>
      <BestLineupTable lineup={lineup(player)} />
    </DefensesFor>,
  );
}

const meta = (container: Element) =>
  (container.querySelector(".op-meta")?.textContent ?? "").replace(/\s+/g, " ");

describe("a lineup row", () => {
  it("names the opponent where his club stood, then the mark, which opens the page", async () => {
    const opened = vi.fn();
    const fetch = answering(found);
    const { container } = draw(PLAYER, fetch, opened);
    expect(meta(container)).toContain("ARI, at T3");
    await waitFor(() => expect(container.querySelector(".otm-mark")).not.toBeNull());
    const mark = container.querySelector(".otm-mark") as HTMLButtonElement;
    expect(mark.textContent).toContain("T3 gives up the 3rd most points to running backs");
    fireEvent.click(mark);
    expect(opened).toHaveBeenCalledWith("allowed");
    expect(takePosition()).toBe("RB");
  });

  it("says vs at home and has no button where the page can't open another", async () => {
    const { container } = draw(
      { ...PLAYER, meets: { opponent: "T3", home: true } },
      answering(found),
    );
    expect(meta(container)).toContain("vs T3");
    await waitFor(() => expect(container.querySelector("span.otm-mark")).not.toBeNull());
  });

  it("stands without the mark when the read fails, and on a bye keeps his club", async () => {
    const fetch = answering({ detail: "no" }, 503);
    const { container } = draw(PLAYER, fetch);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(meta(container)).toContain("at T3");
    expect(container.querySelector(".otm-mark")).toBeNull();
    cleanup();
    const { meets: _, ...bye } = PLAYER;
    expect(meta(draw(bye, answering(found)).container)).toContain("ARI");
    expect(document.querySelector(".otm")).toBeNull();
  });

  it("names no opponent a second time once his game has begun", () => {
    const fetch = answering(found);
    const begun = { ...PLAYER, scored: 4, locked: true };
    expect(draw(begun, fetch).container.querySelector(".otm")).toBeNull();
  });

  it("names nothing without a game", () => {
    expect(meetsOf({ team: "ARI", position: "RB" })).toBeUndefined();
  });
});
