/** A tap on a League tab marks the tab first; the page follows after the next paint. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TabBar } from "../src/league/TabBar";
import { afterPaint } from "../src/ui/after-paint";
import type { LeagueTab } from "../src/league/types";

vi.unmock("../src/ui/after-paint");

const TABS = [
  { id: "week", label: "This week" },
  { id: "lineup", label: "Lineup" },
  { id: "waivers", label: "Waivers" },
] as unknown as readonly LeagueTab[];

const marked = (): readonly string[] =>
  screen
    .getAllByRole("button")
    .filter((button) => button.getAttribute("aria-pressed") === "true")
    .map((button) => button.textContent ?? "");
const tap = (name: string): boolean => fireEvent.click(screen.getByRole("button", { name }));

describe("work after a paint", () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("runs once, after a frame and not in it", () => {
    const next = vi.fn();
    afterPaint(next);
    expect(next).not.toHaveBeenCalled();
    vi.advanceTimersToNextFrame();
    vi.advanceTimersByTime(1);
    expect(next).toHaveBeenCalledTimes(1);
    vi.runAllTimers();
    expect(next).toHaveBeenCalledTimes(1);
  });

  it("does not run when called off, before the paint or after it", () => {
    const next = vi.fn();
    afterPaint(next)();
    const stop = afterPaint(next);
    vi.advanceTimersToNextFrame();
    stop();
    vi.runAllTimers();
    expect(next).not.toHaveBeenCalled();
  });

  it("marks the tapped tab before the page is asked to change; the last tap wins", async () => {
    const onPick = vi.fn();
    const { rerender } = render(<TabBar tabs={TABS} view="week" onPick={onPick} />);
    tap("Lineup");
    await Promise.resolve();
    rerender(<TabBar tabs={TABS} view="week" onPick={onPick} />);
    expect(marked()).toEqual(["Lineup"]);
    expect(onPick).not.toHaveBeenCalled();
    tap("Waivers");
    vi.runAllTimers();
    expect(onPick.mock.calls).toEqual([["waivers"]]);
    rerender(<TabBar tabs={TABS} view="waivers" onPick={onPick} />);
    expect(marked()).toEqual(["Waivers"]);
  });

  it("goes back to the open tab at once when that is tapped, and calls the other off", () => {
    const onPick = vi.fn();
    const { rerender } = render(<TabBar tabs={TABS} view="week" onPick={onPick} />);
    tap("Lineup");
    tap("This week");
    expect(onPick.mock.calls).toEqual([["week"]]);
    vi.runAllTimers();
    expect(onPick).toHaveBeenCalledTimes(1);
    rerender(<TabBar tabs={TABS} view="week" onPick={onPick} />);
    expect(marked()).toEqual(["This week"]);
  });
});
