import { cleanup, fireEvent, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PlayoffOdds as Odds } from "../src/core/api.gen";
import { keyWeek, scrubSpoken, weekAt as weekIn } from "../src/league/chart-scrub";
import { ScrubBox, ScrubMarks, scrubRows } from "../src/league/odds-scrub";
import { CHART, xAt, yAt } from "../src/league/oddsChart";

afterEach(cleanup);

const ODDS: Odds = {
  weeks: [1, 2, 3],
  playoffTeams: 2,
  regularWeeks: 14,
  inSeason: true,
  mine: 2,
  teamNames: {},
  readAt: "2026-12-16T03:00:00Z",
  teams: [
    { team: 1, playoffs: [0.5, 0.7, 0.9], title: [0.25, 0.3, 0.45], places: [] },
    { team: 2, playoffs: [0.5, 0.2, 0.15], title: [0.25, 0.1, 0.05], places: [] },
    { team: 3, playoffs: [0.5, 0.6, 0.55], title: [0.25, 0.3, 0.3], places: [] },
    { team: 4, playoffs: [0.5, 0.5, 0.4], title: [0.25, 0.3, 0.2], places: [] },
  ],
  swings: [],
  bracket: null,
  ahead: [],
  medianGame: false,
};
const WIDTH = 400;
const weekAt = (x: number, count: number, width: number): number => weekIn(x, count, width, CHART);

describe("the week under a finger", () => {
  it("is the nearest week, never outside the chart", () => {
    expect(weekAt(xAt(0, 3, WIDTH), 3, WIDTH)).toBe(0);
    expect(weekAt(xAt(1, 3, WIDTH) + 20, 3, WIDTH)).toBe(1);
    expect(weekAt(xAt(2, 3, WIDTH) - 20, 3, WIDTH)).toBe(2);
    expect(weekAt(-50, 3, WIDTH)).toBe(0);
    expect(weekAt(WIDTH + 50, 3, WIDTH)).toBe(2);
    expect(weekAt(123, 1, WIDTH)).toBe(0);
    expect(weekAt(123, 0, WIDTH)).toBe(0);
  });

  it("moves with the arrow keys from the newest week and stops at the ends", () => {
    expect(keyWeek("ArrowLeft", null, 3)).toBe(2);
    expect(keyWeek("ArrowRight", null, 3)).toBe(2);
    expect(keyWeek("ArrowLeft", 2, 3)).toBe(1);
    expect(keyWeek("ArrowLeft", 0, 3)).toBe(0);
    expect(keyWeek("ArrowRight", 2, 3)).toBe(2);
    expect(keyWeek("Home", 2, 3)).toBe(0);
    expect(keyWeek("End", 0, 3)).toBe(2);
    expect(keyWeek("a", 1, 3)).toBeNull();
    expect(keyWeek("ArrowLeft", null, 0)).toBeNull();
  });
});

describe("what the card says", () => {
  it("names you, the picked team and the best of the rest, each once", () => {
    expect(scrubRows(ODDS, "playoffs", 4, 1)).toEqual([
      { team: 2, name: "You", value: "20%", kind: "mine" },
      { team: 4, name: "Team 4", value: "50%", kind: "picked" },
      { team: 1, name: "Team 1", value: "70%", kind: "best" },
    ]);
    expect(scrubRows(ODDS, "playoffs", 2, 2).map((row) => row.kind)).toEqual(["mine", "best"]);
    expect(scrubRows(ODDS, "title", null, 2).map((row) => row.value)).toEqual(["5%", "45%"]);
  });

  it("works when your team is not known, and for a week with no numbers", () => {
    const rows = scrubRows({ ...ODDS, mine: null }, "playoffs", null, 2);
    expect(rows).toEqual([{ team: 1, name: "Team 1", value: "90%", kind: "best" }]);
    expect(scrubRows(ODDS, "playoffs", null, 9)).toEqual([]);
  });

  it("only calls a chance settled at the last week of a finished season", () => {
    const over: Odds = {
      ...ODDS,
      inSeason: false,
      teams: ODDS.teams.map((t) => ({ ...t, playoffs: [0.004, 0.5, t.team === 2 ? 0 : 1] })),
    };
    expect(scrubRows(over, "playoffs", null, 0)[0]?.value).toBe("<1%");
    expect(scrubRows(over, "playoffs", null, 2)[0]?.value).toBe("0%");
  });

  it("is one sentence for a screen reader", () => {
    expect(scrubSpoken("After week 2", scrubRows(ODDS, "playoffs", null, 1))).toBe(
      "After week 2: You 20%, Team 1 70%.",
    );
  });
});

describe("the marks in the picture", () => {
  it("draws nothing until a week is marked", () => {
    const view = render(
      <svg>
        <ScrubMarks odds={ODDS} metric="playoffs" picked={null} at={null} width={WIDTH} />
      </svg>,
    );
    expect(view.container.querySelector(".otl-scrub-marks")).toBeNull();
  });

  it("stands a line at the week with a dot on every team's line", () => {
    const view = render(
      <svg>
        <ScrubMarks odds={ODDS} metric="playoffs" picked={4} at={1} width={WIDTH} />
      </svg>,
    );
    const line = view.container.querySelector("line");
    expect(Number(line?.getAttribute("x1"))).toBeCloseTo(xAt(1, 3, WIDTH));
    expect(Number(line?.getAttribute("y1"))).toBe(CHART.top);
    const dots = [...view.container.querySelectorAll("circle")];
    expect(dots.map((dot) => dot.getAttribute("data-kind"))).toEqual([
      "other",
      "mine",
      "other",
      "picked",
    ]);
    expect(Number(dots[1]?.getAttribute("cy"))).toBeCloseTo(yAt(0.2));
    expect(Number(dots[1]?.getAttribute("r"))).toBeGreaterThan(Number(dots[0]?.getAttribute("r")));
  });
});

describe("the listening box", () => {
  const open = () => {
    const seen: (number | null)[] = [];
    const view = render(
      <ScrubBox odds={ODDS} metric="playoffs" picked={null}>
        {(at) => {
          seen.push(at);
          return <svg width={WIDTH} height={CHART.height} />;
        }}
      </ScrubBox>,
    );
    const box = view.container.querySelector(".otl-scrub") as HTMLElement;
    const svg = box.querySelector("svg") as SVGSVGElement;
    svg.getBoundingClientRect = () =>
      ({ left: 10, top: 0, width: WIDTH, height: CHART.height }) as DOMRect;
    const said = (): string => box.querySelector('[role="status"]')?.textContent ?? "";
    const card = (): string | null => box.querySelector(".otl-scrub-card")?.textContent ?? null;
    return { box, seen, said, card };
  };
  const point = (type: string, x: number, pointerType = "touch"): Event => {
    const event = new Event(type, { bubbles: true });
    Object.assign(event, { clientX: x, pointerType });
    return event;
  };

  it("is left alone by the tab drag, can take the focus and scrolls up and down", () => {
    const { box } = open();
    expect(box.hasAttribute("data-noswipe")).toBe(true);
    expect(box.tabIndex).toBe(0);
    expect(box.getAttribute("aria-label")).toContain("arrow keys");
  });

  it("marks the week under a finger, says it, and lets go when the finger lifts", () => {
    const { box, seen, said, card } = open();
    expect(card()).toBeNull();
    expect(said()).toBe("");
    fireEvent(box, point("pointerdown", 10 + xAt(1, 3, WIDTH)));
    expect(seen.at(-1)).toBe(1);
    expect(card()).toBe("After week 2You20%Team 170%");
    expect(said()).toBe("After week 2: You 20%, Team 1 70%.");
    fireEvent(box, point("pointermove", 10 + xAt(2, 3, WIDTH)));
    expect(seen.at(-1)).toBe(2);
    fireEvent(box, point("pointerup", 10 + xAt(2, 3, WIDTH)));
    expect(seen.at(-1)).toBeNull();
    expect(card()).toBeNull();
  });

  it("keeps the mark under a mouse until it leaves", () => {
    const { box, seen } = open();
    fireEvent(box, point("pointermove", 10 + xAt(0, 3, WIDTH), "mouse"));
    fireEvent(box, point("pointerup", 10 + xAt(0, 3, WIDTH), "mouse"));
    expect(seen.at(-1)).toBe(0);
    fireEvent(box, point("pointerleave", 0, "mouse"));
    expect(seen.at(-1)).toBeNull();
  });

  it("lets go when the page takes the finger for scrolling", () => {
    const { box, seen } = open();
    fireEvent(box, point("pointerdown", 10 + xAt(1, 3, WIDTH)));
    fireEvent(box, point("pointercancel", 0));
    expect(seen.at(-1)).toBeNull();
  });

  it("follows the arrow keys, and Escape or leaving puts the chart back", () => {
    const { box, seen } = open();
    fireEvent.keyDown(box, { key: "ArrowLeft" });
    expect(seen.at(-1)).toBe(2);
    fireEvent.keyDown(box, { key: "ArrowLeft" });
    expect(seen.at(-1)).toBe(1);
    fireEvent.keyDown(box, { key: "Home" });
    expect(seen.at(-1)).toBe(0);
    fireEvent.keyDown(box, { key: "Escape" });
    expect(seen.at(-1)).toBeNull();
    fireEvent.keyDown(box, { key: "End" });
    fireEvent.blur(box);
    expect(seen.at(-1)).toBeNull();
  });

  it("puts the card on the side with more room", () => {
    const { box } = open();
    fireEvent(box, point("pointerdown", 10 + xAt(0, 3, WIDTH)));
    const left = box.querySelector<HTMLElement>(".otl-scrub-card")?.style;
    expect(left?.left).not.toBe("");
    expect(left?.right).toBe("");
    fireEvent(box, point("pointermove", 10 + xAt(2, 3, WIDTH)));
    const right = box.querySelector<HTMLElement>(".otl-scrub-card")?.style;
    expect(right?.right).not.toBe("");
    expect(right?.left).toBe("");
  });
});

describe("the other League charts", () => {
  it("says each strong luck line's wins at the marked week", async () => {
    const { strongLines, weekRows } = await import("../src/league/LuckLines");
    const teams = [
      { team: 1, luck: 1.5, byWeek: [0.5, 1.5] },
      { team: 2, luck: 0.2, byWeek: [0.1, 0.2] },
      { team: 3, luck: -1, byWeek: [-0.4, -1] },
    ] as never[];
    const strong = strongLines(teams, 2, null);
    expect(weekRows(strong, (team) => `Team ${team}`, 0)).toEqual([
      { team: 1, name: "Team 1", value: "+0.5", kind: "other" },
      { team: 2, name: "You", value: "+0.1", kind: "mine" },
      { team: 3, name: "Team 3", value: "-0.4", kind: "other" },
    ]);
    expect(weekRows(strong, (team) => `Team ${team}`, 7)).toEqual([]);
  });

  it("says each colored line's running total of points from moves", async () => {
    const { raceRows } = await import("../src/league/Charts");
    const shown = [
      { team: 4, values: [1, 12.34] },
      { team: 9, values: [-2] },
    ];
    expect(raceRows(shown, (team) => `Team ${team}`, 1)).toEqual([
      { team: 4, name: "Team 4", value: "+12.3", kind: "other" },
    ]);
    expect(raceRows(shown, (team) => `Team ${team}`, 0).map((row) => row.value)).toEqual([
      "+1.0",
      "\u22122.0",
    ]);
  });
});
