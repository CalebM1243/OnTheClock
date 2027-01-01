/** The milestones page (#2219): the sentences, the lists, "Your players" and the read
 * that goes on while games are on. Players, clubs and numbers are made up. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MilestoneMark, Milestones } from "../src/core/api.gen";
import { loadMilestones, looksLikeMilestones } from "../src/milestones/load";
import { LIVE_MS, MilestonesApp } from "../src/milestones/MilestonesApp";
import { FIRST, MilestonesPage, NONE, OVER, WINK } from "../src/milestones/MilestonesPage";
import { reached, sentence, share } from "../src/milestones/words";
import { keyOf } from "../src/milestones/yours-key";

afterEach(cleanup);

const player = (name: string, id = name) => ({
  playerId: id,
  name,
  position: "RB",
  team: "SEA",
  injury: null,
});

const mark = (more: Partial<MilestoneMark> = {}): MilestoneMark => ({
  player: player("Al Stone"),
  stat: "rush_yd",
  kind: "season",
  mark: 1000,
  have: 957,
  missing: 43,
  average: 61.2,
  gamesLeft: 2,
  ...more,
});

const found = (more: Partial<Milestones> = {}): Milestones => ({
  season: 2026,
  week: 16,
  live: false,
  marks: [mark()],
  birthdays: [],
  former: [],
  ...more,
});

describe("a mark in words", () => {
  it.each([
    [mark(), "He needs 43 yards for 1,000 rushing yards. He has averaged 61. 2 games left."],
    [
      mark({ stat: "td", mark: 10, have: 9, missing: 1, average: 0.6, gamesLeft: 1 }),
      "He needs 1 touchdown for 10 touchdowns. He has averaged 0.6. One game left.",
    ],
    [
      mark({ kind: "career", stat: "pass_yd", mark: 40000, have: 39990, missing: 10 }),
      "He needs 10 yards for 40,000 career passing yards. He has averaged 61. 2 games left.",
    ],
    [
      mark({ kind: "best", mark: 622, have: 611, missing: 11 }),
      "He needs 11 yards to pass his best season of 621. He has averaged 61. 2 games left.",
    ],
    [
      mark({ kind: "pace", mark: 1500, have: 400, missing: 1100, average: 100, gamesLeft: 13 }),
      "On course for 1,500 rushing yards: he has 400 and averages 100. 13 games left.",
    ],
    [mark({ have: 1020, missing: 0 }), "Reached 1,000 rushing yards. He has 1,020."],
    [
      mark({ kind: "best", mark: 3170, have: 3230, missing: 0, stat: "pass_yd" }),
      "Passed his best season of 3,169 passing yards. He has 3,230.",
    ],
  ])("%#", (given, words) => {
    expect(sentence(given)).toBe(words);
  });

  it("fills the bar to the mark and no further", () => {
    expect(share(mark({ have: 999 }))).toBe(99);
    expect(share(mark({ have: 1200, missing: 0 }))).toBe(100);
    expect(reached(mark({ missing: 0 }))).toBe(true);
    expect(reached(mark({ kind: "pace", missing: 0 }))).toBe(false);
  });
});

describe("the page", () => {
  const headings = () => screen.queryAllByRole("heading", { level: 2 }).map((h) => h.textContent);

  it("says the line that keeps it apart from the advice", () => {
    render(<MilestonesPage found={found()} missing={false} yours={null} />);
    expect(screen.getByText(WINK)).toBeTruthy();
    expect(headings()).toEqual(["Close to a mark"]);
  });

  it("puts the colored position before the club, with no dot", () => {
    const page = render(<MilestonesPage found={found()} missing={false} yours={null} />).container;
    const meta = page.querySelector(".oms-row .op-meta");
    expect(meta?.querySelector("[data-pos]")).not.toBeNull();
    expect(meta?.textContent).not.toContain("·");
  });

  it("lists what was reached apart, and this week's other news", () => {
    const answer = found({
      marks: [mark(), mark({ player: player("Bo Reed"), have: 1001, missing: 0 })],
      former: [{ player: player("Cy Hart"), club: "CHI" }],
      birthdays: [{ player: player("Di Lane"), on: "2026-12-29", age: 26 }],
    });
    render(<MilestonesPage found={answer} missing={false} yours={null} />);
    expect(headings()).toEqual(["Close to a mark", "Reached this week", "Also this week"]);
    expect(screen.getByText("Plays CHI, a club he used to play for.")).toBeTruthy();
    expect(screen.getByText("Turns 26 on Tuesday, Dec 29.")).toBeTruthy();
  });

  it("puts your players first", () => {
    const yours = { keys: new Set([keyOf({ name: "Al Stone", team: "SEA" })]) };
    render(<MilestonesPage found={found()} missing={false} yours={yours} />);
    expect(headings()).toEqual(["Your players", "Close to a mark"]);
  });

  it(`shows ${FIRST} rows and then all of them`, () => {
    const marks = Array.from({ length: FIRST + 3 }, (_, n) => mark({ player: player(`P ${n}`) }));
    const { container } = render(
      <MilestonesPage found={found({ marks })} missing={false} yours={null} />,
    );
    const rows = () => container.querySelectorAll(".oms-row").length;
    expect(rows()).toBe(FIRST);
    fireEvent.click(screen.getByRole("button", { name: `Show all ${FIRST + 3}` }));
    expect(rows()).toBe(FIRST + 3);
  });

  it.each([
    [found({ marks: [] }), false, NONE],
    [found({ week: null, marks: [] }), false, OVER],
    [null, true, "We couldn't load the milestones"],
  ])("says why a list is empty (%#)", (answer, missing, words) => {
    render(<MilestonesPage found={answer} missing={missing} yours={null} />);
    expect(screen.getByText(words)).toBeTruthy();
  });
});

const answering =
  (body: unknown, status = 200) =>
  () =>
    Promise.resolve(new Response(JSON.stringify(body), { status }));

describe("the read", () => {
  it("takes only a whole answer", async () => {
    expect(looksLikeMilestones(found())).toBe(true);
    expect(looksLikeMilestones({ ...found(), marks: [{}] })).toBe(false);
    expect(looksLikeMilestones(null)).toBe(false);
    expect(await loadMilestones(answering(found()), "")).toEqual(found());
    expect(await loadMilestones(answering({}, 503), "")).toBeNull();
    expect(await loadMilestones(() => Promise.reject(new Error("off")), "")).toBeNull();
  });
});

describe("while games are on", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  const storage = { getItem: () => null, setItem: () => undefined };
  const app = (fetch: ReturnType<typeof vi.fn>) =>
    render(<MilestonesApp serverUrl="" fetch={fetch as never} storage={storage} />);
  const pass = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  it("reads again every minute, and not after the last whistle", async () => {
    const answers = [found({ live: true }), found({ marks: [mark({ have: 1000, missing: 0 })] })];
    const fetch = vi.fn(() => answering(answers.shift() ?? found())());
    app(fetch);
    await pass(0);
    await pass(LIVE_MS);
    expect(screen.getByText("Reached 1,000 rushing yards. He has 1,000.")).toBeTruthy();
    await pass(LIVE_MS * 3);
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("asks again after a read that failed", async () => {
    const fetch = vi.fn(answering({}, 503));
    app(fetch);
    await pass(0);
    expect(screen.getByText("We couldn't load the milestones")).toBeTruthy();
    await pass(LIVE_MS);
    expect(fetch).toHaveBeenCalledTimes(2);
  });
});
