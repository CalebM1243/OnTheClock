/** Byes in the draft panel (issue #2110): the line under the lineup, the list read once as a
 * draft opens on the website, and nothing without it. */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { byeOf, loadByes, mostOff, type ByeList } from "../src/core/byes";
import type { MyTeamView } from "../src/core/view";
import { DraftPlayers } from "../src/player/draft-players";
import { ByesContext, Roster } from "../src/ui/MyTeam";

afterEach(cleanup);

const LIST: ByeList = { season: "2027", byes: { KC: 9, BUF: 7, DAL: 9, SF: 9 } };

describe("the week with the most players off", () => {
  it("says nothing for a small team or when no week has more than two", () => {
    expect(mostOff([9, 9, 9, 9, 9])).toBeNull();
    expect(mostOff([9, 9, 7, 7, 5, null])).toBeNull();
    expect(mostOff([null, null, null, null, null, null])).toBeNull();
  });

  it("names one week, and the earlier of two alike", () => {
    expect(mostOff([9, 9, 9, 7, 5, 4])).toEqual({ week: 9, count: 3 });
    expect(mostOff([9, 9, 9, 7, 7, 7])).toEqual({ week: 7, count: 3 });
  });
});

describe("a club's bye", () => {
  it("is shown only for the list's season and a club in it", () => {
    expect(byeOf(LIST, "2027", "KC")).toBe(9);
    expect(byeOf(LIST, "2026", "KC")).toBeNull();
    expect(byeOf(LIST, "2027", "XXX")).toBeNull();
    expect(byeOf(LIST, "2027", null)).toBeNull();
    expect(byeOf(null, "2027", "KC")).toBeNull();
  });
});

const ask = (status: number, body: unknown) =>
  loadByes(
    () => Promise.resolve({ status, json: () => Promise.resolve(body) } as never),
    "https://s",
    "t",
  );

describe("reading the list", () => {
  it("takes a list and nothing else", async () => {
    await expect(ask(200, LIST)).resolves.toEqual(LIST);
    await expect(ask(200, { season: null, byes: {} })).resolves.toBeNull();
    await expect(ask(200, { season: "2027", byes: { KC: "9" } })).resolves.toBeNull();
    await expect(ask(503, {})).resolves.toBeNull();
    await expect(
      loadByes(() => Promise.reject(new Error("offline")), "https://s", "t"),
    ).resolves.toBeNull();
  });
});

const rows = ["KC", "DAL", "SF", "BUF", "KC", null].map((nflTeam, i) => ({
  slot: "bench",
  name: `Player ${i}`,
  position: "WR" as const,
  pick: `${i + 1}.01`,
  playerId: `sleeper:${i}`,
  nflTeam,
}));
const team = (over: Partial<MyTeamView> = {}): MyTeamView => ({
  season: "2027",
  slot: 1,
  name: "Me",
  roster: [],
  needs: [],
  finished: false,
  bestBall: false,
  rookie: false,
  sheet: { summary: "My team: 6 of 15", rows, bench: [], benchOpen: 0, byPosition: true },
  ...over,
});

const sheet = (me: MyTeamView, list: ByeList | null, clubs = false) =>
  render(
    <ByesContext.Provider value={list}>
      <Roster me={me} picker={null} clubs={clubs} />
    </ByesContext.Provider>,
  ).container.textContent;

describe("the team", () => {
  it.each([false, true])("says each bye and the worst week (clubs: %s)", (clubs) => {
    const text = sheet(team(), LIST, clubs);
    expect(text).toContain("Bye 7");
    expect(text).toContain("bye week 9");
    expect(text).toContain("Most off at once: week 9, 4 of your players");
  });

  it("says nothing without a list, for another season or in a rookie draft", () => {
    expect(sheet(team(), null)).not.toContain("Bye");
    expect(sheet(team({ season: "2026" }), LIST)).not.toContain("Bye");
    expect(sheet(team({ rookie: true }), LIST)).not.toContain("Bye");
  });
});

describe("a draft on the website", () => {
  const draft = (fetch: () => Promise<unknown>) =>
    render(
      <DraftPlayers place="rail" byes={{ serverUrl: "https://s", token: "t", fetch }}>
        <Roster me={team()} picker={null} />
      </DraftPlayers>,
    );

  it("asks once and fills the byes in when the answer comes", async () => {
    let answer: (value: unknown) => void = () => undefined;
    const fetch = vi.fn(() => new Promise((resolve) => (answer = resolve)));
    draft(fetch);
    // A slow answer holds nothing back.
    expect(screen.getByText("Player 0")).toBeTruthy();
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(1));
    answer({ status: 200, json: () => Promise.resolve(LIST) });
    await screen.findByText(/Most off at once/);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("the team's second line", () => {
  const lineup = (nflTeam: string | null, slot: string) =>
    team({
      sheet: {
        summary: "",
        rows: [{ ...rows[0]!, name: "Amon-Ra St. Brown", slot, nflTeam }],
        bench: [],
        benchOpen: 0,
        byPosition: false,
      },
    });
  const under = (me: MyTeamView, list: ByeList | null) => {
    sheet(me, list);
    return document.querySelector(".otc-sheet-club")?.textContent;
  };

  it("holds the bye, with the position where the slot doesn't say it, and no hanging dot", () => {
    expect(under(lineup("KC", "WR"), LIST)).toBe("Bye 9bye week 9");
    cleanup();
    expect(under(lineup("KC", "FLEX"), LIST)).toBe("WR · Bye 9bye week 9");
  });

  it("is kept for a player with neither, and not made without a list", () => {
    expect(under(lineup(null, "WR"), LIST)).toBe("\u00a0");
    cleanup();
    expect(under(lineup("KC", "WR"), null)).toBeUndefined();
  });
});
