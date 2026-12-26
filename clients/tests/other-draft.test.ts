/** Another of the person's drafts, mentioned on the live page when it is on or soon. */
import { describe, expect, it } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { otherDraft } from "../src/dashboard/other-draft";

const league = (leagueId: string, status: string): SleeperUserLeague => ({
  draftId: `9${leagueId}`,
  guillotine: false,
  draftStart: null,
  formatName: "",
  lastSeason: false,
  previousLeagueId: null,
  season: null,
  leagueId,
  name: `League ${leagueId}`,
  status,
  teams: 10,
});

describe("the other draft", () => {
  it("is one that is on now, not the one being followed", () => {
    const leagues = [league("1", "drafting"), league("2", "drafting")];
    expect(otherDraft(leagues, "91", 0)).toEqual({
      draftId: "92",
      leagueId: "2",
      name: "League 2",
      when: "is on now.",
    });
  });

  it("is none when nothing else is on or about to be", () => {
    expect(otherDraft([league("1", "drafting"), league("2", "complete")], "91", 0)).toBeNull();
  });
});
