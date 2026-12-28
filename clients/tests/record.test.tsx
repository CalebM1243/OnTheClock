import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AdviceRecordOut, AdviceSwapOut } from "../src/core/api.gen";
import { saveRemembered } from "../src/dashboard/remembered";
import { saveChoice } from "../src/league/choice";
import { RecordApp } from "../src/record/RecordApp";
import { howSure, missingLine, rest, STARTS_EMPTY } from "../src/record/words";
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

function show(body: unknown, status = 200) {
  const kept = new Map<string, string>();
  const storage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
  };
  saveRemembered(storage, { token: "test-token-0123456789", draftId: null, slots: {} });
  saveChoice(storage, { leagueId: "1180000000000000777", username: "someone" });
  storage.setItem("ontheclock.league.platform.v1", "sleeper");
  const fetch = vi.fn((_url: string) =>
    Promise.resolve({ status, json: () => Promise.resolve(body) }),
  );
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
});
