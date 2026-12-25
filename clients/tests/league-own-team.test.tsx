import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { mineQuery, usernameFor, saveChoice } from "../src/league/load";
import { markMine, ownName, teamLabel, teamLabelFor } from "../src/league/names";
import { TeamDisc } from "../src/site/TeamDisc";

class Store {
  private readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

afterEach(cleanup);

describe("your own team (#1316)", () => {
  it("is You in a matchup when it has no name of its own", () => {
    expect(ownName("Team 3")).toBe("You");
    expect(ownName("Team 3 Amigos")).toBe("Team 3 Amigos");
    expect(ownName("Little Lambs")).toBe("Little Lambs");
  });

  it("is marked in the names, once", () => {
    const names = markMine({ "3": "Little Lambs" }, 3);
    expect(teamLabel(names, 3)).toBe("Little Lambs (you)");
    expect(teamLabelFor(names, 3, 3)).toBe("Little Lambs (you)");
    expect(teamLabel(markMine(undefined, 2), 2)).toBe("Team 2 (you)");
    expect(markMine(undefined, null)).toBeUndefined();
  });

  it("wears the ring and keeps its own letters", () => {
    const { container } = render(<TeamDisc team={1} name="Little Lambs (you)" />);
    const disc = container.querySelector(".ots-team");
    expect(disc?.getAttribute("data-mine")).toBe("");
    expect(disc?.getAttribute("data-letters")).toBe("LL");
    expect(screen.queryByText("you")).toBeNull();
  });

  it("is asked for only with a Sleeper username for this league", () => {
    const store = new Store();
    saveChoice(store, { leagueId: "1180208371531350016", username: "me" });
    expect(usernameFor(store, "1180208371531350016")).toBe("me");
    expect(usernameFor(store, "1290208371531350017")).toBeUndefined();
    expect(mineQuery("sleeper", "me")).toBe("?user=me");
    expect(mineQuery("espn", "me")).toBe("");
    expect(mineQuery("sleeper", undefined)).toBe("");
  });
});
