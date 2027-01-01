/** The lineup picture (issue #2009): what stands on it before, during and after games, and
 * what must never stand on it. The league here is made up, with names that would show. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, LineupPlayerOut, LineupSeatOut } from "../src/core/api.gen";
import { HEIGHT, MARGIN, WIDTH } from "../src/share/canvas";
import { drawLineup, lineupCard, lineupData } from "../src/share/lineup-card";
import { ShareLineup } from "../src/share/ShareLineup";
import { fakeContext, type Drawn } from "./share-canvas";

function player(id: string, more: Partial<LineupPlayerOut> = {}): LineupPlayerOut {
  return {
    playerId: id,
    name: `Player ${id}`,
    position: "WR",
    team: "CIN",
    projected: 10,
    counted: null,
    low: 5,
    high: 15,
    injury: null,
    kickoff: "2026-12-27T18:00:00Z",
    ...more,
  };
}

const seat = (slot: string, p: LineupPlayerOut | null): LineupSeatOut => ({ slot, player: p });

const seats = (n: number): LineupSeatOut[] =>
  Array.from({ length: n }, (_, i) => seat("FLEX", player(String(i + 1))));

function lineup(best: LineupSeatOut[], more: Partial<LineupOut> = {}): LineupOut {
  return {
    week: 9,
    team: "Gridiron Ghosts",
    opponent: "ZZ RIVAL SQUAD",
    best,
    startersKnown: true,
    holes: [],
    changes: [],
    closeCalls: [],
    notes: ["ZZ SECRET LEAGUE rules"],
    opponentPoints: 111.1,
    oddsBest: 0.6,
    oddsSet: 0.5,
    ...more,
  } as unknown as LineupOut;
}

const before = player("1", { projected: 12.34 });
const playing = player("2", { scored: 7.5, low: 8, high: 20 });
const done = player("3", { scored: 20, low: 20, high: 20, finished: true });

/** No two texts on one line of the picture run into each other, and none leaves it. */
function expectClear(drawn: readonly Drawn[]): void {
  for (const a of drawn) {
    expect(a.left, a.text).toBeGreaterThanOrEqual(MARGIN - 1);
    expect(a.right, a.text).toBeLessThanOrEqual(WIDTH - MARGIN + 1);
    expect(a.base, a.text).toBeLessThan(HEIGHT);
    for (const b of drawn) {
      if (a === b || a.base !== b.base) continue;
      expect(a.right <= b.left || b.right <= a.left, `${a.text} | ${b.text}`).toBe(true);
    }
  }
}

function drawn(of: LineupOut): readonly Drawn[] {
  const fake = fakeContext();
  drawLineup(fake.context, lineupData(of));
  return fake.drawn;
}

describe("the lineup card", () => {
  it("says expected before games and adds up what is expected", () => {
    const data = lineupData(lineup([seat("QB", before), seat("WR", player("4"))]));
    expect(data.rows.map((r) => [r.points, r.word])).toEqual([
      ["12.3", "expected"],
      ["10.0", "expected"],
    ]);
    expect(data.total).toEqual({ label: "Expected total", points: "22.3" });
  });

  it("tells scored from expected during games, and adds up only real points", () => {
    const data = lineupData(lineup([seat("QB", before), seat("RB", playing), seat("WR", done)]));
    expect(data.rows.map((r) => r.word)).toEqual(["expected", "so far", "scored"]);
    expect(data.total).toEqual({ label: "Scored so far", points: "27.5" });
  });

  it("says what was scored once games are over, with a bye said as one", () => {
    const bye = player("5", { projected: 0, kickoff: undefined as unknown as string });
    const data = lineupData(lineup([seat("WR", done), seat("RB", bye)]));
    expect(data.rows.map((r) => r.word)).toEqual(["scored", "bye"]);
    expect(data.total).toEqual({ label: "Total scored", points: "20.0" });
  });

  it("shows an empty spot as Empty", () => {
    const of = lineup([seat("QB", before), seat("RB", null)]);
    expect(drawn(of).map((d) => d.text)).toContain("Empty");
    expect(lineupCard(lineupData(of)).alt).toContain("RB Empty.");
  });

  it("shows the lineup as set, not the best one", () => {
    const of = lineup([seat("QB", before)], { setSeats: [seat("QB", playing)] });
    expect(lineupData(of).rows.map((r) => r.name)).toEqual(["Player 2"]);
    expect(lineupData(of).heading).toBe("Starting lineup");
    expect(lineupData(lineup([], { startersKnown: false })).heading).toBe("Best lineup");
    expect(lineupData(lineup([], { bestBall: true })).heading).toBe("Best lineup");
  });

  it("holds no other team, league, advice or chance", () => {
    const of = lineup(seats(9));
    const words = [lineupCard(lineupData(of)).alt, ...drawn(of).map((d) => d.text)].join(" ");
    expect(words).toContain("Gridiron Ghosts");
    for (const secret of ["ZZ RIVAL", "ZZ SECRET", "111.1", "%", "chance"]) {
      expect(words).not.toContain(secret);
    }
  });

  it("is the same in a guillotine league", () => {
    const of = lineup(seats(9), {
      opponent: null,
      survive: { teamsLeft: 8, teams: [{ name: "ZZ RIVAL SQUAD" }] },
    } as unknown as Partial<LineupOut>);
    expect(lineupCard(lineupData(of)).alt).not.toContain("ZZ");
  });

  it.each([9, 12, 16, 24])("fits %i starters, all of them, without overlap", (n) => {
    const long = seats(n).map((_, i) =>
      seat(
        "SUPER_FLEX",
        player(String(i), {
          name: "Maximiliano Featherstonehaugh-Worthington",
          scored: 188.88,
        }),
      ),
    );
    const texts = drawn(lineup(long));
    expect(texts.filter((d) => d.text.startsWith("M. F"))).toHaveLength(n);
    expectClear(texts);
    expectClear(drawn(lineup(seats(n))));
  });

  it("shrinks a long name before it shortens it", () => {
    const names = drawn(lineup([seat("QB", player("1", { name: "Amon-Ra St. Brown Jr." }))]));
    expect(names.map((d) => d.text)).toContain("Amon-Ra St. Brown Jr.");
  });
});

describe("Share my lineup", () => {
  beforeEach(() => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      () => fakeContext().context,
    );
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) =>
      done(new Blob(["png"])),
    );
    vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue("data:image/png;base64,AA");
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("draws the card when tapped", async () => {
    render(<ShareLineup lineup={lineup(seats(9))} />);
    expect(screen.queryByRole("img")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Share my lineup" }));
    const picture = await screen.findByRole("img");
    expect(picture.getAttribute("alt")).toContain("Week 9. Gridiron Ghosts. Starting lineup.");
  });
});
