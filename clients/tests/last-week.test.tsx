/** How your own last week ended, on This week (issue #1475): the words, the days it is
 * asked, and that the row is gone once the next week starts. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LineupOut, WeekStory } from "../src/core/api.gen";
import { ThisWeekView } from "../src/league/ThisWeek";
import { lastWeekOf, type Asked } from "../src/league/last-week";
import {
  askLastWeek,
  forgetLastWeek,
  lastShown,
  newsDay,
  useLastWeek,
} from "../src/league/news-day";
import committed from "./fixtures/lineup-recorded.json";

const TUESDAY = Date.parse("2026-10-13T16:00:00Z");
const LINEUP = committed.knockout as unknown as LineupOut;
const THURSDAY_KICKOFF = "2026-10-16T00:15:00Z";

const story = (lastWeek: Record<string, unknown> | null) =>
  ({
    week: 5,
    finishedWeeks: [5],
    games: [],
    table: [],
    awards: [],
    recap: { headline: "", chat: "", ai: "", games: [], awards: [], watch: null },
    lastWeek,
  }) as unknown as WeekStory;

const won = { points: 107.1, opponentPoints: 105.4, won: true, until: THURSDAY_KICKOFF };

const answering = (status: number, body: unknown) =>
  vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status })));

const asked = (fetch: ReturnType<typeof answering>): Asked => ({
  serverUrl: "https://example.test",
  fetch,
  token: "league-token-0123456789",
  platform: "sleeper",
  leagueId: "1180208371531350011",
  username: "someone",
});

afterEach(() => {
  cleanup();
  forgetLastWeek();
});

describe("the words", () => {
  it.each([
    [{ ...won }, "Won 107.1 to 105.4", "Week 5: you won 107.1 to 105.4"],
    [
      { ...won, won: false, points: 99, opponentPoints: 105.46 },
      "Lost 99.0 to 105.5",
      "Week 5: you lost 99.0 to 105.5",
    ],
    [
      { ...won, points: 90.04, opponentPoints: 90 },
      "Won 90.04 to 90.00",
      "Week 5: you won 90.04 to 90.00",
    ],
    [
      { ...won, won: null, points: 90, opponentPoints: 90 },
      "Tied 90.0 to 90.0",
      "Week 5: you tied 90.0 to 90.0",
    ],
  ])("%o", (last, short, long) => {
    const found = lastWeekOf(story(last), TUESDAY);
    expect(found?.short).toBe(short);
    expect(found?.long).toBe(long);
  });

  it("says nothing without a result, or once the next week has started", () => {
    expect(lastWeekOf(story(null), TUESDAY)).toBeNull();
    expect(lastWeekOf(story(won), Date.parse(THURSDAY_KICKOFF))).toBeNull();
  });
});

describe("a guillotine week", () => {
  const through = { points: 94.9, outName: "Team 1", outPoints: 61, until: THURSDAY_KICKOFF };
  const told = { ...story(null), week: 1, gotThrough: through } as unknown as WeekStory;

  it("says you got through, by how much, and who went out", () => {
    const found = lastWeekOf(told, TUESDAY);
    expect(found?.short).toBe("Got through, 94.9");
    expect(found?.long).toBe("Week 1: you got through, 94.9 points. Out: Team 1, 61.0.");
    expect(lastWeekOf(told, Date.parse(THURSDAY_KICKOFF))).toBeNull();
  });

  it("stands on This week and opens the recap", () => {
    const onOpen = vi.fn();
    render(
      <ThisWeekView
        lineup={{ kind: "problem", message: "no" }}
        advice={null}
        platform="sleeper"
        last={lastWeekOf(told, TUESDAY)}
        onOpen={onOpen}
        onAgain={() => undefined}
        now={TUESDAY}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /you got through/ }));
    expect(onOpen).toHaveBeenCalledWith("week-recap");
  });
});

describe("when it is asked", () => {
  it.each([
    ["Monday night, Eastern", "2026-10-13T03:59:00Z", false],
    ["Tuesday", "2026-10-13T04:00:00Z", true],
    ["Thursday night", "2026-10-16T03:00:00Z", true],
    ["Friday", "2026-10-16T16:00:00Z", false],
    ["Sunday", "2026-10-18T16:00:00Z", false],
  ])("%s", (_name, at, is) => {
    expect(newsDay(Date.parse(at))).toBe(is);
  });

  it("asks nothing on other days", async () => {
    const fetch = answering(200, story(won));
    const sunday = () => Date.parse("2026-10-18T16:00:00Z");
    expect(await askLastWeek(asked(fetch), sunday)).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([
    ["sleeper", "someone", "/last-week?user=someone"],
    ["espn", "", "/story"],
  ] as const)("asks %s for no more than it needs", async (platform, username, path) => {
    // A Sleeper league's story would read its whole season for one line.
    const fetch = answering(200, story(won));
    await askLastWeek({ ...asked(fetch), platform, username }, () => TUESDAY);
    const [address] = fetch.mock.calls[0] as unknown as [string];
    expect(address.endsWith(`/leagues/1180208371531350011${path}`)).toBe(true);
  });

  it.each([404, 409, 500])("says nothing when the answer is %i", async (status) => {
    expect(await askLastWeek(asked(answering(status, {})), () => TUESDAY)).toBeNull();
  });
});

describe("on the page", () => {
  function Line(props: { readonly ask: Asked; readonly ready: boolean; readonly now: number }) {
    const last = useLastWeek(props.ask, props.ready, () => props.now);
    return <p>{last ? last.long : "nothing"}</p>;
  }

  it("waits for the page's own answers, then drops the line at kickoff", async () => {
    const fetch = answering(200, story(won));
    const ask = asked(fetch);
    const page = render(<Line ask={ask} ready={false} now={TUESDAY} />);
    expect(fetch).not.toHaveBeenCalled();
    page.rerender(<Line ask={ask} ready now={TUESDAY} />);
    await waitFor(() => screen.getByText("Week 5: you won 107.1 to 105.4"));
    page.rerender(<Line ask={ask} ready now={Date.parse(THURSDAY_KICKOFF)} />);
    fireEvent.focus(window);
    expect(screen.getByText("nothing")).toBeTruthy();
  });
});

describe("a second visit", () => {
  it("draws the row at once from what was read", async () => {
    forgetLastWeek();
    const ask = asked(answering(200, story(won)));
    function Line(props: { readonly ready: boolean }) {
      const last = useLastWeek(ask, props.ready, () => TUESDAY);
      return <p>{last === undefined ? "coming" : (last?.long ?? "nothing")}</p>;
    }
    render(<Line ready />);
    await waitFor(() => screen.getByText("Week 5: you won 107.1 to 105.4"));
    cleanup();
    render(<Line ready={false} />);
    expect(screen.getByText("Week 5: you won 107.1 to 105.4")).toBeTruthy();
  });
});

describe("This week's row", () => {
  it("stands first and opens the recap", () => {
    const onOpen = vi.fn();
    render(
      <ThisWeekView
        lineup={{ kind: "problem", message: "no" }}
        advice={null}
        platform="sleeper"
        last={lastWeekOf(story(won), TUESDAY)}
        onOpen={onOpen}
        onAgain={() => undefined}
        now={TUESDAY}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Week 5: you won 107.1 to 105.4" }));
    expect(onOpen).toHaveBeenCalledWith("week-recap");
  });
});

describe("the row's place", () => {
  const view = (lastComing: boolean) =>
    render(
      <ThisWeekView
        lineup={{ kind: "ok", lineup: LINEUP }}
        advice={null}
        platform="sleeper"
        last={null}
        lastComing={lastComing}
        onOpen={() => undefined}
        onAgain={() => undefined}
        now={TUESDAY}
      />,
    );

  it("is held while last week is being read, and says nothing", () => {
    const page = view(true);
    expect(page.container.querySelector(".otl-lastweek[data-wait]")).not.toBeNull();
    expect(screen.queryByRole("button", { name: /Week 11/ })).toBeNull();
    cleanup();
    expect(view(false).container.querySelector(".otl-lastweek")).toBeNull();
  });

  it("is held from week 2 on, on the days there is news", () => {
    expect(lastShown(undefined, TUESDAY, 2).lastComing).toBe(true);
    expect(lastShown(undefined, TUESDAY, 1).lastComing).toBe(false);
    expect(lastShown(undefined, Date.parse("2026-10-18T16:00:00Z"), 6).lastComing).toBe(false);
    expect(lastShown(null, TUESDAY, 6).lastComing).toBe(false);
  });
});
