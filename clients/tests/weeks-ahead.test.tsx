import { PlayerOpener } from "../src/player/Tap";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { AheadWeek, WeeksAheadAnswer } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { MORE_GROUPS, moreGroups } from "../src/league/tabs";
import { BYES_UNKNOWN, USUAL_GAME, WeeksView, weeksTab } from "../src/league/WeeksAhead";
import { WHY_WEEKS_AHEAD } from "../src/site/why-differ";
import { openTags, weeksSentence } from "../src/league/weeks-ahead-words";

afterEach(cleanup);

const player = (name: string, position: string) => ({
  playerId: name,
  name,
  position,
  team: "KC",
  injury: null,
  perGame: 10,
  projected: 10,
  averaged: false,
  counted: null,
  statusChanged: false,
  unmarked: false,
  updatedAt: null,
});

const week = (n: number, over: Partial<AheadWeek> = {}): AheadWeek => ({
  week: n,
  points: 100,
  byes: [],
  open: [],
  lineup: [{ slot: "QB", points: 18.4, player: player("Quinn Alpha", "QB") }],
  ...over,
});

const thin = week(9, {
  points: 80,
  open: ["TE"],
  byes: [player("Tom End", "TE"), player("Ann Two", "RB"), player("Sam Wide", "WR")],
});

const answer = (weeks: AheadWeek[], over: Partial<WeeksAheadAnswer> = {}): WeeksAheadAnswer => ({
  week: 8,
  weeks,
  byesKnown: true,
  out: null,
  projectionsAt: null,
  ...over,
});

describe("the sentence", () => {
  it("names the thin week, what is missing and who is on a bye", () => {
    expect(weeksSentence([week(10), thin], true)).toBe(
      "Week 9 is your thin week: no tight end, and 3 players on a bye.",
    );
    expect(weeksSentence([week(9, { open: ["RB", "RB", "FLEX"] })], true)).toBe(
      "Week 9 is your thin week: 2 RB spots empty and nobody for the flex.",
    );
  });

  it("does not let a kicker or defense make a week thin", () => {
    expect(weeksSentence([week(9, { open: ["K", "DEF"] }), week(10)], true)).toBe(
      "Only a kicker or defense spot opens up in the 2 weeks left.",
    );
  });

  it("says when nothing is open, for one week and for several", () => {
    expect(
      weeksSentence(
        [1, 2, 3, 4, 5, 6].map((n) => week(n)),
        true,
      ),
    ).toBe("No open spots in the 6 weeks left.");
    expect(weeksSentence([week(17)], true)).toBe("No open spots in the week left.");
  });

  it("picks the week with most spots open, then the fewest points", () => {
    const two = week(12, { open: ["QB", "TE"] });
    expect(weeksSentence([thin, two], true)).toContain("Week 12");
    expect(weeksSentence([week(11, { open: ["TE"] }), thin], true)).toContain("Week 9");
  });

  it("tags an open spot in words", () => {
    expect(openTags(["TE", "SUPER_FLEX", "RB", "RB"])).toEqual([
      "TE open",
      "SFLX open",
      "2 RB open",
    ]);
  });
});

describe("the rows", () => {
  it("shows each week with its bye players, tag and points, and opens its lineup", () => {
    let went = 0;
    const { container } = render(
      <WeeksView ahead={answer([thin, week(10)])} toWaivers={() => (went += 1)} />,
    );
    const rows = container.querySelectorAll(".otl-wk-list > li");
    expect(rows).toHaveLength(2);
    const [first, second] = [...rows] as [HTMLElement, HTMLElement];
    expect(first.textContent).toContain("Week 9");
    expect(first.textContent).toContain("TE open");
    expect(first.textContent).toContain("80.0");
    expect(first.textContent).toContain("On a bye: Tom End, Ann Two, Sam Wide.");
    const lineup = within(first).getByRole("list", { name: "Week 9 best lineup", hidden: true });
    expect(lineup.textContent).toContain("Quinn Alpha");
    expect(screen.getByText(`${USUAL_GAME} ${WHY_WEEKS_AHEAD}`)).toBeTruthy();
    fireEvent.click(within(first).getByRole("button", { name: /Look on Waivers/ }));
    expect(went).toBe(1);
    expect(within(second).queryByRole("button", { name: /Waivers/ })).toBeNull();
  });

  it("offers no way to Waivers where there are no pickups", () => {
    render(<WeeksView ahead={answer([thin])} toWaivers={undefined} />);
    expect(screen.queryByRole("button", { name: /Waivers/ })).toBeNull();
  });

  it("says byes aren't known rather than none", () => {
    render(<WeeksView ahead={answer([week(9)], { byesKnown: false })} toWaivers={undefined} />);
    expect(screen.getByText(BYES_UNKNOWN)).toBeTruthy();
  });

  it("has an empty state with nothing left, and for a team that is out", () => {
    render(<WeeksView ahead={answer([])} toWaivers={undefined} />);
    expect(screen.getByRole("heading", { name: "No weeks to plan" })).toBeTruthy();
    cleanup();
    render(<WeeksView ahead={answer([], { out: "You're out." })} toWaivers={undefined} />);
    expect(screen.getByText("You're out.")).toBeTruthy();
  });
});

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

describe("the page", () => {
  it("asks for the league, and Try again asks a second time after a lost answer", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: "1180208371531350016", username: "me", name: "L" });
    const asked: string[] = [];
    const fetch: LeagueFetch = (url) => {
      asked.push(url);
      return asked.length === 1
        ? Promise.reject(new Error("offline"))
        : Promise.resolve({ status: 200, json: () => Promise.resolve(answer([week(9)])) });
    };
    const Panel = () =>
      weeksTab.panel({
        serverUrl: "https://x.test",
        storage: store,
        fetch,
        now: () => 0,
        token: "league-token-0123456789",
        onKey: () => undefined,
        platform: "sleeper",
      });
    render(<Panel />);
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await screen.findByText("No open spots in the week left.");
    expect(asked).toHaveLength(2);
    expect(asked[0]).toContain("/sleeper/leagues/1180208371531350016/weeks-ahead?user=me");
  });
});

describe("the row under More", () => {
  const ids = (play: Parameters<typeof moreGroups>[0]) =>
    moreGroups(play).flatMap((group) => group.items.map((item) => item.page));

  it("stands second in The race, and stays in best ball and guillotine leagues", () => {
    const race = MORE_GROUPS.find((group) => group.title === "The race");
    expect(race?.items.map((item) => item.page).slice(0, 2)).toEqual(["standings", "weeks"]);
    for (const play of ["usual", "best", "settled", "guillotine"] as const) {
      expect(ids(play)).toContain("weeks");
    }
  });
});

describe("players on a bye", () => {
  it("open from their picture and their name, outside the week's summary", () => {
    const { container } = render(
      <PlayerOpener platform="sleeper">
        <WeeksView ahead={answer([thin])} toWaivers={undefined} />
      </PlayerOpener>,
    );
    const faces = [...container.querySelectorAll<HTMLElement>(".otl-wk-faces button")];
    expect(faces.map((face) => face.getAttribute("aria-label"))).toEqual([
      "Tom End, player details",
      "Ann Two, player details",
      "Sam Wide, player details",
    ]);
    expect(faces.every((face) => face.closest("summary") === null)).toBe(true);
    expect(container.querySelectorAll(".otl-note .ot-tapname")).toHaveLength(3);
  });
});

describe("a name in a week's lineup", () => {
  it("opens him, and is plain text without an id", () => {
    const none = week(9, {
      lineup: [{ slot: "QB", points: 1, player: { ...player("No Id", "QB"), playerId: "" } }],
    });
    const { container } = render(
      <PlayerOpener platform="sleeper">
        <WeeksView ahead={answer([week(10), none])} toWaivers={undefined} />
      </PlayerOpener>,
    );
    const names = [...container.querySelectorAll(".otl-wk-who .ot-tapname")];
    expect(names.map((name) => name.textContent)).toEqual(["Quinn Alpha"]);
    expect(container.textContent).toContain("No Id");
  });
});
