/** Edges of the extension's reading of an ESPN league page (`extension/espn-league.ts`). */
import { describe, expect, it } from "vitest";

import {
  HISTORY_REFRESH_MS,
  HISTORY_SENT,
  LeagueReader,
  REFRESH_MS,
} from "../src/extension/espn-league";

const ME = "{11111111-1111-4111-8111-111111111111}";
const LEAGUE = {
  scoringPeriodId: 2,
  seasonId: 2026,
  settings: { rosterSettings: { lineupSlotCounts: { "2": 1 } } },
  teams: [{ id: 1, owners: [ME], roster: { entries: [] } }],
};

/** The same league's rosters in week 1, one player with a score. */
const WEEK = {
  teams: [
    {
      id: 1,
      roster: {
        entries: [
          {
            playerId: 900001,
            lineupSlotId: 2,
            playerPoolEntry: {
              player: {
                fullName: "Made Up",
                defaultPositionId: 2,
                stats: [
                  {
                    seasonId: 2026,
                    scoringPeriodId: 1,
                    statSourceId: 0,
                    statSplitTypeId: 1,
                    appliedTotal: 5,
                  },
                ],
              },
            },
          },
        ],
      },
    },
  ],
};

describe("the league reader's edges", () => {
  it("does not read the past weeks again until the whole keeping time has gone", async () => {
    const urls: string[] = [];
    let now = 0;
    const sent: unknown[] = [];
    const reader = new LeagueReader({
      href: () => "https://fantasy.espn.com/football/team?leagueId=1111",
      cookies: () => `SWID=${ME}`,
      fetch: (url) => {
        urls.push(url);
        const body = url.includes("mRoster&scoringPeriodId") ? WEEK : LEAGUE;
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
      },
      send: (message) => {
        if (message.route !== "transactions") return Promise.resolve("sent");
        sent.push(message);
        return Promise.resolve(HISTORY_SENT);
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => now,
      today: () => new Date("2026-12-15T00:00:00Z"),
      history: true,
    });
    const weekReads = () => urls.filter((url) => url.includes("mRoster&scoringPeriodId")).length;
    await reader.check();
    expect(reader.historyOutcome).toBe(HISTORY_SENT);
    expect(weekReads()).toBe(1);
    now = HISTORY_REFRESH_MS - REFRESH_MS;
    await reader.check();
    expect(weekReads()).toBe(1);
    // Sent again hours later, it still says when ESPN was read (#2049).
    expect(sent).toHaveLength(2);
    expect(sent[1]).toEqual(sent[0]);
    expect(JSON.stringify(sent[1])).toContain('"readAt":0');
  });
});
