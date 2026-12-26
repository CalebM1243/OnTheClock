// A Yahoo league kept with the account (#1395), and carried to a tapped alert and an
// iPhone's home-screen app. Made-up league number.
import { describe, expect, it } from "vitest";

import { deviceLeague, readAccountLeague } from "../src/league/account-league";
import { chooseLinked } from "../src/league/deep-link";
import { carried, linkText } from "../src/league/iphone-carry";
import { loadPlatform, loadYahooChoice, savePlatform, saveYahooChoice } from "../src/league/load";

const ID = "461000006288";

function store(): { getItem(key: string): string | null; setItem(key: string, v: string): void } {
  const kept = new Map<string, string>();
  return { getItem: (key) => kept.get(key) ?? null, setItem: (key, v) => void kept.set(key, v) };
}

const answers = (body: unknown) => () =>
  Promise.resolve({ status: 200, json: () => Promise.resolve(body) } as Response);

describe("a Yahoo league and the account", () => {
  it("is what a device on Yahoo sends: the number, no username, no name", () => {
    const device = store();
    savePlatform(device, "yahoo");
    expect(deviceLeague(device)).toBeNull();
    saveYahooChoice(device, { leagueId: ID, name: "Made Up" });
    expect(deviceLeague(device)).toEqual({ platform: "yahoo", leagueId: ID, username: null });
  });

  it("is read back from the account", async () => {
    const theirs = { platform: "yahoo", leagueId: ID, username: null };
    await expect(readAccountLeague(answers(theirs), "")).resolves.toEqual(theirs);
  });

  it("is refused with a wrong number", async () => {
    const theirs = { platform: "yahoo", leagueId: "12", username: null };
    await expect(readAccountLeague(answers(theirs), "")).resolves.toBeNull();
  });

  it("a site this page doesn't know is left alone, not written over", async () => {
    const theirs = { platform: "newsite", leagueId: ID, username: null };
    await expect(readAccountLeague(answers(theirs), "")).resolves.toBeUndefined();
  });

  it("travels as a link, and choosing it keeps a known name", () => {
    const text = linkText("yahoo", ID, null) ?? "";
    expect(text).toBe(`lineup/yahoo/${ID}`);
    const link = carried(text);
    expect(link).not.toBeNull();
    const device = store();
    saveYahooChoice(device, { leagueId: ID, name: "Made Up" });
    if (link !== null) chooseLinked(device, link);
    expect(loadPlatform(device)).toBe("yahoo");
    expect(loadYahooChoice(device)?.name).toBe("Made Up");
    expect(carried("lineup/yahoo/abc")).toBeNull();
  });
});
