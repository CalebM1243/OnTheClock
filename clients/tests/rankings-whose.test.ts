/** Who has each ranked player in the chosen league (issue #2196). */
import { describe, expect, it } from "vitest";

import { loadWhose } from "../src/rankings/whose";

const teams = [
  {
    teamId: "1",
    mine: true,
    label: "Mine",
    players: [{ playerId: "1", name: "A. Jay Lee", position: "WR" }],
  },
  {
    teamId: "2",
    mine: false,
    label: "Them",
    players: [{ playerId: "2", name: "Bo Day", position: "RB" }],
  },
];

function store(platform: "sleeper" | "espn") {
  const saved: Record<string, string> =
    platform === "sleeper"
      ? { "ontheclock.league.v1": JSON.stringify({ leagueId: "1234567", username: "me" }) }
      : { "ontheclock.league.platform.v1": "espn", "ontheclock.league.espn.v1": "77" };
  return {
    getItem: (k: string) => saved[k] ?? null,
    setItem: () => undefined,
    removeItem: () => undefined,
  };
}

const answer = () =>
  Promise.resolve({
    status: 200,
    json: () => Promise.resolve({ week: 4, weeksCounted: 14, teams }),
  });

describe("whose a player is", () => {
  it("matches Sleeper's players by number", async () => {
    const whose = await loadWhose(store("sleeper"), answer, "https://x.test", "key");
    expect(whose?.({ playerId: "1", name: "x", position: "WR" })).toBe("yours");
    expect(whose?.({ playerId: "2", name: "x", position: "RB" })).toBeNull();
    expect(whose?.({ playerId: "3", name: "x", position: "RB" })).toBe("free");
  });

  it("matches ESPN's players by name and position", async () => {
    const whose = await loadWhose(store("espn"), answer, "https://x.test", "key");
    expect(whose?.({ playerId: "9", name: "A Jay Lee", position: "WR", team: "KC" })).toBe("yours");
    expect(whose?.({ playerId: "9", name: "Bo Day", position: "RB" })).toBeNull();
    const other = { playerId: "9", name: "Bo Day", position: "WR" };
    expect(whose?.({ ...other, team: "KC" })).toBe("free");
    expect(whose?.(other)).toBeNull();
  });

  it("knows ESPN's defenses by club, and drops Jr. and the like from names", async () => {
    const on = (name: string, position: string, team: string) => ({
      playerId: name,
      name,
      position,
      team,
    });
    const league = {
      week: 4,
      weeksCounted: 14,
      teams: [
        {
          teamId: "1",
          mine: true,
          label: "Mine",
          players: [on("ARI D/ST", "DEF", "ARI"), on("Kenneth Walker", "RB", "SEA")],
        },
        {
          teamId: "2",
          mine: false,
          label: "Them",
          players: [
            on("BAL D/ST", "DEF", "BAL"),
            on("Mike Williams", "WR", "NYJ"),
            on("Mike Williams", "WR", "LAC"),
          ],
        },
      ],
    };
    const answers = () => Promise.resolve({ status: 200, json: () => Promise.resolve(league) });
    const whose = await loadWhose(store("espn"), answers, "https://x.test", "key");
    const ask = (name: string, position: string, team: string) => whose?.(on(name, position, team));
    expect(ask("ARI Defense", "DEF", "ARI")).toBe("yours");
    expect(ask("BAL Defense", "DEF", "BAL")).toBeNull();
    expect(ask("KC Defense", "DEF", "KC")).toBe("free");
    expect(ask("Kenneth Walker III", "RB", "SEA")).toBe("yours");
    // Two of one name, and a namesake on another club: not sure enough for any mark.
    expect(ask("Mike Williams", "WR", "NYJ")).toBeNull();
    expect(ask("Mike Williams", "WR", "PIT")).toBeNull();
    expect(ask("Kenneth Walker", "RB", "CHI")).toBeNull();
  });

  it("marks nobody when the league can't be read or none is chosen", async () => {
    const down = () => Promise.resolve({ status: 500, json: () => Promise.resolve({}) });
    expect(await loadWhose(store("sleeper"), down, "https://x.test", "key")).toBeNull();
    const none = { getItem: () => null, setItem: () => undefined, removeItem: () => undefined };
    expect(await loadWhose(none, answer, "https://x.test", "key")).toBeNull();
  });
});
