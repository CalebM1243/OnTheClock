/** The person's own part of a page is waited for a moment, so it doesn't push the rest away. */
import { act, cleanup, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { HOLD_MS, useHold } from "../src/ui/hold";
import { BookView } from "../src/yearbook/YearbookApp";

function Page(props: { readonly ready: boolean; readonly settled: boolean }) {
  return <p>{useHold(props.ready, props.settled) ? "grey shapes" : "drawn"}</p>;
}
const said = (): string | null => document.querySelector("p")?.textContent ?? null;

beforeEach(() => void vi.useFakeTimers());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("a page that waits for the person's own part", () => {
  it("draws as soon as both are in", () => {
    const { rerender } = render(<Page ready settled={false} />);
    expect(said()).toBe("grey shapes");
    rerender(<Page ready settled />);
    expect(said()).toBe("drawn");
  });

  it("waits only so long, and never goes back to the shapes", () => {
    const { rerender } = render(<Page ready settled={false} />);
    void act(() => void vi.advanceTimersByTime(HOLD_MS - 1));
    expect(said()).toBe("grey shapes");
    void act(() => void vi.advanceTimersByTime(1));
    expect(said()).toBe("drawn");
    rerender(<Page ready settled />);
    expect(said()).toBe("drawn");
  });

  it("holds nothing where there is nothing to wait for", () => {
    render(<Page ready settled />);
    expect(said()).toBe("drawn");
  });
});

describe("the yearbook's list of parts", () => {
  const card = { luck: null, moves: [], teamNames: {}, teams: [] } as never;
  const book = { card, ended: undefined, odds: null, draft: null } as never;

  it("names every part while the season is being read, and only what there is after", () => {
    const { rerender } = render(<BookView league="Made Up" book={book} done={false} />);
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toContain("Record book");
    expect(screen.queryAllByRole("link")).toEqual([]);
    rerender(<BookView league="Made Up" book={book} done />);
    expect(screen.queryAllByRole("listitem")).toEqual([]);
  });
});
