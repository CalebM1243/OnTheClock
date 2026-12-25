import { describe, expect, it } from "vitest";

import type { DraftContext } from "../src/core/api.gen";
import { checkSeat, movedNotice } from "../src/core/seat-follow";
import { demoMessages } from "../src/demo/scenario";
import { demo } from "./helpers";

function context(order: Record<string, string>, auction = false): DraftContext {
  const live = demoMessages(demo()).find((m) => m.type === "live")!;
  const base = live.snapshot.context;
  return {
    ...base,
    slotToManagerId: order,
    settings: { ...base.settings, draftType: auction ? "auction" : "snake", teams: 10 },
  };
}

describe("checkSeat", () => {
  it("learns the manager of the column when none is known", () => {
    expect(checkSeat(context({ "3": "a", "4": "b" }), null, 3)).toEqual({
      kind: "learn",
      managerId: "a",
    });
  });
  it("does nothing while no order is placed", () => {
    expect(checkSeat(context({}), null, 3)).toEqual({ kind: "same" });
    expect(checkSeat(context({}), "a", 3)).toEqual({ kind: "same" });
  });
  it("does nothing for a column nobody holds yet", () => {
    expect(checkSeat(context({ "4": "b" }), null, 3)).toEqual({ kind: "same" });
  });
  it("does nothing while the manager is where they were", () => {
    expect(checkSeat(context({ "3": "a" }), "a", 3)).toEqual({ kind: "same" });
  });
  it("follows the manager to a new column and says so", () => {
    const check = checkSeat(context({ "10": "a", "3": "b" }), "a", 3);
    expect(check).toEqual({
      kind: "move",
      slot: 10,
      notice: "The draft order changed: your first pick is now 1.10.",
    });
  });
  it("follows through two reshuffles in a row", () => {
    const first = checkSeat(context({ "10": "a" }), "a", 3);
    expect(first.kind === "move" && first.slot).toBe(10);
    const second = checkSeat(context({ "2": "a" }), "a", 10);
    expect(second.kind === "move" && second.slot).toBe(2);
  });
  it("asks again when the manager is no longer in the draft", () => {
    const check = checkSeat(context({ "3": "b" }), "a", 3);
    expect(check.kind).toBe("gone");
  });
  it("keeps a mock draft (managers named by column) where it is", () => {
    expect(checkSeat(context({ "3": "3", "4": "4" }), "3", 3)).toEqual({ kind: "same" });
  });
  it("words an auction without a pick number", () => {
    expect(movedNotice(4, 10, true)).toBe("The draft order changed: your team is now number 4.");
  });
});
