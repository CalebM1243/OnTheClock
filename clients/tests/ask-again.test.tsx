/** A block that says there's no connection asks again by itself (#1551). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { APART_MS, forgetAsked, passes, SPREAD_MS } from "../src/site/ask-again";
import { NO_CONNECTION, OUR_SIDE, Problem } from "../src/site/Problem";

beforeEach(() => {
  forgetAsked();
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const online = (): void => {
  window.dispatchEvent(new Event("online"));
  vi.advanceTimersByTime(SPREAD_MS);
};
const toFront = (): void => {
  document.dispatchEvent(new Event("visibilitychange"));
  vi.advanceTimersByTime(SPREAD_MS);
};

const block = (message: string, onRetry: () => void) => (
  <Problem what="this week" message={message} onRetry={onRetry} />
);

describe("which trouble passes by itself", () => {
  it.each([
    [NO_CONNECTION, true],
    ["Something went wrong on our side. Try again in a minute. (502)", true],
    ["Something went wrong on our side. Try again in a minute. (504)", true],
    ["Sleeper isn't answering right now. Try again in a minute.", true],
    ["Something went wrong on our side. Try again in a minute. (500)", false],
    [OUR_SIDE, false],
    ["Too many tries. Wait a minute, then try again.", false],
  ])("%s: %s", (message, yes) => {
    expect(passes(message)).toBe(yes);
  });
});

describe("a block with a connection problem", () => {
  it("asks once on coming back, and at most every ten seconds", () => {
    const again = vi.fn();
    render(block(NO_CONNECTION, again));
    online();
    online();
    toFront();
    expect(again).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(APART_MS);
    toFront();
    expect(again).toHaveBeenCalledTimes(2);
  });

  it("never asks on a timer alone, or for an answer that stays", () => {
    const again = vi.fn();
    render(block(NO_CONNECTION, again));
    vi.advanceTimersByTime(APART_MS * 6);
    expect(again).not.toHaveBeenCalled();
    cleanup();
    render(block("Something went wrong on our side. Try again in a minute. (500)", again));
    online();
    expect(again).not.toHaveBeenCalled();
  });

  it("waits while the person is typing", () => {
    const again = vi.fn();
    const field = document.body.appendChild(document.createElement("input"));
    render(block(NO_CONNECTION, again));
    field.focus();
    online();
    expect(again).not.toHaveBeenCalled();
    field.remove();
  });

  it("is read out once, not again after it asked and failed", () => {
    render(block(NO_CONNECTION, () => undefined));
    expect(screen.getByRole("alert")).toBeTruthy();
    online();
    cleanup();
    render(block(NO_CONNECTION, () => undefined));
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
