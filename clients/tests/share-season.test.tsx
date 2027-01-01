import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setOutbox } from "../src/core/reports";
import { Recap } from "../src/league/Recap";
import type { RecapInput } from "../src/league/recap-text";
import { fakeContext } from "./share-canvas";

const INPUT: RecapInput = {
  season: 2026,
  teamName: (t) => (t === 1 ? "Gridiron Ghosts" : "Punt Intended"),
  records: [{ team: 1, wins: 11, losses: 3, ties: 0, pointsFor: 1523.4 }],
  draft: [
    { team: "Gridiron Ghosts", teamNo: 1, player: "Gem Back", round: 9, surplus: 80 },
    { team: "Gridiron Ghosts", teamNo: 1, player: "Flop End", round: 1, surplus: -60 },
  ],
  finish: { champion: { team: 1, name: "Gridiron Ghosts" }, mine: null },
};

describe("Share my season", () => {
  const shared = vi.fn();
  beforeEach(() => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      () => fakeContext().context,
    );
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) =>
      done(new Blob(["png"])),
    );
    vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue("data:image/png;base64,AA");
    setOutbox({ base: "/", page: () => "league", pageError: () => undefined, shared });
  });
  afterEach(() => {
    cleanup();
    setOutbox(null);
    vi.restoreAllMocks();
  });

  const button = () => screen.queryByRole("button", { name: "Share my season" });

  it("shows only once your team is known and has something to post", () => {
    const view = render(<Recap input={INPUT} />);
    expect(button()).toBeNull();
    view.rerender(<Recap input={INPUT} you={2} />);
    expect(button()).toBeNull();
    view.rerender(<Recap input={INPUT} you={1} />);
    expect(button()).not.toBeNull();
    expect(screen.getByRole("button", { name: "Copy as text" })).toBeTruthy();
  });

  it("draws your card, adds what you tick and counts a save", async () => {
    render(<Recap input={INPUT} you={1} />);
    fireEvent.click(button()!);
    const picture = await screen.findByRole("img");
    expect(picture.getAttribute("alt")).toContain("2026 season. Gridiron Ghosts: Champions.");
    expect(picture.getAttribute("alt")).not.toContain("Draft bust");
    const tick = screen.getByRole("checkbox", { name: /Add "Draft bust"/ });
    expect((tick as HTMLInputElement).checked).toBe(false);
    fireEvent.click(tick);
    await waitFor(() =>
      expect(screen.getByRole("img").getAttribute("alt")).toContain("Draft bust"),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Save picture" }));
    expect(shared).toHaveBeenCalledWith("season", "save");
  });
});
