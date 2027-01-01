/** The small card at the mouse (issue #2227). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { factsOf, forgetReads, peekAt, READS_A_MINUTE } from "../src/player/peek-read";
import { PlayerOpener, REACH_MS, REST_MS, TapName } from "../src/player/Tap";
import type { PlayerPlace } from "../src/player/load";
import type { PlayerView } from "../src/core/api.gen";

const VIEW = {
  playerId: "1",
  status: "free",
  byeWeek: 9,
  games: [1, 2, 3, 4].map((week) => ({ week, points: week * 3, bye: false })),
  ahead: { week: 5, weeks: [{ week: 5, points: 12.4 }] },
  matchup: { opponent: "BUF", home: false, kickoff: "2027-10-10T17:00:00Z", started: false },
  opponents: {},
} as unknown as PlayerView;

const answer = () => Response.json(VIEW);
let reads = 0;
const place = (token = "t"): PlayerPlace => ({
  serverUrl: "https://s",
  storage: {
    getItem: () => JSON.stringify({ leagueId: "987654321012345678", username: "someone" }),
  },
  fetch: () => {
    reads += 1;
    return Promise.resolve(answer());
  },
  token,
  platform: "sleeper",
});

/** A mouse (or only a finger) on this device. */
function device(mouse: boolean): void {
  window.matchMedia = ((query: string) => ({
    matches: mouse && query.includes("hover"),
  })) as unknown as typeof window.matchMedia;
}

beforeEach(() => {
  reads = 0;
  forgetReads();
  device(true);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const player = (n: number) => ({
  playerId: String(n),
  name: `Player ${n}`,
  position: "WR",
  team: "KC",
});

function page(props: { noPeek?: boolean; many?: number } = {}) {
  render(
    <PlayerOpener platform="sleeper" {...(props.noPeek === true ? { noPeek: true } : {})}>
      {Array.from({ length: props.many ?? 1 }, (_, i) => (
        <TapName key={i} player={player(i + 1)} />
      ))}
    </PlayerOpener>,
  );
}

const name = (n = 1): HTMLElement => screen.getByRole("button", { name: `Player ${n}` });
const rest = (el: HTMLElement, pointerType = "mouse"): void => {
  fireEvent.pointerEnter(el, { pointerType, clientX: 100 });
};
const card = (): Element | null => document.querySelector(".ot-peek");
const wait = async (ms: number): Promise<void> => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
    await vi.dynamicImportSettled();
  });
};

describe("resting the mouse on a name", () => {
  beforeEach(async () => {
    await import("../src/player/Peek");
    vi.useFakeTimers();
  });

  it("shows the card after the rest, hidden from screen readers, and takes it away", async () => {
    page();
    rest(name());
    await wait(REST_MS - 1);
    expect(card()).toBeNull();
    await wait(1);
    expect(card()?.getAttribute("aria-hidden")).toBe("true");
    expect(card()?.textContent).toContain("WR · KC");
    expect(card()?.textContent).toContain("Click for more");
    fireEvent.pointerLeave(name());
    await wait(REACH_MS);
    expect(card()).toBeNull();
  });

  it("stays while the mouse goes onto it", async () => {
    page();
    rest(name());
    await wait(REST_MS);
    fireEvent.pointerLeave(name());
    fireEvent.pointerEnter(card() as Element);
    await wait(REACH_MS * 2);
    expect(card()).not.toBeNull();
  });

  it("goes with Escape and with the page scrolling", async () => {
    page();
    rest(name());
    await wait(REST_MS);
    void act(() => {
      fireEvent.keyDown(document, { key: "Escape" });
    });
    expect(card()).toBeNull();
    rest(name());
    await wait(REST_MS);
    void act(() => {
      fireEvent.scroll(window);
    });
    expect(card()).toBeNull();
  });

  it("shows nothing while the mouse only sweeps over names", async () => {
    page({ many: 40 });
    for (let n = 1; n <= 40; n += 1) {
      rest(name(n));
      await wait(50);
      fireEvent.pointerLeave(name(n));
    }
    await wait(REST_MS * 2);
    expect(card()).toBeNull();
  });

  it("is never there for a finger, a pen, a touch screen or the live draft", async () => {
    page();
    rest(name(), "touch");
    rest(name(), "pen");
    await wait(REST_MS * 2);
    device(false);
    rest(name());
    await wait(REST_MS * 2);
    expect(card()).toBeNull();
    cleanup();
    device(true);
    page({ noPeek: true });
    rest(name());
    await wait(REST_MS * 2);
    expect(card()).toBeNull();
  });

  it("is not opened by the keyboard's focus alone", async () => {
    page();
    fireEvent.focus(name());
    await wait(REST_MS * 2);
    expect(card()).toBeNull();
  });
});

describe("what it reads and says", () => {
  it("says the game, what is expected and the last three games", () => {
    const facts = factsOf(VIEW, () => "Sun 12:00 PM");
    expect(facts.game).toBe("@ BUF · Sun 12:00 PM");
    expect(facts.expected).toBe(12.4);
    expect(facts.last.map((g) => g.week)).toEqual([2, 3, 4]);
    expect(factsOf({ ...VIEW, byeWeek: 5 }, () => "").game).toBe("Bye week");
  });

  it("reads once for the card and the full view that follows", async () => {
    const first = await peekAt(place("once"), "1", () => true);
    expect(first?.kind).toBe("ok");
    const { loadPlayer } = await import("../src/player/load");
    await loadPlayer(place("once"), "1");
    expect(reads).toBe(1);
  });

  it("reads nothing for a name already left, and at most 30 a minute", async () => {
    expect(await peekAt(place("left"), "1", () => false)).toBeNull();
    expect(reads).toBe(0);
    for (let n = 0; n < READS_A_MINUTE + 5; n += 1) {
      await peekAt(place("many"), String(n), () => true);
    }
    expect(reads).toBe(READS_A_MINUTE);
  });
});
