import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { draftWords } from "../src/league/draft-date";
import { readState } from "../src/league/draft-state";
import { DraftSoon } from "../src/league/DraftSoon";

afterEach(cleanup);

describe("when the draft is, in words", () => {
  const CHICAGO = "America/Chicago";
  const SYDNEY = "Australia/Sydney";
  const START = Date.parse("2027-05-13T00:00:00Z"); // 7 PM on the 12th in Chicago
  const words = (now: string, zone = CHICAGO, draft = {}) =>
    draftWords({ id: "9", start: START, onNow: false, ...draft }, Date.parse(now), zone);

  it("gives the reader's own day and hour, and counts the reader's own days", () => {
    expect(words("2027-05-03T17:00:00Z")).toEqual({
      title: "Your draft is Wednesday, May 12 at 7:00 PM",
      line: "In 9 days.",
      today: false,
    });
    expect(words("2027-05-03T17:00:00Z", SYDNEY)).toMatchObject({
      title: "Your draft is Thursday, May 13 at 10:00 AM",
      line: "In 9 days.",
    });
    // 11:30 PM the night before is tomorrow, though it is under a day off.
    expect(words("2027-05-12T04:30:00Z").line).toBe("Tomorrow.");
    // Across the clock change of 14 March 2027.
    const march = { start: Date.parse("2027-03-20T00:00:00Z") };
    expect(words("2027-03-10T17:00:00Z", CHICAGO, march).line).toBe("In 9 days.");
  });

  it("is today from midnight, and late once the hour has passed", () => {
    expect(words("2027-05-12T05:10:00Z")).toEqual({
      title: "Your draft is today at 7:00 PM",
      line: "",
      today: true,
    });
    expect(words("2027-05-13T01:00:00Z")).toEqual({
      title: "Your draft was set for today at 7:00 PM",
      line: "It hasn't started yet.",
      today: true,
    });
    expect(words("2027-05-13T14:00:00Z").title).toBe("Your draft was set for yesterday at 7:00 PM");
  });

  it("has no date when none is set, or when it went by without a draft", () => {
    const none = { title: null, line: "Your draft has no date yet.", today: false };
    expect(words("2027-05-03T17:00:00Z", CHICAGO, { start: null })).toEqual(none);
    expect(words("2027-05-15T17:00:00Z")).toEqual(none);
  });

  it("is on now whatever its date said", () => {
    expect(words("2027-05-15T17:00:00Z", CHICAGO, { start: null, onNow: true })).toEqual({
      title: "Your draft is on now",
      line: "",
      today: true,
    });
  });
});

describe("a draft still to come in a league that keeps its tabs", () => {
  const dynasty = {
    status: "pre_draft",
    draftId: "9001",
    hasPlayers: true,
    draftStatus: "pre_draft",
  };
  const NOW = Date.parse("2027-05-20T12:00:00Z");

  it("is read with its date, and only when teams have players", () => {
    expect(readState({ ...dynasty, draftStart: NOW })?.coming).toEqual({
      id: "9001",
      start: NOW,
      onNow: false,
    });
    expect(readState({ ...dynasty, status: "drafting" })?.coming?.onNow).toBe(true);
    expect(readState({ ...dynasty, hasPlayers: false })?.coming).toBeUndefined();
    expect(readState({ ...dynasty, status: "in_season" })?.coming).toBeUndefined();
  });

  it("goes by the draft's own state, and says nothing of one that wasn't read", () => {
    expect(readState({ ...dynasty, draftStatus: "drafting" })?.coming?.onNow).toBe(true);
    expect(readState({ ...dynasty, draftStatus: "paused" })?.coming?.onNow).toBe(true);
    expect(readState({ ...dynasty, draftStatus: "complete" })?.coming).toBeUndefined();
    expect(readState({ ...dynasty, draftStatus: null })?.coming).toBeUndefined();
  });

  it("offers to follow it only on its day", () => {
    render(
      <DraftSoon draft={{ id: "9001", start: NOW + 9 * 86_400_000, onNow: false }} now={NOW} />,
    );
    screen.getByText("In 9 days.");
    expect(screen.queryByRole("link")).toBeNull();
    cleanup();
    render(<DraftSoon draft={{ id: "9001", start: null, onNow: true }} now={NOW} />);
    expect(screen.getByRole("link", { name: "Follow the draft" }).getAttribute("href")).toBe(
      "/app/?draft=9001",
    );
  });
});
