/** The team is kept for later even when the live panel's script needed a second try. */
import { act, cleanup, render } from "@testing-library/preact";
import { afterEach, expect, it, vi } from "vitest";

import { DraftStore } from "../src/core/state";
import { DRAFT_RECORD_KEY } from "../src/dashboard/draft-record-store";

const RECORD = {
  league: "sleeper:1",
  season: "2026",
  who: "",
  draftId: "9",
  grade: "A",
  tone: "good",
  place: 1,
  teams: 12,
  notes: [],
  picks: [{ at: "1.03", id: "p1", name: "Made Up", pos: "RB", team: "KC" }],
};

afterEach(() => {
  cleanup();
  vi.doUnmock("../src/dashboard/live-part");
});

/** The hook on a page that follows a draft, with a panel script that is lost at first. */
async function following() {
  vi.resetModules();
  let online = false;
  vi.doMock("../src/dashboard/live-part", () => {
    if (!online) throw new Error("Failed to fetch dynamically imported module");
    return { PANEL_CSS: "", draftRecordOf: () => RECORD, noteMyPicks: () => undefined };
  });
  const { useKeptDraft } = await import("../src/dashboard/draft-memory");
  const { loadLive } = await import("../src/dashboard/live-later");
  const setItem = vi.fn();
  const storage = { getItem: () => null, setItem };
  const store = new DraftStore();
  function Page(): null {
    useKeptDraft(storage, store, { following: true, draftId: "9", slot: 3, account: null });
    return null;
  }
  const page = render(<Page />);
  await expect(loadLive()).rejects.toThrow();
  online = true;
  return { page, loadLive, setItem };
}

it("keeps the team once the script comes, on a later try", async () => {
  const { loadLive, setItem } = await following();
  expect(setItem).not.toHaveBeenCalled();
  await loadLive();
  expect(setItem).toHaveBeenCalledWith(DRAFT_RECORD_KEY, expect.stringContaining('"A"'));
});

it("keeps nothing for a page that left before the script came", async () => {
  const { page, loadLive, setItem } = await following();
  await act(() => page.unmount()); // effects are cleaned up a moment later
  await loadLive();
  expect(setItem).not.toHaveBeenCalled();
});
