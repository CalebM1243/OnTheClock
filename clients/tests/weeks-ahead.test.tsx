import { PlayerOpener } from "../src/player/Tap";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AheadWeek, WeeksAheadAnswer } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { saveChoice, type LeagueFetch } from "../src/league/load";
import { MORE_GROUPS, moreGroups } from "../src/league/tabs";
import { BYES_UNKNOWN, USUAL_GAME, WeeksView, weeksTab } from "../src/league/WeeksAhead";
import { WHY_WEEKS_AHEAD } from "../src/site/why-differ";
import {
  openTags,
  playoffFrom,
  underUsual,
  usualWeek,
  weeksSentence,
  weekSunday,
} from "../src/league/weeks-ahead-words";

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

/** 16 November 2026, a Monday in week 10. */
const NOW = Date.UTC(2026, 10, 16, 18);

const view = (ahead: WeeksAheadAnswer, playoffStart: number | null = null) => (
  <WeeksView ahead={ahead} now={NOW} playoffStart={playoffStart} toWaivers={undefined} />
);

const tiles = (container: Element) => [...container.querySelectorAll<HTMLElement>(".otl-wk-tile")];

describe("the sentence", () => {
  it("names the thinnest week, who is missing and what is empty", () => {
    expect(weeksSentence([week(10), thin], true)).toBe(
      "Week 9 is your thinnest: three on a bye, no tight end.",
    );
    expect(weeksSentence([week(9, { open: ["RB", "RB", "DEF"] }), week(10)], true)).toBe(
      "Week 9 is your thinnest: two RB spots empty, no defense.",
    );
    const six = week(11, { byes: "abcdef".split("").map((n) => player(n, "WR")) });
    expect(weeksSentence([week(10), six], true)).toBe("Week 11 is your thinnest: six on a bye.");
  });

  it("puts a spot nobody streams before an open kicker, then more missing, then points", () => {
    const kicker = week(8, { open: ["K"], points: 10 });
    expect(weeksSentence([kicker, thin], true)).toContain("Week 9");
    const two = week(12, { open: ["QB", "TE"] });
    expect(weeksSentence([thin, two], true)).toContain("Week 12");
    const fewer = week(11, { byes: thin.byes, open: ["TE"], points: 70 });
    expect(weeksSentence([thin, fewer], true)).toContain("Week 11");
  });

  it("names both of two equally thin weeks", () => {
    const also = { ...thin, week: 12 };
    expect(weeksSentence([thin, week(10), also], true)).toBe(
      "Weeks 9 and 12 are your thinnest: three on a bye, no tight end in each.",
    );
    expect(weeksSentence([thin, { ...also, open: ["QB"] }], true)).toBe(
      "Weeks 9 and 12 are your thinnest, equally short.",
    );
  });

  it("says one week left, and nothing missing", () => {
    expect(weeksSentence([week(17, { byes: [player("A", "RB")] })], true)).toBe(
      "Week 17 is the only week left: one on a bye.",
    );
    expect(weeksSentence([week(17)], true)).toBe(
      "Nobody is on a bye and no spot is open in the week left.",
    );
    expect(weeksSentence([week(16), week(17)], false)).toBe("No open spots in the 2 weeks left.");
  });

  it("tags an open spot in words", () => {
    expect(openTags(["TE", "SUPER_FLEX", "RB", "RB"])).toEqual([
      "TE open",
      "SFLX open",
      "2 RB open",
    ]);
  });
});

describe("a usual week", () => {
  const weeks = (...points: number[]) => points.map((n, i) => week(i + 1, { points: n }));

  it("is the middle value, and needs three weeks", () => {
    expect(usualWeek(weeks(90, 100, 107))).toBe(100);
    expect(usualWeek(weeks(90, 100, 108, 120))).toBe(104);
    expect(usualWeek(weeks(90, 100))).toBeNull();
    expect(underUsual(10, null)).toBeNull();
  });

  it("is mentioned only from five points under", () => {
    expect(underUsual(95.1, 100)).toBeNull();
    expect(underUsual(95, 100)).toBe("5 under usual");
    expect(underUsual(92.4, 100)).toBe("8 under usual");
  });
});

describe("dates and playoffs", () => {
  it("gives each week's Sunday, the season being last year's in January", () => {
    expect(weekSunday(1, NOW)).toBe("Sep 13");
    expect(weekSunday(11, NOW)).toBe("Nov 22");
    expect(weekSunday(18, Date.UTC(2027, 0, 5))).toBe("Jan 10");
  });

  it("reads the first playoff week from either platform's rules", () => {
    const rules = (label: string, value: string) => ({
      bestBall: false,
      different: [],
      partial: false,
      readAt: null,
      dates: [],
      season: 2026,
      leagueName: null,
      groups: [{ title: "The season", closed: false, rows: [{ label, value }] }],
    });
    expect(playoffFrom(rules("Playoffs start", "Week 15"))).toBe(15);
    expect(playoffFrom(rules("Playoffs", "Weeks 14 to 17"))).toBe(14);
    expect(playoffFrom(rules("Playoffs", "None"))).toBeNull();
    expect(playoffFrom(rules("Playoff teams", "6"))).toBeNull();
  });
});

describe("the tiles", () => {
  const seven = answer([thin, ...[10, 11, 12, 13, 14, 15].map((n) => week(n))]);

  it("shows seven weeks with date, points, people and spots, the thinnest outlined", () => {
    let went = 0;
    const { container } = render(
      <WeeksView ahead={seven} now={NOW} toWaivers={() => (went += 1)} />,
    );
    const all = tiles(container);
    expect(all).toHaveLength(7);
    const [first, second] = all as [HTMLElement, HTMLElement];
    expect(first.textContent).toContain("Week 9 Nov 8");
    expect(first.textContent).toContain("80.0");
    expect(first.textContent).toContain("20 under usual");
    expect(first.textContent).toContain("On a bye");
    expect(first.textContent).toContain("Tom EndTE");
    expect(first.textContent).toContain("TE open");
    expect(first.className).toContain("otl-wk-thin");
    expect(second.className).not.toContain("otl-wk-thin");
    expect(second.textContent).not.toContain("under usual");
    fireEvent.click(within(first).getByRole("button", { name: /Look on Waivers/ }));
    expect(went).toBe(1);
    expect(screen.getByText(`${USUAL_GAME} ${WHY_WEEKS_AHEAD}`)).toBeTruthy();
  });

  it("opens one week's lineup under the tiles, and closes it on a second press", () => {
    const { container } = render(view(seven));
    const [first, second] = [...container.querySelectorAll<HTMLElement>(".otl-wk-press")] as [
      HTMLElement,
      HTMLElement,
    ];
    expect(screen.queryByRole("list", { name: /best lineup/ })).toBeNull();
    fireEvent.click(first);
    expect(first.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("list", { name: "Week 9 best lineup" }).textContent).toContain(
      "Quinn Alpha",
    );
    fireEvent.click(second);
    expect(screen.getAllByRole("list", { name: /best lineup/ })).toHaveLength(1);
    expect(screen.getByRole("list", { name: "Week 10 best lineup" })).toBeTruthy();
    expect(first.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(second);
    expect(screen.queryByRole("list", { name: /best lineup/ })).toBeNull();
  });

  it("folds quiet weeks into one line a run, apart from the playoffs", () => {
    const { container } = render(view(seven, 14));
    const runs = [...container.querySelectorAll<HTMLElement>(".otl-wk-run button")];
    expect(runs.map((run) => run.textContent)).toEqual([
      "Weeks 10 to 13: everybody plays",
      "Weeks 14 to 15: everybody playsPlayoffs",
    ]);
    const folded = () => container.querySelectorAll(".otl-wk-folded").length;
    expect(folded()).toBe(6);
    const [run] = runs as [HTMLElement, HTMLElement];
    fireEvent.click(run);
    expect(run.getAttribute("aria-expanded")).toBe("true");
    expect(folded()).toBe(2);
    fireEvent.click(run);
    expect(folded()).toBe(6);
  });

  it("marks playoff weeks only where the league says when they start", () => {
    const { container } = render(view(seven, 14));
    const marked = tiles(container).filter((tile) => tile.textContent.includes("Playoffs"));
    expect(marked).toHaveLength(2);
    cleanup();
    expect(render(view(seven)).container.textContent).not.toContain("Playoffs");
  });

  it("says nothing of a usual week with one week left, and folds it alone", () => {
    const { container } = render(view(answer([week(17)])));
    expect(container.textContent).not.toContain("under usual");
    expect(container.querySelector(".otl-wk-run")?.textContent).toBe("Week 17: everybody plays");
  });

  it("says byes aren't known rather than that everybody plays", () => {
    const { container } = render(view(answer([week(9)], { byesKnown: false })));
    expect(screen.getByText(BYES_UNKNOWN)).toBeTruthy();
    expect(container.textContent).not.toContain("everybody plays");
  });

  it("offers no way to Waivers where there are no pickups", () => {
    render(view(answer([thin])));
    expect(screen.queryByRole("button", { name: /Waivers/ })).toBeNull();
  });

  it("has an empty state with nothing left, and for a team that is out", () => {
    render(view(answer([])));
    expect(screen.getByRole("heading", { name: "No weeks to plan" })).toBeTruthy();
    cleanup();
    render(view(answer([], { out: "You're out." })));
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
    await screen.findByText("Nobody is on a bye and no spot is open in the week left.");
    expect(asked.filter((url) => url.includes("weeks-ahead"))).toHaveLength(2);
    await vi.waitFor(() =>
      expect(asked.at(-1)).toContain("/sleeper/leagues/1180208371531350016/rules"),
    );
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
  it("are named in their week, and open from their picture outside the week's button", () => {
    const { container } = render(
      <PlayerOpener platform="sleeper">{view(answer([thin]))}</PlayerOpener>,
    );
    const faces = [...container.querySelectorAll<HTMLElement>(".otl-wk-byes button")];
    expect(faces.map((face) => face.getAttribute("aria-label"))).toEqual([
      "Tom End, player details",
      "Ann Two, player details",
      "Sam Wide, player details",
    ]);
    expect(faces.every((face) => face.closest(".otl-wk-press") === null)).toBe(true);
  });
});

describe("a name in a week's lineup", () => {
  it("opens him, and is plain text without an id", () => {
    const none = week(9, {
      lineup: [{ slot: "QB", points: 1, player: { ...player("No Id", "QB"), playerId: "" } }],
    });
    const { container } = render(
      <PlayerOpener platform="sleeper">{view(answer([week(10), none]))}</PlayerOpener>,
    );
    // One tile's best lineup is open at a time: read each in turn.
    const names: (string | null)[] = [];
    for (const tile of container.querySelectorAll<HTMLElement>(".otl-wk-press")) {
      fireEvent.click(tile);
      const open = container.querySelectorAll(".otl-wk-lineup .otl-wk-who .ot-tapname");
      names.push(...[...open].map((name) => name.textContent));
    }
    expect(names).toEqual(["Quinn Alpha"]);
    expect(container.textContent).toContain("No Id");
  });
});
