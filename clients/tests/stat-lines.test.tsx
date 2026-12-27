/** What a player has done in his game, on his row of Lineup and of Both lineups. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut, LineupPlayerOut } from "../src/core/api.gen";
import { BestLineupTable, Did } from "../src/league/BestLineup";
import { ManDid } from "../src/league/Versus";

afterEach(cleanup);

const LINE = "19 car, 104 yds, 1 TD \u00b7 3 rec, 23 yds";
const BEFORE: LineupPlayerOut = {
  playerId: "p1",
  name: "Good One",
  position: "RB",
  team: "LAR",
  injury: null,
  projected: 13.1,
  low: 5,
  high: 23,
  counted: null,
  kickoff: "2026-12-27T21:05:00Z",
};
const { kickoff: _, ...STARTED } = { ...BEFORE, locked: true };
const PLAYING: LineupPlayerOut = { ...STARTED, scored: 15.2, projected: 20.3, low: 16, high: 27 };
const DONE: LineupPlayerOut = { ...STARTED, scored: 21.7, projected: 21.7, low: 21.7, high: 21.7 };

const lineup = (player: LineupPlayerOut): LineupOut =>
  ({
    week: 16,
    team: "Lambs",
    holes: [],
    changes: [],
    closeCalls: [],
    notes: [],
    noOdds: null,
    opponent: "Rams",
    startersKnown: true,
    best: [{ slot: "RB", player }],
    live: {
      points: 15.2,
      opponentPoints: 20,
      left: 1,
      opponentLeft: 2,
      rough: true,
      unscored: false,
      ended: false,
      known: true,
      asOf: null,
    },
  }) as unknown as LineupOut;

describe("the line under his name", () => {
  it("says what he has done while he plays, between his name and his game", () => {
    const view = render(<BestLineupTable lineup={lineup({ ...PLAYING, line: LINE })} />);
    const did = view.container.querySelector(".otl-seat-did");
    expect(did?.textContent).toBe(LINE);
    const who = view.container.querySelector(".otl-seat-who");
    expect(who?.textContent?.indexOf("Good One")).toBeLessThan(
      who?.textContent?.indexOf(LINE) ?? -1,
    );
    expect(who?.textContent?.indexOf(LINE)).toBeLessThan(
      who?.textContent?.indexOf("playing") ?? -1,
    );
  });

  it("stays once his game is over", () => {
    const view = render(<BestLineupTable lineup={lineup({ ...DONE, line: LINE })} />);
    expect(view.container.querySelector(".otl-seat-did")?.textContent).toBe(LINE);
  });

  it("keeps each part whole: one span a part, the dot with the part before it", () => {
    const view = render(<Did player={{ ...PLAYING, line: LINE }} />);
    const parts = [...view.container.querySelectorAll(".otl-seat-did > span")];
    expect(parts.map((part) => part.textContent)).toEqual([
      "19 car, 104 yds, 1 TD \u00b7 ",
      "3 rec, 23 yds",
    ]);
  });

  it("is not there without a line, or before his game", () => {
    expect(render(<Did player={PLAYING} />).container.textContent).toBe("");
    expect(render(<Did player={{ ...BEFORE, line: LINE }} />).container.textContent).toBe("");
    const view = render(<BestLineupTable lineup={lineup(PLAYING)} />);
    expect(view.container.querySelector(".otl-seat-did")).toBeNull();
  });
});

describe("on both lineups", () => {
  it("leads with what he did most of; the rest shows only where there is room", () => {
    const view = render(<ManDid player={{ ...PLAYING, line: LINE }} />);
    const did = view.container.querySelector(".otvs-did");
    expect(did?.textContent).toBe(LINE);
    expect(did?.firstChild?.textContent).toBe("19 car, 104 yds, 1 TD");
    // `otvs-more` is hidden in a narrow column (both.styles.ts).
    expect(did?.querySelector(".otvs-more")?.textContent).toBe(" \u00b7 3 rec, 23 yds");
  });

  it("a line of one part has nothing to hide, and no line is nothing", () => {
    const view = render(<ManDid player={{ ...DONE, line: "4 rec, 39 yds" }} />);
    expect(view.container.querySelector(".otvs-more")).toBeNull();
    expect(view.container.textContent).toBe("4 rec, 39 yds");
    expect(render(<ManDid player={PLAYING} />).container.textContent).toBe("");
    // Before his game there is nothing he has done, whatever the answer carries.
    expect(render(<ManDid player={{ ...BEFORE, line: LINE }} />).container.textContent).toBe("");
  });
});
