/** What a person pasted into a league or draft box, and the reason a league couldn't be read. */
import { describe, expect, it } from "vitest";

import { loadSleeperLeague, loadSleeperState, wasRead } from "../src/league/draft-state";
import { LOST_REQUEST, TOO_MANY, type LeagueFetch } from "../src/league/load";
import { SERVER_OFF } from "../src/core/host-answer";
import { noLeaguesYet, otherPlatform, whatWasPasted } from "../src/league/pasted";

const LEAGUE = "1180208371531350016";

describe("what was pasted", () => {
  it.each([
    [`https://sleeper.com/leagues/${LEAGUE}/team`, "sleeper-league"],
    [`sleeper.com/leagues/${LEAGUE}`, "sleeper-league"],
    ["https://sleeper.com/draft/nfl/9001", "sleeper-draft"],
    [LEAGUE, "number"],
    ["9001", "number"],
    ["12", "number"],
    ["https://fantasy.espn.com/football/league?leagueId=123", "espn"],
    ["fantasy.espn.com/football/team?leagueId=1", "espn"],
    ["https://football.fantasysports.yahoo.com/f1/12345", "yahoo"],
    ["me_user", "username"],
    ["Caleb123", "username"],
    ["@Caleb123", "username"],
    ["", "other"],
    ["two words", "other"],
    ["../..", "other"],
    ["https://example.com/leagues/1", "other"],
    ["https://notespn.com/x", "other"],
    ["https://espn.com.evil.example/x", "other"],
  ])("names %s as %s", (text, kind) => {
    expect(whatWasPasted(text)).toBe(kind);
  });

  it("has words, and a page of this site, for another platform only", () => {
    expect(otherPlatform("espn")?.message).toContain("ESPN works through our Chrome extension");
    expect(otherPlatform("espn")?.link?.href).toBe("/app/extension/");
    expect(otherPlatform("yahoo")?.message).toBe(
      "Handcuff works with Sleeper and ESPN, not Yahoo.",
    );
    expect(otherPlatform("yahoo")?.link).toBeUndefined();
    expect(otherPlatform("username")).toBeNull();
  });

  const RENEWED =
    "me_user has no leagues for this season yet. A league shows up here once its commissioner renews it on Sleeper.";
  const JOINED =
    "me_user has no leagues for this season yet. Try a practice draft, or come back when you've joined one.";

  it.each([
    ["January", "2027-01-15T12:00:00", RENEWED, []],
    ["May", "2027-05-15T12:00:00", RENEWED, ["/app/board/"]],
    ["late August", "2027-08-31T12:00:00", RENEWED, ["/app/board/"]],
    ["October", "2027-10-15T12:00:00", JOINED, []],
  ])("says in %s why a username that was found has no league", (_, day, message, early) => {
    const words = noLeaguesYet("  me_user ", new Date(day).getTime());
    expect(words.message).toBe(message);
    expect(words.links.map((link) => link.href)).toEqual(["/app/practice/", ...early]);
  });
});

const answering =
  (status: number, body: unknown = {}): LeagueFetch =>
  () =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });
const base = "https://draft.example";
const READ = { status: "pre_draft", draftId: "55" };

describe("why a league couldn't be read", () => {
  it("tells signed out (401, 403), too many tries (429), and the server off or lost apart", async () => {
    for (const status of [401, 403]) {
      expect(await loadSleeperLeague(answering(status), base, "", LEAGUE)).toMatchObject({
        problem: "signin",
      });
    }
    expect(await loadSleeperLeague(answering(429), base, "k", LEAGUE)).toEqual({
      problem: "busy",
      message: TOO_MANY,
    });
    const lost: LeagueFetch = () => Promise.reject(new Error("offline"));
    expect(await loadSleeperLeague(lost, base, "k", LEAGUE)).toEqual({
      problem: "offline",
      message: LOST_REQUEST,
    });
    const off: LeagueFetch = () =>
      Promise.resolve({
        status: 503,
        json: () => Promise.resolve({ status: "error", message: "Application not found" }),
      });
    const gone = await loadSleeperLeague(off, base, "k", LEAGUE);
    expect(gone).toMatchObject({ problem: "offline" });
    expect((gone as { message: string }).message).toBe(SERVER_OFF);
  });

  it("leaves any other failure as 'can't be read', and a read as a read", async () => {
    expect(await loadSleeperLeague(answering(404), base, "k", LEAGUE)).toBeNull();
    expect(await loadSleeperLeague(answering(500), base, "k", LEAGUE)).toBeNull();
    const got = await loadSleeperLeague(answering(200, READ), base, "k", LEAGUE);
    expect(wasRead(got)).toBe(true);
  });

  it("keeps the League tabs as before: a problem is just 'can't be read' for them", async () => {
    for (const status of [401, 429, 404]) {
      expect(await loadSleeperState(answering(status), base, "k", LEAGUE)).toBeNull();
    }
    expect(await loadSleeperState(answering(200, READ), base, "k", LEAGUE)).not.toBeNull();
  });
});
