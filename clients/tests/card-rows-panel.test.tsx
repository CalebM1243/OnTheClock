/** The pick card's list with rows held under "Show more" (issue #2462). */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { buildView } from "../src/core/view";
import { Panel } from "../src/ui/Panel";
import { NOW, demoState } from "./helpers";

afterEach(cleanup);

/** The demo's advice with `far` options (by place in the list) well behind and sure to
 * last, and every other close behind. */
function show(far: readonly number[], unknown: readonly number[] = []) {
  const state = demoState();
  const advice = structuredClone(state.advice!) as any;
  advice.advice.advice.options.forEach((option: any, i: number) => {
    option.behindBest = unknown.includes(i) ? null : far.includes(i) ? 70 : Math.min(i, 5) / 2;
    option.stays = far.includes(i) ? 1 : 0.5;
  });
  const view = buildView({ ...state, advice }, 7, NOW);
  rankOf = new Map(view.advice.listed.map((row) => [row.name, row.rank]));
  render(<Panel view={view} onChooseSlot={() => undefined} onRetry={() => undefined} />);
}

const table = (): HTMLElement => screen.getByRole("table", { name: "Other options" });
/** Each row's rank, looked up by the name in it: the rows draw no number (issue #2804). */
let rankOf = new Map<string, number>();
const rank = (row: Element | null): number =>
  rankOf.get(row?.querySelector(".otc-player-name")?.getAttribute("title") ?? "") ?? 0;
const ranks = (): number[] => within(table()).getAllByRole("row").slice(1).map(rank);

describe("rows that wait under Show more", () => {
  it("gives their places to the next rows and keeps every true rank", () => {
    show([2, 3]);
    expect(ranks()).toEqual([2, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]);
  });

  it("brings them back in their places, with focus on the first one", () => {
    show([2, 3]);
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    expect(ranks()).toEqual(ranks().map((_, i) => i + 2));
    expect(rank(document.activeElement)).toBe(3);
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
  });

  it("says what a dash means, only while one is up", () => {
    show([], [1]);
    expect(screen.getByText(/wasn’t compared closely/)).toBeTruthy();
    cleanup();
    show([]);
    expect(screen.queryByText(/wasn’t compared closely/)).toBeNull();
  });
});
