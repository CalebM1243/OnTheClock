import { afterEach, describe, expect, it } from "vitest";

import { dayAndTime } from "../src/league/move-row";

const ZONE = process.env.TZ;
afterEach(() => {
  if (ZONE === undefined) delete process.env.TZ;
  else process.env.TZ = ZONE;
});

// Sunday 12 Sep 2027, noon Eastern.
const KICKOFF = "2027-09-12T16:00:00Z";
const days = (n: number) => Date.parse(KICKOFF) - n * 24 * 60 * 60 * 1000;

describe("a deadline far ahead names its date", () => {
  it("keeps the weekday alone up to 6 days ahead", () => {
    process.env.TZ = "America/New_York";
    expect(dayAndTime(KICKOFF, days(5))).toBe("Sun 12:00 PM");
    expect(dayAndTime(KICKOFF, days(6))).toBe("Sun 12:00 PM");
    expect(dayAndTime(KICKOFF)).toBe("Sun 12:00 PM");
  });

  it("adds the date past 6 days: 7 and 14 days ahead", () => {
    process.env.TZ = "America/New_York";
    expect(dayAndTime(KICKOFF, days(7))).toBe("Sun, Sep 12, 12:00 PM");
    expect(dayAndTime(KICKOFF, days(14))).toBe("Sun, Sep 12, 12:00 PM");
  });

  it("works across a month's end", () => {
    process.env.TZ = "America/New_York";
    // Thursday 30 Sep 2027 kickoff seen on 22 Sep: 8 days ahead.
    const kick = "2027-10-01T00:20:00Z";
    expect(dayAndTime(kick, Date.parse(kick) - 8 * 86_400_000)).toBe("Thu, Sep 30, 8:20 PM");
  });

  it("uses the reader's zone for the date as well as the time", () => {
    process.env.TZ = "Pacific/Auckland"; // 13 hours ahead of Eastern: already Monday 13 Sep
    expect(dayAndTime(KICKOFF, days(10))).toBe("Mon, Sep 13, 4:00 AM");
    expect(dayAndTime(KICKOFF, days(2))).toBe("Mon 4:00 AM");
  });

  it("is blank for an unreadable time", () => {
    expect(dayAndTime("soon", 0)).toBe("");
  });
});
