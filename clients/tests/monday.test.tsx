/** The Monday mock page (issue #3045): the first week, a changed one and an unchanged one. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { MondayOut, Moved } from "../src/core/api.gen";
import { MondayApp } from "../src/monday/MondayApp";
import {
  becauseWords,
  boardPicks,
  headline,
  movedWords,
  nextWords,
  notFor,
  orderWords,
  whoWords,
} from "../src/monday/model";
import { linePoints } from "../src/monday/Weekly";
import { GIVE_UP_MS, pauseAfter } from "../src/monday/use-monday";
import { mondayCard } from "../src/share/monday-card";
import { DEFAULT_SETUP, saveSetup, type LeagueSetup } from "../src/site/league-setup";
import { boardOf } from "../src/share/board-data";
import data from "./fixtures/monday-mock.json";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const changed = data as unknown as MondayOut;
const draft = changed.draft as NonNullable<MondayOut["draft"]>;
const changes = changed.changes as NonNullable<MondayOut["changes"]>;
const first: MondayOut = { ...changed, changes: null, weeks: [draft.week] };
const same: MondayOut = { ...changed, changes: { ...changes, yours: [], moved: [] } };
const off: MondayOut = { ...first, state: "off", draft: null, weeks: [], nextPlay: null };
const top = changes.moved[0] as Moved;

interface Sent {
  readonly url: string;
  readonly method: string;
  readonly body: unknown;
}

function memory() {
  const kept = new Map<string, string>();
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
    removeItem: (key: string) => void kept.delete(key),
  };
}

/** The page of a league, on a server that answers `monday(call)`. */
function show(
  monday: (sent: Sent) => readonly [number, unknown],
  source: LeagueSetup["source"] = { kind: "espn", id: "123" },
) {
  const storage = memory();
  storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "k".repeat(24), slots: {} }));
  saveSetup(storage, { ...DEFAULT_SETUP, source, slot: 4 });
  const sent: Sent[] = [];
  const news = {
    today: draft.week,
    days: 7,
    missing: [],
    rows: [
      {
        day: draft.week,
        playerId: top.playerId,
        espnId: null,
        name: top.name,
        position: "WR",
        team: top.nflTeam,
        known: true,
        facts: [{ kind: "injury", before: "Out", after: null }],
      },
    ],
  };
  const fetch = vi.fn((url: string, init: { method?: string; body?: string }) => {
    const call = {
      url,
      method: init.method ?? "GET",
      body: init.body === undefined ? null : (JSON.parse(init.body) as unknown),
    };
    let answer: readonly [number, unknown] = [200, []];
    if (url.includes("/practice/monday")) {
      sent.push(call);
      answer = monday(call);
    } else if (url.includes("/today")) answer = [200, news];
    else if (url.includes("/practice/league")) {
      const teams = [
        { teamId: "1", name: "casey" },
        { teamId: "2", name: "jordan" },
      ];
      answer = [200, { teams, defenders: 0, kept: [] }];
    }
    return Promise.resolve({ status: answer[0], json: () => Promise.resolve(answer[1]) });
  });
  render(<MondayApp serverUrl="http://localhost" storage={storage} fetch={fetch} />);
  return { sent };
}

describe("the page", () => {
  it("names the player who moved most first, and strikes the old name under a changed pick", async () => {
    show(() => [200, changed]);
    const list = await screen.findByRole("region", { name: /What changed since Mar 8/ });
    const rows = within(list).getAllByRole("listitem");
    expect(rows[0]?.textContent).toContain(top.name);
    expect(rows[0]?.textContent).toContain(`Went from pick ${top.wasPick} to ${top.nowPick}`);
    await waitFor(() => expect(rows[0]?.textContent).toContain("No longer listed as Out."));
    const team = screen.getByRole("region", { name: "If you drafted on Mar 15" });
    const was = changes.yours.map((c) => c.was.name);
    expect([...team.querySelectorAll("s")].map((s) => s.textContent)).toEqual(was);
    // One move behind all three: said once.
    expect(team.textContent?.match(/After /g)).toHaveLength(1);
    expect(team.textContent).toContain(`${was.length} of your picks changed since Mar 8.`);
    expect(screen.getByText(/go by 2026 points/)).toBeTruthy();
    expect(screen.getByText(/this uses last season's/)).toBeTruthy();
  });

  it("has nothing to compare the first week with, and no weeks to choose", async () => {
    show(() => [200, first]);
    await screen.findByText(/Your first Monday mock/);
    expect(screen.queryByRole("region", { name: /What changed/ })).toBeNull();
    expect(screen.queryByRole("group", { name: "Mondays" })).toBeNull();
    expect(document.querySelectorAll("s")).toHaveLength(0);
  });

  it("says so when nothing changed", async () => {
    show(() => [200, same]);
    await screen.findByText(/Nothing changed since Mar 8/);
    expect(screen.getByText("No player moved two places or more.")).toBeTruthy();
  });

  it("opens an older Monday, a team's picks and one player's weeks", async () => {
    const older = { ...changed, draft: { ...draft, week: "2027-03-08" }, changes: null };
    const weeks = [
      { week: "2027-03-15", pick: draft.picks[3] },
      { week: "2027-03-08", pick: null },
    ];
    const { sent } = show(({ url }) => [
      200,
      url.includes("player=")
        ? { ...changed, player: weeks }
        : url.includes("week=")
          ? older
          : changed,
    ]);
    await screen.findByRole("group", { name: "Mondays" });
    fireEvent.click(screen.getByRole("button", { name: "Slow Boats" }));
    const other = await screen.findByRole("region", { name: "Slow Boats" });
    expect(within(other).getAllByRole("listitem")).toHaveLength(draft.rounds);
    fireEvent.change(screen.getByLabelText("Player"), {
      target: { value: draft.picks[3]?.playerId },
    });
    expect(await screen.findByText("Not drafted")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Mar 8" }));
    await screen.findByRole("heading", { name: "If you drafted on Mar 8" });
    expect(sent.at(-1)?.url).toContain("week=2027-03-08");
  });

  it("is switched on with the draft spot of the league, and waits for the draft", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let on = false;
    const { sent } = show(({ method }) => {
      if (method === "PUT") {
        on = true;
        return [200, { ...off, state: "waiting" }];
      }
      return [200, on ? first : off];
    });
    fireEvent.click(await screen.findByRole("button", { name: "Draft my league every Monday" }));
    await screen.findByText(/Drafting your league/);
    expect(sent.find((s) => s.method === "PUT")?.body).toEqual({
      platform: "espn",
      league: "123",
      team: null,
      slot: 4,
    });
    await vi.advanceTimersByTimeAsync(pauseAfter(0) + 50);
    await screen.findByText(/Your first Monday mock/);
  });

  it("asks which Sleeper team is yours before it can start", async () => {
    const { sent } = show(
      ({ method }) => [200, method === "PUT" ? { ...off, state: "playing" } : off],
      { kind: "sleeper", id: "77" },
    );
    const button = await screen.findByRole("button", { name: "Draft my league every Monday" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    await screen.findByRole("option", { name: "jordan" });
    fireEvent.change(screen.getByLabelText("Your team"), { target: { value: "2" } });
    fireEvent.click(button);
    await waitFor(() => expect(sent.some((s) => s.method === "PUT")).toBe(true));
    expect(sent.find((s) => s.method === "PUT")?.body).toMatchObject({ team: "2" });
  });

  it("asks once more before it deletes the weeks", async () => {
    let gone = false;
    const { sent } = show(({ method }) => {
      if (method === "DELETE") {
        gone = true;
        return [204, null];
      }
      return [200, gone ? off : changed];
    });
    fireEvent.click(await screen.findByRole("button", { name: "Stop the Monday mock" }));
    expect(sent.some((s) => s.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Yes, delete them" }));
    await screen.findByRole("button", { name: "Draft my league every Monday" });
  });

  it("says why a league could not be drafted, and when it can't be read", async () => {
    show(() => [200, { ...off, state: "failed", message: "Open this league on ESPN." }]);
    await screen.findByText(/couldn't draft your league this week. Open this league on ESPN/);
    cleanup();
    show(() => [500, {}]);
    await screen.findByRole("button", { name: /again/i });
  });

  it("offers to try again after an answer without its parts, instead of stopping", async () => {
    for (const part of [{}, { state: "ready" }, null]) {
      show(() => [200, part]);
      expect(await screen.findByText(/Only part of the page/)).toBeTruthy();
      expect(screen.getByRole("button", { name: /Try again/ })).toBeTruthy();
      cleanup();
    }
  });

  it("keeps the last mock once the league has drafted", async () => {
    show(() => [200, { ...changed, state: "ended", nextPlay: null }]);
    await screen.findByText(/the last mock from before it/);
    expect(screen.queryByText(/The next one is on/)).toBeNull();
  });
});

describe("the words", () => {
  const setup: LeagueSetup = { ...DEFAULT_SETUP, source: { kind: "espn", id: "1" } };

  it("is for snake redraft leagues on ESPN and Sleeper", () => {
    expect(notFor(setup, false)).toBe("");
    expect(notFor(DEFAULT_SETUP, false)).toContain("Choose your league");
    expect(notFor({ ...setup, source: { kind: "yahoo", id: "1" } }, false)).toContain("Yahoo");
    expect(notFor({ ...setup, auction: true }, false)).toContain("auction");
    expect(notFor({ ...setup, formatName: "guillotine" }, false)).toContain("guillotine");
    expect(notFor(setup, true)).toContain("dynasty");
  });

  it("says where a player went before and now", () => {
    const at = (wasPick: number | null, nowPick: number | null) =>
      movedWords({ ...top, wasPick, nowPick });
    expect(at(31, 19)).toBe("Went from pick 31 to 19");
    expect(at(31, 31)).toBe("Still pick 31");
    expect(at(null, 90)).toBe("Not drafted before, now pick 90");
    expect(at(90, null)).toBe("Was pick 90, now not drafted");
    expect(at(null, null)).toBe("Not drafted in either");
    const who = (wasTeam: string | null, nowTeam: string | null) =>
      whoWords(draft, { ...top, wasTeam, nowTeam });
    expect(who("2", "4")).toBe("You get him, was Slow Boats");
    expect(who("4", "2")).toBe("To Slow Boats, was yours");
    expect(who("2", "2")).toBe("To Slow Boats again");
    expect(who("4", null)).toBe("You had him");
    expect(who(null, null)).toBe("");
  });

  it("says what is behind a changed pick", () => {
    const pick = changes.yours[0];
    if (pick === undefined) throw new Error("the fixture has a changed pick");
    const words = (because: Moved | null) => becauseWords({ ...pick, because });
    expect(words(null)).toBe("");
    expect(words({ ...top, playerId: "x", name: "Al Smith", wasPick: 31, nowPick: 19 })).toBe(
      "After Al Smith went from pick 31 to 19",
    );
    const old = { ...top, playerId: pick.was.playerId };
    expect(words({ ...old, nowPick: 2 })).toBe(`${pick.was.name} is gone by then, at pick 2`);
    expect(words({ ...old, nowPick: 170 })).toBe(`${pick.was.name} now goes later, at pick 170`);
    expect(words({ ...old, nowPick: null })).toBe(`${pick.was.name} now goes undrafted`);
  });

  it("says once what the draft goes by", () => {
    expect(orderWords({ ...draft, order: "set" })).toBe("");
    expect(orderWords({ ...draft, order: "random" })).toContain("we drew one");
    expect(nextWords("2027-03-22T09:00:00Z", "America/Chicago")).toBe(
      "The next one is on Monday, Mar 22.",
    );
    expect(headline({ ...changed, changes: null })).toBe("Nothing to compare this one with.");
    expect(headline({ ...changed, changes: { ...changes, yours: [] } })).toContain("the same as");
  });

  it("stops asking in the end", () => {
    let waited = 0;
    let asks = 0;
    for (; waited <= GIVE_UP_MS; asks += 1) waited += pauseAfter(asks);
    expect(asks).toBeLessThan(35);
  });
});

describe("the board and the pictures", () => {
  const shape = { teams: 12, rounds: draft.rounds, auction: false, slot: 4 };

  it("puts each pick in the spot it belongs to, a traded one too", () => {
    const board = boardOf(boardPicks(draft), shape);
    expect(board.picks.every((p) => p.from === null)).toBe(true);
    const traded = {
      ...draft,
      picks: draft.picks.map((p) => (p.pickNo === 14 ? { ...p, team: "4" } : p)),
    };
    const pick = boardOf(boardPicks(traded), shape).picks[13];
    expect([pick?.column, pick?.from]).toEqual([4, 11]);
  });

  it("draws the line from the oldest week, higher for an earlier pick", () => {
    const at = (pickNo: number) => ({ ...(draft.picks[0] as (typeof draft.picks)[0]), pickNo });
    const weeks = [
      { week: "2027-03-15", pick: at(1) },
      { week: "2027-03-08", pick: null },
      { week: "2027-03-01", pick: at(101) },
    ];
    expect(linePoints(weeks)).toEqual([
      [0, 100],
      [100, 0],
    ]);
  });

  it("names your players on the card and nobody's team", () => {
    const card = mondayCard(draft, "", "Mar 15");
    expect(card.alt).toContain(draft.picks[3]?.name);
    for (const seat of draft.seats) expect(card.alt).not.toContain(seat.name);
  });
});
