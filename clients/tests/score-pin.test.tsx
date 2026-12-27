/** The score under the League tabs once the matchup card has scrolled away (issue #1965). */
import { act, cleanup, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LineupOut } from "../src/core/api.gen";
import { ScorePin } from "../src/league/ScorePin";

type Seen = { isIntersecting: boolean; boundingClientRect: { top: number; height: number } };
let tell: (entry: Seen) => void = () => undefined;

beforeEach(() => {
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(found: (entries: Seen[]) => void) {
        tell = (entry) => void act(() => found([entry]));
      }
      observe(): void {}
      disconnect(): void {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const GONE: Seen = { isIntersecting: false, boundingClientRect: { top: -300, height: 200 } };

const lineup = (live: object | null, more: object = {}): LineupOut =>
  ({
    team: "Your team",
    opponent: "Gridiron Gurus",
    teamId: "1",
    opponentId: "2",
    oddsSet: 0.75,
    oddsBest: 0.8,
    oddsIfTheyFix: null,
    noOdds: null,
    holes: [],
    best: [],
    ...(live === null
      ? {}
      : {
          live: {
            known: true,
            points: 85.8,
            opponentPoints: 36.6,
            left: 3,
            opponentLeft: 2,
            ended: false,
            unscored: false,
            asOf: null,
            ...live,
          },
        }),
    ...more,
  }) as unknown as LineupOut;

function pinned(of: LineupOut, seen: Seen = GONE): HTMLElement | null {
  render(
    <div>
      <section>card</section>
      <ScorePin lineup={of} />
    </div>,
  );
  tell(seen);
  return document.querySelector<HTMLElement>(".otl-pinbar");
}
const words = (bar: HTMLElement | null): string =>
  [...(bar?.querySelectorAll(".otl-pin-score, .otl-pin-ours, .otl-pin-said") ?? [])]
    .map((part) => part.textContent)
    .join(" | ");

describe("the score under the tabs", () => {
  it("is not there before kickoff", () => {
    expect(pinned(lineup(null))).toBeNull();
  });

  it("says both scores and your chance while games are on", () => {
    const bar = pinned(lineup({}));
    expect(words(bar)).toBe("85.8 to 36.6 | 75% to win");
    expect(bar?.textContent).toContain("go to your matchup");
    expect(bar?.querySelector("[data-behind]")?.textContent).toBe("36.6");
  });

  it("says Final after the last game", () => {
    expect(words(pinned(lineup({ left: 0, opponentLeft: 0 })))).toBe("85.8 to 36.6 | Final");
  });

  it("marks neither side behind in a tie", () => {
    const bar = pinned(lineup({ points: 60.04, opponentPoints: 59.96 }));
    expect(bar?.querySelector("[data-behind]")).toBeNull();
  });

  it("says older scores in place of the chance, and whose count they are", () => {
    expect(words(pinned(lineup({ unscored: true })))).toBe("85.8 to 36.6 | Older scores");
    cleanup();
    expect(words(pinned(lineup({ countedSince: "2026-11-08T19:00:00Z" })))).toBe(
      "85.8 to 36.6 | Our count | 75% to win",
    );
  });

  it("leaves the chance out when none is known", () => {
    expect(words(pinned(lineup({}, { oddsSet: null, oddsBest: null })))).toBe("85.8 to 36.6");
  });

  it("stays away while the card is on screen, below it, or hidden with its page", () => {
    for (const [isIntersecting, top, height] of [
      [true, 0, 200],
      [false, 900, 200],
      [false, 0, 0],
    ] as const) {
      expect(
        pinned(lineup({}), { isIntersecting, boundingClientRect: { top, height } }),
      ).toBeNull();
      cleanup();
    }
  });
});
