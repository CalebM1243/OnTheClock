// A wait that already says how long gets no second time (#1553).
import { act, cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Loading, SLOW_AFTER_MS, SLOW_TEXT } from "../src/league/Loading";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("a wait with its own time", () => {
  it.each([
    [true, false],
    [false, true],
  ])("timed %s adds the second time: %s", async (timed, added) => {
    vi.useFakeTimers();
    render(<Loading timed={timed}>Reading past drafts, half a minute.</Loading>);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(SLOW_AFTER_MS + 100);
    });
    expect((document.body.textContent ?? "").includes(SLOW_TEXT)).toBe(added);
  });
});
