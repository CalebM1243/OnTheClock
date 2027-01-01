import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AdviceRecordOut, AdviceSwapOut, PickupGradedOut } from "../src/core/api.gen";
import { saveRemembered } from "../src/dashboard/remembered";
import { saveChoice } from "../src/league/choice";
import { keepOpenedEspnLeague } from "../src/league/espn-choice";
import { RecordApp } from "../src/record/RecordApp";
import {
  howSure,
  missingLine,
  NO_PICKUP_POINTS,
  pickupLines,
  rest,
  STARTS_EMPTY,
} from "../src/record/words";
import { settle } from "./helpers";

const man = (playerId: string, name: string) => ({ playerId, name, position: "RB", team: "BUF" });

const swap = (over: Partial<AdviceSwapOut>): AdviceSwapOut => ({
  start: man("1", "Adam Able"),
  sit: man("2", "Ben Baker"),
  expected: 3,
  out: false,
  made: true,
  startPoints: 14.2,
  sitPoints: 6.1,
  difference: 8.1,
  verdict: "right",
  ...over,
});

const TOTAL = {
  advised: 3,
  right: 2,
  wrong: 1,
  level: 0,
  unknown: 0,
  made: 1,
  points: 11.4,
  outReplaced: 1,
  outPoints: 9,
};

const RECORD: AdviceRecordOut = {
  season: 2027,
  missing: [3],
  total: TOTAL,
  weeks: [
    { week: 5, state: "waiting", swaps: [] },
    {
      week: 4,
      state: "graded",
      swaps: [
        swap({}),
        swap({
          start: man("3", "Cal Cole"),
          made: false,
          startPoints: 2,
          sitPoints: 9,
          difference: -7,
          verdict: "wrong",
        }),
        swap({ start: man("4", "Dan Dunn"), out: true, startPoints: 9, sitPoints: null }),
      ],
    },
    { week: 2, state: "unread", swaps: [] },
  ],
};

const NO_ADVICE = {
  season: 2027,
  scored: true,
  pickups: [],
  total: { advised: 0, made: 0, madePoints: 0, scored: 0, allPoints: 0, lost: 0 },
};

const row = (week: number, over: Partial<PickupGradedOut>): PickupGradedOut => ({
  week,
  add: man(`a${week}`, "Eli East"),
  drop: man(`d${week}`, "Fin Frost"),
  points: 8,
  weeks: 2,
  by: "you",
  lost: false,
  ...over,
});

function show(body: unknown, status = 200, pickups: unknown = NO_ADVICE) {
  const kept = new Map<string, string>();
  const storage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
  };
  saveRemembered(storage, { token: "test-token-0123456789", draftId: null, slots: {} });
  saveChoice(storage, { leagueId: "1180000000000000777", username: "someone" });
  storage.setItem("ontheclock.league.platform.v1", "sleeper");
  const fetch = vi.fn((url: string) => {
    const said = url.endsWith("/pickup-record") ? pickups : body;
    return Promise.resolve({ status, json: () => Promise.resolve(said) });
  });
  render(<RecordApp serverUrl="https://x" storage={storage} fetch={fetch} />);
  return fetch;
}

afterEach(cleanup);

describe("the lineup record page", () => {
  it("shows the total, every advised swap and what you did", async () => {
    const fetch = show(RECORD);
    await settle();
    expect(fetch.mock.calls[0]?.[0]).toBe(
      "https://x/api/v1/sleeper/leagues/1180000000000000777/advice-record",
    );
    const page = document.body.textContent ?? "";
    expect(page).toContain("3 swaps advised, 2 right, 11.4 points gained");
    expect(page).toContain("3 swaps are too few to judge by.");
    expect(page).toContain("Out players replaced: 1.");
    expect(page).toContain("Start Adam Able over Ben Baker: 14.2 against 6.1.");
    expect(page).toContain("Start Cal Cole over Ben Baker: 2.0 against 9.0.");
    expect(page).toContain("Start Dan Dunn for Ben Baker, who couldn't play: 9.0.");
    expect(page).toContain("You didn't.");
    expect(screen.getByText("Wrong")).toBeTruthy();
    expect(page).toContain("Scores aren't final yet.");
    expect(page).toContain("Nothing kept for week 3.");
  });

  it("says when it starts, with nothing kept", async () => {
    show({ ...RECORD, weeks: [], missing: [] });
    await settle();
    expect(screen.getByText(STARTS_EMPTY)).toBeTruthy();
  });

  it("offers another try when the server fails", async () => {
    show({}, 500);
    await settle();
    expect(screen.getByRole("button", { name: /try again/i })).toBeTruthy();
  });

  it("gives a share only from twenty scored swaps, and says a loss as a loss", () => {
    expect(howSure({ ...TOTAL, advised: 20, right: 14 })).toBe("70% of scored swaps were right.");
    expect(howSure({ ...TOTAL, advised: 20, unknown: 1 })).toContain("too few");
    expect(rest({ ...TOTAL, unknown: 2 })).toContain("2 with no score");
    expect(missingLine([3, 6])).toBe("Nothing kept for weeks 3, 6.");
  });

  it("lists every advised pickup, with who got him and no average under ten", async () => {
    show(RECORD, 200, {
      season: 2027,
      scored: true,
      pickups: [
        row(5, { points: null, weeks: 0, by: null }),
        row(4, { points: -3, by: "other", lost: true, drop: null }),
        row(3, {}),
        row(2, { by: "nobody" }),
      ],
      total: { advised: 4, made: 1, madePoints: 8, scored: 2, allPoints: 16, lost: 1 },
    });
    await screen.findByText(/pickups advised/);
    const page = document.body.textContent ?? "";
    expect(page).toContain("4 pickups advised, you made 1");
    expect(page).toContain("Those you made gave your lineup 8.0 points.");
    expect(page).toContain("2 scored pickups: too few to judge by.");
    expect(page).toContain("Claimed, not won: 1.");
    expect(page).toContain("Week 4: add Eli East.");
    expect(page).toContain("Not scored yet");
    expect(page).toContain("Nobody picked him up.");
    expect(page).toContain("+8.0 in 2 weeks");
  });

  it("gives an average from ten, and none without a read to score", async () => {
    const total = { advised: 12, made: 0, madePoints: 0, scored: 10, allPoints: 25, lost: 0 };
    expect(pickupLines(total)).toContain("That is 2.5 points a pickup.");
    show(RECORD, 200, { season: 2027, scored: false, pickups: [row(3, { points: null })], total });
    await screen.findByText(/pickups advised/);
    expect(screen.getByText(NO_PICKUP_POINTS)).toBeTruthy();
  });
});

type State = "loading" | "no league" | "nothing yet" | "failed read" | "signed out" | "record";

/** The page in one of its states, for a browser on Sleeper or on ESPN. */
function open(platform: "sleeper" | "espn", state: State): void {
  const kept = new Map<string, string>();
  const storage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
  };
  const token = state === "signed out" ? "" : "test-token-0123456789";
  saveRemembered(storage, { token, draftId: null, slots: {} });
  storage.setItem("ontheclock.league.platform.v1", platform);
  if (state !== "no league") {
    if (platform === "espn") keepOpenedEspnLeague(storage, "77");
    else saveChoice(storage, { leagueId: "1180000000000000777", username: "someone" });
  }
  const status = state === "failed read" ? 500 : state === "signed out" ? 401 : 200;
  const fetch = vi.fn((url: string) => {
    if (state === "loading") return new Promise<never>(() => undefined);
    const record = state === "nothing yet" ? { ...RECORD, weeks: [], missing: [] } : RECORD;
    let said: unknown = url.endsWith("/pickup-record") ? NO_ADVICE : record;
    if (url.endsWith("/espn-leagues") || url.endsWith("/espn/leagues")) said = [];
    return Promise.resolve({ status, json: () => Promise.resolve(said) });
  });
  render(<RecordApp serverUrl="https://x" storage={storage} fetch={fetch} />);
}

describe("the record page's header", () => {
  const STATES: readonly State[] = [
    "loading",
    "no league",
    "nothing yet",
    "failed read",
    "signed out",
    "record",
  ];

  it.each(STATES.flatMap((state) => [["sleeper", state] as const, ["espn", state] as const]))(
    "has our name, the menu and one title: %s, %s",
    async (platform, state) => {
      open(platform, state);
      await settle();
      const titles = [...document.querySelectorAll("h1")].map((h) => h.textContent);
      expect(titles).toEqual(["Lineup record"]);
      expect(screen.getAllByRole("navigation").length).toBeGreaterThan(0);
      expect(document.querySelector(".ots-header .ots-logoline")?.textContent).toContain(
        "Handcuff",
      );
    },
  );
});
