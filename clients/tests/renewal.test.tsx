/** Sleeper gives a renewed league a new number: finding this year's (#1313). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { NewSeason } from "../src/league/NewSeason";
import { findRenewal } from "../src/league/renewal";

afterEach(cleanup);

const league = (leagueId: string, previousLeagueId: string | null): SleeperUserLeague => ({
  draftId: null,
  draftStart: null,
  formatName: "",
  guillotine: false,
  lastSeason: false,
  leagueId,
  name: "Office",
  previousLeagueId,
  season: "2027",
  status: "pre_draft",
  teams: 10,
});

const OLD = { leagueId: "1", name: "Office", teams: 10 };

describe("this year's league", () => {
  it("is the one renewed from the chosen league", () => {
    expect(findRenewal([league("2", "1")], OLD)).toMatchObject({ kind: "found", sure: true });
  });

  it("is only a likeness after two renewals, and several are for the person to pick", () => {
    expect(findRenewal([league("3", "2")], OLD)).toMatchObject({ kind: "found", sure: false });
    expect(findRenewal([league("3", "2"), league("4", "9")], OLD)).toEqual({ kind: "look" });
  });

  it("is none while the chosen league is still listed", () => {
    expect(findRenewal([league("1", null)], OLD)).toBeNull();
  });

  it("is one quiet line when the card above is about it already (#1553)", () => {
    const onGo = vi.fn();
    const found = { kind: "found", league: league("2", "1"), sure: true } as const;
    render(<NewSeason found={found} name={null} line onGo={onGo} />);
    fireEvent.click(screen.getByRole("button", { name: "Go to this year's league" }));
    expect(onGo).toHaveBeenCalledWith(found.league);
  });
});
