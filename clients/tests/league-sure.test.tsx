import { cleanup, render, screen, act } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { howSureText } from "../src/league/HowSure";
import { Loading, SLOW_AFTER_MS, SLOW_TEXT } from "../src/league/Loading";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("howSureText", () => {
  it("separates what is tested from what is only an estimate", () => {
    const lineup = (platform: "sleeper" | "espn", weeklySource = "sleeper", guillotine = false) =>
      howSureText({ tab: "lineup", platform, guillotine, weeklySource });
    expect(lineup("sleeper")).toContain("tested. About +0.9 points a week");
    expect(lineup("espn")).toContain("Not tested on ESPN leagues");
    expect(lineup("sleeper", "own")).toBe("How sure: estimates only.");
    expect(lineup("sleeper", "form")).toBe("How sure: estimates only.");
    expect(lineup("sleeper", "sleeper", true)).toBe("How sure: estimates only.");
    expect(howSureText({ tab: "waivers", lateBid: false })).toBe(
      "How sure: not proven to beat competitive managers.",
    );
    expect(howSureText({ tab: "waivers", lateBid: true })).toContain("tested on made-up leagues");
    expect(howSureText({ tab: "waivers", lateBid: true })).toContain("Not tested on ESPN managers");
    expect(howSureText({ tab: "waivers", lateBid: true })).not.toContain("competitive managers");
  });
});

describe("the loading line", () => {
  beforeEach(() => vi.useFakeTimers());

  it("is a polite status, and adds the 15-second note only after 3 seconds", async () => {
    render(<Loading>Grading your league's moves…</Loading>);
    const line = screen.getByRole("status");
    expect(line.textContent).toBe("Grading your league's moves…");
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2999);
    });
    expect(line.textContent).not.toContain(SLOW_TEXT);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(line.textContent).toBe(`Grading your league's moves… ${SLOW_TEXT}`);
    expect(SLOW_TEXT).toBe("The first look can take about 15 seconds.");
    expect(SLOW_AFTER_MS).toBe(3000);
  });

  it("clears its timer when it goes away before 3 seconds", async () => {
    const set = vi.spyOn(globalThis, "setTimeout");
    const clear = vi.spyOn(globalThis, "clearTimeout");
    const { unmount } = render(<Loading>Working…</Loading>);
    const index = set.mock.calls.findIndex((call) => call[1] === 3000);
    expect(index).toBeGreaterThanOrEqual(0);
    const timer = set.mock.results[index]?.value;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    await act(() => {
      unmount();
    });
    expect(clear.mock.calls.some((call) => call[0] === timer)).toBe(true);
    set.mockRestore();
    clear.mockRestore();
  });

  it("goes when the answer comes, and never fires after it", async () => {
    const { rerender } = render(<Loading>Working…</Loading>);
    rerender(<p>Done</p>);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(screen.queryByText(SLOW_TEXT, { exact: false })).toBeNull();
    expect(vi.getTimerCount()).toBe(0);
  });
});
