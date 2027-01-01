/** The best lineup's rows (#1425): when he plays, then his real points. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut } from "../src/core/api.gen";
import { BestLineupTable } from "../src/league/BestLineup";

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
});

const BEFORE: LineupPlayerOut = {
  playerId: "p1",
  name: "Good One",
  position: "TE",
  team: "ARI",
  injury: null,
  projected: 13.1,
  low: 5,
  high: 23,
  counted: null,
  kickoff: "2026-12-27T21:05:00Z",
};
const { kickoff: _, ...STARTED } = { ...BEFORE, locked: true, injury: "Questionable" };
const PLAYING: LineupPlayerOut = { ...STARTED, scored: 15.2, projected: 20.3, low: 16, high: 27 };
const DONE: LineupPlayerOut = { ...STARTED, scored: 15.2, projected: 15.2, low: 15.2, high: 15.2 };

const LIVE = {
  points: 15.2,
  opponentPoints: 20,
  left: 1,
  opponentLeft: 2,
  rough: true,
  unscored: false,
  ended: false,
  known: true,
  asOf: null,
};

/** The first row's three cells as text. */
function row(player: LineupPlayerOut, over: object = {}, zone = "America/Chicago"): string[] {
  vi.stubEnv("TZ", zone);
  const lineup = {
    holes: [],
    changes: [],
    noOdds: null,
    opponent: "Rams",
    best: [
      { slot: "TE", player },
      { slot: "K", player: null },
    ],
    ...over,
  } as unknown as LineupOut;
  const { container } = render(<BestLineupTable lineup={lineup} />);
  return [...(container.querySelector("tbody tr")?.children ?? [])].map((cell) =>
    (cell.textContent ?? "").replace(/\s+/g, " ").trim(),
  );
}
const under = () => document.querySelector(".otl-seat-under")?.textContent?.trim();
const bar = () => document.querySelector(".otl-range-bar");
const sofar = () => document.querySelector<HTMLElement>(".otl-sofar");

describe("a row of the best lineup", () => {
  it("before kickoff: his opponent, his kickoff and his projection over the range", () => {
    expect(row(BEFORE)).toEqual(["TE Good One ARI Sun 3:05 PM", "5–23", "13.15–23"]);
    expect(under()).toBe("5–23");
    expect(bar()).not.toBeNull();
  });

  it("while he plays: his real points over the final score they point to", () => {
    const live = { live: LIVE };
    expect(row(PLAYING, live)).toEqual(["TE Good One ARI playing", "", "15.2 proj 20.3"]);
    // No range once his game is on (the ruling); the column draws his points so far, with a
    // tick at the score they point to.
    expect(sofar()?.getAttribute("data-tick")).toBe("true");
    expect(sofar()?.style.getPropertyValue("--b")).toBe("56.3%"); // 15.2 of the top, 27
    expect(sofar()?.style.getPropertyValue("--p")).toBe("75.2%"); // 20.3 of 27
  });

  it("after his game: only his points", () => {
    expect(row(DONE, { live: LIVE })).toEqual(["TE Good One ARI final", "", "15.2"]);
    // His points fill the scale (he is the only seat), and there is no tick: the projection
    // is his score by now.
    expect(sofar()?.getAttribute("data-tick")).toBe("false");
    expect(sofar()?.style.getPropertyValue("--b")).toBe("100.0%");
    expect(sofar()?.getAttribute("aria-hidden")).toBe("true");
    expect(under()).toBeUndefined();
  });

  it("started, with no points in: locked, and his projection", () => {
    const live = { live: { ...LIVE, unscored: true } };
    expect(row(STARTED, live)[0]).toBe("TE Good One ARI locked");
    expect(document.querySelector(".otl-seat-pts")?.textContent).toBe("13.1");
  });

  it("an older ESPN read can't say that he is playing", () => {
    const [who] = row(PLAYING, { live: { ...LIVE, ended: true } });
    expect(who).toBe("TE Good One ARI locked");
  });

  it("shows a real zero as his points", () => {
    expect(row({ ...PLAYING, scored: 0 }, { live: LIVE })[2]).toBe("0.0 proj 20.3");
    expect(sofar()?.style.getPropertyValue("--b")).toBe("0.0%");
  });

  it("tags an injury only while there is a choice to make", () => {
    expect(row({ ...BEFORE, injury: "Questionable", counted: 7.9 })[0]).toContain("Questionable");
    cleanup();
    expect(row(PLAYING, { live: LIVE })[0]).not.toContain("Questionable");
  });

  it("with no schedule, leaves out what isn't known", () => {
    const { kickoff: _k, ...bare } = BEFORE;
    expect(row(bare)[0]).toBe("TE Good One ARI");
  });

  it("names the day in the reader's own time zone", () => {
    const early = { ...BEFORE, kickoff: "2026-12-28T01:20:00Z" };
    expect(row(early)[0]).toContain("Sun 7:20 PM");
    cleanup();
    expect(row(early, {}, "Europe/London")[0]).toContain("Mon 1:20 AM");
  });

  it("says to start one who is on your bench now, in place of the range", () => {
    const changes = [{ start: BEFORE, sit: null, moves: [] }];
    expect(row(BEFORE, { changes })[2]).toBe("13.1 start");
  });

  it("puts his position under a slot that doesn't say it", () => {
    const best = [{ slot: "FLEX", player: BEFORE }];
    expect(row(BEFORE, { best })[0]).toMatch(/^FLEX TE Good One/);
  });

  it("keeps the chart column once every game has started: points so far, not ranges", () => {
    const best = [{ slot: "TE", player: DONE }];
    row(DONE, { best, live: { ...LIVE, left: 0, opponentLeft: 0 } });
    const heads = [...document.querySelectorAll("th")].map((th) => th.textContent);
    expect(heads).toEqual(["Slot and player", "Range", "Pts"]);
    expect(document.querySelectorAll("tbody .otl-sofar")).toHaveLength(1);
    cleanup();
    row(DONE, { best: [...best, { slot: "FLEX", player: BEFORE }], live: LIVE });
    // The column holds both: his likely range before a game, his points once it is over.
    // A phone has no column and no bar under a name.
    expect(document.querySelectorAll("tbody .otl-range-bar")).toHaveLength(2);
    expect(document.querySelectorAll("tbody .otl-seat-who .otl-range-bar")).toHaveLength(0);
    expect(document.querySelectorAll("tbody .otl-sofar")).toHaveLength(1);
  });

  it("draws no range for one who can't score: no 0–0 and no mark at zero", () => {
    const out = { ...BEFORE, injury: "Out", projected: 0, counted: 0, low: 0, high: 0 };
    row(out);
    expect(document.querySelector(".otl-seat-pts")?.textContent).toBe("0.0");
    expect(bar()).toBeNull();
  });

  it("scales to a score above every likely range, so a big game stays on the chart", () => {
    const big = { ...DONE, scored: 41, projected: 41 };
    row(big, { best: [{ slot: "TE", player: big }], live: LIVE });
    expect(sofar()?.style.getPropertyValue("--b")).toBe("100.0%");
  });

  it("draws nothing for one who sat his game out", () => {
    const out = { ...DONE, scored: 0, injury: "Out" };
    row(out, { best: [{ slot: "TE", player: out }], live: LIVE });
    expect(sofar()).toBeNull();
  });

  it("an empty defender seat doesn't keep the range column", () => {
    const best = [
      { slot: "TE", player: DONE },
      { slot: "LB", player: null },
    ];
    row(DONE, { best, live: { ...LIVE, left: 0, opponentLeft: 0 } });
    expect(document.querySelectorAll("tbody tr")).toHaveLength(1);
    cleanup();
    // With nobody rated left to chart, there is no column.
    const unrated = { ...DONE, unrated: true };
    row(unrated, { best: [{ slot: "LB", player: unrated }, best[1]], live: LIVE });
    const heads = [...document.querySelectorAll("th")].map((th) => th.textContent);
    expect(heads).toEqual(["Slot and player", "Pts"]);
  });

  it("a defender we don't rate has no row, so his number is never shown as a name", () => {
    const unrated = { ...DONE, playerId: "11687", name: "11687", position: null, team: null };
    row(DONE, {
      best: [
        { slot: "TE", player: DONE },
        { slot: "LB", player: unrated },
      ],
    });
    expect(document.querySelectorAll("tbody tr")).toHaveLength(1);
    expect(document.body.textContent).not.toContain("11687");
  });
});
