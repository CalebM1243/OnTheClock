/** The edges of the drafts to come (issue #2429): leagues and dates that can't be used, and
 * what the Draft page says about when. */
import { describe, expect, it } from "vitest";

import type { SleeperUserLeague } from "../src/core/api.gen";
import { draftWhen, nextDrafts } from "../src/dashboard/next-drafts";

/** A fixed "now": Monday 6 September 2027, noon UTC. */
const NOW = Date.UTC(2027, 8, 6, 12);
const HOUR = 60 * 60 * 1000;
const DAY = 24 * HOUR;

function league(over: Record<string, unknown> = {}): SleeperUserLeague {
  return {
    leagueId: "1180208371531350016",
    draftId: "1180208371531350017",
    name: "Made Up League",
    status: "pre_draft",
    teams: 12,
    ...over,
  } as unknown as SleeperUserLeague;
}

const only = (over: Record<string, unknown>) => nextDrafts([league(over)], NOW)[0];

describe("a league that can't be listed", () => {
  it.each(["", "abc", "12a", "-5", "1".repeat(26), 12345])("has the draft id %j", (draftId) => {
    expect(nextDrafts([league({ draftId })], NOW)).toEqual([]);
  });

  it("is listed with the longest draft id there is", () => {
    expect(nextDrafts([league({ draftId: "1".repeat(25) })], NOW)).toHaveLength(1);
  });
});

describe("a draft's date", () => {
  it.each([Number.NaN, Number.POSITIVE_INFINITY, "1820000000000", null])(
    "is no date when it is %j",
    (draftStart) => {
      const draft = only({ draftStart });
      expect(draft?.start).toBeNull();
      expect(draft?.due).toBeNull();
      expect(draft && draftWhen(draft, NOW, "UTC")).toBe("No date yet");
    },
  );

  it("is dropped at exactly a day past, and kept a moment before that", () => {
    expect(only({ draftStart: NOW - DAY })?.start).toBeNull();
    expect(only({ draftStart: NOW - DAY })?.due).toBe(NOW - DAY);
    expect(only({ draftStart: NOW - DAY + 1 })?.start).toBe(NOW - DAY + 1);
  });
});

describe("what is said about when", () => {
  const said = (start: number, timeZone: string): string => {
    const draft = only({ draftStart: start });
    return draft ? draftWhen(draft, NOW, timeZone) : "not listed";
  };
  // Intl may put a narrow no-break space before AM and PM.
  const plain = (words: string): string => words.replaceAll("\u202f", " ");

  it("uses the reader's time zone", () => {
    expect(plain(said(NOW + HOUR, "UTC"))).toBe("Today, 1:00 PM");
    // Fourteen hours ahead it is already Tuesday, three in the morning.
    expect(plain(said(NOW + HOUR, "Pacific/Kiritimati"))).toBe("Today, 3:00 AM");
    expect(plain(said(NOW + HOUR, "Pacific/Pago_Pago"))).toBe("Today, 2:00 AM");
  });

  it("says Today only for the same day in that zone", () => {
    expect(plain(said(NOW + DAY, "UTC"))).toBe("Tue, Sep 7, 12:00 PM");
    expect(plain(said(NOW + 11 * HOUR, "UTC"))).toBe("Today, 11:00 PM");
    expect(plain(said(NOW + 12 * HOUR, "UTC"))).toBe("Tue, Sep 7, 12:00 AM");
    // The same weekday and date a year on is not today either.
    expect(plain(said(Date.UTC(2028, 8, 6, 12), "UTC"))).toBe("Wed, Sep 6, 12:00 PM");
  });
});
