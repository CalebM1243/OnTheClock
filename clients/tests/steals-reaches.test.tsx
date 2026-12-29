/** The league's steals and reaches under the power ranking (#2573). */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LeaguePick } from "../src/core/api.gen";
import { reportView } from "../src/core/report-view";
import { reduce, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoDraftReport, demoMessages } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { NOW, demo, demoState } from "./helpers";

afterEach(() => {
  cleanup();
  Reflect.deleteProperty(navigator, "clipboard");
});

const pick = (managerId: string, playerName: string, extra: Partial<LeaguePick> = {}) => ({
  managerId,
  playerName,
  position: "WR" as const,
  pickNo: 61,
  adp: 38,
  paid: null,
  expectedPrice: null,
  gain: 23,
  ...extra,
});

function withReport(steals?: LeaguePick[], reaches?: LeaguePick[], auction = false): DraftState {
  const [live] = demoMessages(demo());
  const snapshot = { ...live.snapshot, status: "complete" as const, onTheClock: null };
  const over = reduce(demoState(), {
    kind: "message",
    message: { ...live, feed: "finished", snapshot },
  });
  const message = demoDraftReport();
  const report = {
    ...message.report,
    ...(auction ? { draftType: "auction" as const } : {}),
    ...(steals ? { steals } : {}),
    ...(reaches ? { reaches } : {}),
  };
  return reduce(over, { kind: "message", message: { ...message, report } });
}

const show = (state: DraftState) =>
  render(<Panel view={buildView(state, 7, NOW)} onChooseSlot={vi.fn()} onRetry={vi.fn()} />);

describe("steals and reaches", () => {
  it("lists both, marks your own pick in each, and copies them after the ranking", async () => {
    const writeText = vi.fn((_text: string) => Promise.resolve());
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    const state = withReport(
      [pick("m7", "Mine Late"), pick("m2", "Theirs Late")],
      [pick("m7", "Mine Early", { pickNo: 10, adp: 30, gain: -20 })],
    );
    const rows = reportView(state, 7)!.steals;
    expect(rows.map((row) => [row.player.name, row.mine, row.words])).toEqual([
      ["Mine Late", true, "pick 61, usually 38"],
      ["Theirs Late", false, "pick 61, usually 38"],
    ]);
    show(state);
    const card = within(screen.getByRole("region", { name: "Steals and reaches" }));
    const reaches = within(card.getByRole("list", { name: "Reaches" }));
    expect(reaches.getByRole("listitem").textContent).toContain("pick 10, usually 30");
    expect(reaches.getByText("You")).toBeTruthy();
    expect(card.getByText(/Against where he usually goes/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy as text" }));
    await waitFor(() => expect(writeText).toHaveBeenCalled());
    const text = writeText.mock.calls[0]![0];
    expect(text).toMatch(/\n\nSteals\n1\. Mine Late \(.+\): pick 61\n2\. Theirs Late/);
    expect(text).toMatch(/\n\nReaches\n1\. Mine Early \(.+\): pick 10$/);
    // The platform's average places never leave the signed-in screen.
    expect(text).not.toContain("usually");
  });

  it("words an auction in dollars", () => {
    const paid = { pickNo: null, paid: 31, expectedPrice: 44.2, gain: 13.2 };
    const view = reportView(withReport([pick("m2", "Cheap", paid)], [], true), 7)!;
    expect(view.steals[0]!.words).toBe("$31 paid, about $44 expected");
    expect(view.swingNote).toContain("what he usually costs");
    expect(view.shareText).toMatch(/1\. Cheap \(.*\): \$31 paid$/);
  });

  it("shows one list alone, and no card without either", () => {
    show(withReport([pick("m2", "Only")]));
    expect(screen.getByRole("list", { name: "Steals" })).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Reaches" })).toBeNull();
    cleanup();
    const state = withReport();
    expect(reportView(state, 7)!.shareText).not.toContain("Steals");
    show(state);
    expect(screen.queryByRole("region", { name: "Steals and reaches" })).toBeNull();
  });
});
