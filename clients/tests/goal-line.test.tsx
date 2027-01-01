/** Who is near the goal line (#2874). Every player is made up. */
import { act, cleanup, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DriveOut, LineupNameOut, LineupOut } from "../src/core/api.gen";
import { driveOf, nearLine } from "../src/league/goal-line";
import { NearLine } from "../src/league/NearLine";

const NOW = Date.parse("2027-11-14T19:00:00Z");
beforeEach(() => {
  vi.useFakeTimers({ now: NOW });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const drive = (redZone: boolean, ago = 0): DriveOut => ({
  redZone,
  asOf: new Date(NOW - ago).toISOString(),
});
const who = (name: string, has?: DriveOut): LineupNameOut => ({
  name,
  position: "WR",
  playerId: name,
  ...(has === undefined ? {} : { drive: has }),
});
const lineup = (mine: LineupNameOut[], theirs: LineupNameOut[] = []): LineupOut =>
  ({ live: { leftNames: mine, opponentLeftNames: theirs } }) as unknown as LineupOut;

const plain = (words: string): string => words.replaceAll("\u00a0", " ");

describe("who has the ball", () => {
  it("parts near the goal line from elsewhere", () => {
    expect(driveOf(drive(true))).toBe("near");
    expect(driveOf(drive(false))).toBe("ball");
    expect(driveOf(undefined)).toBeUndefined();
  });

  it("says nothing from a read over three minutes old", () => {
    expect(driveOf(drive(true, 180_000))).toBe("near");
    expect(driveOf(drive(true, 180_001))).toBeUndefined();
  });
});

describe("the line under the score", () => {
  const near = drive(true);

  it("names yours, and theirs only if none of yours", () => {
    const mine = [who("Bo Jessup", near), who("Cy Larkin", drive(false))];
    const theirs = [who("Ada Quarles", near)];
    expect(plain(nearLine(lineup(mine, theirs)))).toBe("B. Jessup is near the goal line.");
    expect(plain(nearLine(lineup([who("Cy Larkin")], theirs)))).toBe(
      "Theirs: A. Quarles is near the goal line.",
    );
    expect(nearLine(lineup([who("Cy Larkin")]))).toBe("");
  });

  it("names two, and counts the rest where they would not fit", () => {
    const two = [who("Bo Jay", near), who("Cy Lee", near)];
    expect(plain(nearLine(lineup(two)))).toBe("B. Jay and C. Lee are near the goal line.");
    const long = [who("Bo Featherstonehaugh", near), who("Cy Larkin", near)];
    expect(plain(nearLine(lineup(long)))).toBe(
      "B. Featherstonehaugh and 1 more are near the goal line.",
    );
  });

  it("is heard at most once a minute, and keeps its place when empty", () => {
    const one = lineup([who("Bo Jessup", near)]);
    const view = render(<NearLine lineup={one} />);
    const heard = (): string => plain(screen.getByRole("status").textContent ?? "");
    expect(heard()).toBe("B. Jessup is near the goal line.");

    view.rerender(<NearLine lineup={lineup([who("Bo Jessup")])} />);
    expect(heard()).toBe("");
    expect(view.container.querySelector("p.otl-near")?.textContent).toBe("");

    void act(() => {
      vi.advanceTimersByTime(10_000);
    });
    view.rerender(<NearLine lineup={lineup([who("Cy Larkin", drive(true, -10_000))])} />);
    expect(heard()).toBe("");
    void act(() => {
      vi.advanceTimersByTime(50_000);
    });
    expect(heard()).toBe("C. Larkin is near the goal line.");
  });
});
