/** Your first six rounds, many times (#2379). Every league and player is made up. */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FirstRoundsOut, TookOut } from "../src/core/api.gen";
import { FirstRounds } from "../src/league/FirstRounds";
import {
  GIVE_UP_MS,
  NO_TEAM,
  pauseAfter,
  pressed,
  rows,
  type Asked,
  type Runs,
} from "../src/league/first-rounds";
import type { PracticeFetch } from "../src/practice/load";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const took = (round: number, id: string): TookOut => ({
  round,
  pickNo: round * 12,
  playerId: id,
  name: `Player ${id}`,
  position: "RB",
  nflTeam: "DAL",
});

const run = (...ids: string[]) => ({ picks: ids.map((id, i) => took(i + 1, id)) });
const RUNS: Runs = [run("1", "4"), run("1", "4"), run("2", "5"), run("2", "6"), run("3", "6")];

const named = (row: ReturnType<typeof rows>[number]) =>
  row.top.map(({ player, times }) => `${player.playerId}:${String(times)}/${String(row.of)}`);

describe("who was taken in each round", () => {
  it("counts the three most often, ties by name", () => {
    const [first, second] = rows(RUNS, 2, []);
    expect(named(first!)).toEqual(["1:2/5", "2:2/5", "3:1/5"]);
    expect(named(second!)).toEqual(["4:2/5", "6:2/5", "5:1/5"]);
  });

  it("narrows the later rounds to the drafts where he was taken", () => {
    const [first, second] = rows(RUNS, 2, [{ round: 1, playerId: "2" }]);
    expect(named(first!)).toEqual(["1:2/5", "2:2/5", "3:1/5"]);
    expect(named(second!)).toEqual(["5:1/2", "6:1/2"]);
  });

  it("counts both men where a traded pick gives two in a round", () => {
    const two = [{ picks: [took(1, "1"), took(1, "2")] }];
    expect(named(rows(two, 1, [])[0]!)).toEqual(["1:1/1", "2:1/1"]);
  });

  it("takes a choice back on a second press, and drops later ones", () => {
    const one = pressed([], { round: 1, playerId: "1" });
    const both = pressed(one, { round: 2, playerId: "4" });
    expect(both).toHaveLength(2);
    expect(pressed(both, { round: 2, playerId: "4" })).toEqual(one);
    expect(pressed(both, { round: 1, playerId: "2" })).toEqual([{ round: 1, playerId: "2" }]);
  });

  it("asks often for the first half minute, then less and less, at most every 15 seconds", () => {
    expect(pauseAfter(0)).toBe(1_500);
    expect(pauseAfter(19)).toBe(1_500);
    expect(pauseAfter(20)).toBeGreaterThan(pauseAfter(19));
    expect(pauseAfter(60)).toBe(15_000);
  });
});

const played = (state: FirstRoundsOut["state"], done: number): FirstRoundsOut => ({
  state,
  done,
  total: 5,
  rounds: 2,
  playedAt: state === "done" ? "2027-08-20T18:00:00Z" : null,
  runs: state === "done" ? RUNS : [],
  message: state === "failed" ? "The drafts stopped." : null,
  leftOut: state === "done" ? ["Keepers are not held back."] : [],
});

interface Sent {
  method: string;
  url: string;
  body: unknown;
}

/** A server that answers the first rounds from `answers`, the last one for good. */
function server(answers: readonly [number, unknown][], sent: Sent[] = []): PracticeFetch {
  let next = 0;
  return (url, init) => {
    sent.push({
      method: init.method ?? "GET",
      url,
      body: init.body === undefined ? null : JSON.parse(init.body),
    });
    const answer: [number, unknown] = url.includes("/first-rounds")
      ? (answers[Math.min(next++, answers.length - 1)] ?? [500, {}])
      : url.includes("/espn-leagues")
        ? [200, { leagues: [] }]
        : [200, { teams: [{ teamId: "u7", name: "Testperson" }] }];
    return Promise.resolve({ status: answer[0], json: () => Promise.resolve(answer[1]) });
  };
}

const SLEEPER: Asked = {
  platform: "sleeper",
  leagueId: "55",
  user: "testperson",
  spot: 4,
  teams: 12,
};

function draw(fetch: PracticeFetch, asked: Asked = SLEEPER) {
  return render(
    <FirstRounds client={{ fetch, baseUrl: "https://x.test", token: "k" }} asked={asked} />,
  );
}

/** Lets the answers in, and the pauses between asks pass. */
const pass = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });

const press = async () => {
  vi.useFakeTimers();
  fireEvent.click(screen.getByRole("button", { name: "Play it out" }));
  await pass(0);
};

const firstRounds = (sent: readonly Sent[]) => sent.filter((s) => s.url.includes("first-rounds"));

describe("the card", () => {
  it("asks for nothing until it is pressed", () => {
    const sent: Sent[] = [];
    draw(server([[200, played("done", 5)]], sent));
    expect(sent).toEqual([]);
  });

  it("plays the person's league from their spot and shows who they took", async () => {
    const sent: Sent[] = [];
    draw(
      server(
        [
          [200, played("working", 2)],
          [200, played("done", 5)],
        ],
        sent,
      ),
    );
    await press();
    expect(screen.getByRole("status").textContent).toBe("Playing it out: 2 of 5 drafts");
    await pass(pauseAfter(0));
    expect(firstRounds(sent)).toHaveLength(2);
    expect(firstRounds(sent)[0]?.body).toMatchObject({
      sleeperLeague: "55",
      team: "u7",
      slot: 4,
    });
    expect(screen.getByRole("button", { name: "Player 1 2 of 5" })).toBeTruthy();
    expect(screen.getByText(/Played 5 times on Aug 20.*leaguemates will differ/)).toBeTruthy();
    expect(screen.getByText("Keepers are not held back.")).toBeTruthy();
  });

  it("shows the drafts that are in, sharpens them, and keeps them on a stop", async () => {
    const early = { ...played("working", 2), runs: RUNS.slice(0, 2) };
    draw(
      server([
        [200, early],
        [200, { ...early, done: 3, runs: RUNS.slice(0, 3) }],
      ]),
    );
    await press();
    expect(screen.getByRole("status").textContent).toBe("Playing it out: 2 of 5 drafts");
    fireEvent.click(screen.getByRole("button", { name: "Player 1 2 of 2" }));
    await pass(pauseAfter(0));
    // What was pressed stays pressed as the counts grow.
    const man = screen.getByRole("button", { name: "Player 1 2 of 3" });
    expect(man.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByText(/From the first 3 of 5 drafts against/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(screen.getByRole("button", { name: "Player 1 2 of 3" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Play it out" })).toBeTruthy();
  });

  it("narrows on a press, and has a way back", async () => {
    draw(server([[200, played("done", 5)]]));
    await press();
    const man = screen.getByRole("button", { name: "Player 2 2 of 5" });
    fireEvent.click(man);
    expect(man.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Player 5 1 of 2" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show all 5 drafts" }));
    expect(screen.getByRole("button", { name: "Player 5 1 of 5" })).toBeTruthy();
  });

  it("asks the spot while there is no order, and an ESPN league's saved read first", async () => {
    const sent: Sent[] = [];
    draw(server([[200, played("done", 5)]], sent), {
      platform: "espn",
      leagueId: "88",
      user: "",
      spot: 0,
      teams: 10,
    });
    const button = screen.getByRole<HTMLButtonElement>("button", { name: "Play it out" });
    expect(button.disabled).toBe(true);
    fireEvent.change(screen.getByRole("combobox", { name: "Your draft spot" }), {
      target: { value: "7" },
    });
    await press();
    expect(sent.map((s) => new URL(s.url).pathname)).toEqual([
      "/api/v1/practice/espn-leagues",
      "/api/v1/practice/first-rounds",
    ]);
    expect(sent[1]?.body).toMatchObject({ espnLeague: "88" });
    expect(sent[1]?.body).toMatchObject({ slot: 7 });
    expect(screen.getAllByRole("option")).toHaveLength(11);
  });

  it("says so when the team can't be told", async () => {
    const sent: Sent[] = [];
    draw(server([[200, played("done", 5)]], sent), { ...SLEEPER, user: "someoneelse" });
    await press();
    expect(screen.getByRole("alert").textContent).toBe(NO_TEAM);
    expect(firstRounds(sent)).toEqual([]);
  });

  it.each([
    ["is busy", [429, { detail: "Others are playing. Try again soon." }], "Others are playing"],
    ["failed", [200, played("failed", 1)], "The drafts stopped."],
  ] as const)("says when the server %s, and can try again", async (_, answer, words) => {
    draw(server([answer as unknown as [number, unknown], [200, played("done", 5)]]));
    await press();
    expect(screen.getByRole("alert").textContent).toContain(words);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await pass(0);
    expect(screen.getByRole("button", { name: "Player 1 2 of 5" })).toBeTruthy();
  });

  it("stops asking after five minutes", async () => {
    const sent: Sent[] = [];
    draw(server([[200, played("working", 1)]], sent));
    await press();
    await pass(GIVE_UP_MS + 60_000);
    expect(screen.getByRole("alert").textContent).toContain("taking longer");
    const asked = firstRounds(sent).length;
    expect(asked).toBeLessThan(50);
    await pass(60_000);
    expect(firstRounds(sent)).toHaveLength(asked);
  });

  it("has a stop, which tells the server and asks no more", async () => {
    const sent: Sent[] = [];
    draw(server([[200, played("working", 2)]], sent));
    await press();
    expect(screen.getByRole<HTMLProgressElement>("progressbar").value).toBe(2);
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await pass(60_000);
    expect(firstRounds(sent).map((s) => s.method)).toEqual(["POST", "DELETE"]);
    expect(screen.getByRole("button", { name: "Play it out" })).toBeTruthy();
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  /** A server whose answers to `held` asks wait until let go. */
  function slow(held: string, sent: Sent[]) {
    const gate: { open?: () => void } = {};
    const answered = server([[200, played("working", 2)]], sent);
    const fetch: PracticeFetch = (url, init) => {
      const answer = answered(url, init);
      if (!url.includes(held) || init.method === "DELETE") return answer;
      return new Promise((done) => {
        gate.open = () => done(answer);
      });
    };
    return { fetch, gate };
  }

  it("starts nothing when stopped while the league is still read", async () => {
    const sent: Sent[] = [];
    const { fetch, gate } = slow("/leagues/", sent);
    draw(fetch);
    await press();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    gate.open?.();
    await pass(60_000);
    expect(firstRounds(sent).map((s) => s.method)).toEqual(["DELETE"]);
  });

  it("tells the server to stop only after the ask in flight is answered", async () => {
    const sent: Sent[] = [];
    const { fetch, gate } = slow("first-rounds", sent);
    draw(fetch);
    await press();
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    await pass(1_000);
    expect(firstRounds(sent).map((s) => s.method)).toEqual(["POST"]);
    gate.open?.();
    await pass(60_000);
    expect(firstRounds(sent).map((s) => s.method)).toEqual(["POST", "DELETE"]);
  });

  it("stops asking when it goes", async () => {
    const sent: Sent[] = [];
    const view = draw(server([[200, played("working", 1)]], sent));
    await press();
    view.unmount();
    await pass(60_000);
    expect(firstRounds(sent)).toHaveLength(1);
  });

  it("puts a face beside each name", async () => {
    draw(server([[200, played("done", 5)]]));
    await press();
    const card = screen.getByRole("region", { name: "Your first six rounds" });
    expect(within(card).getAllByRole("listitem").length).toBeGreaterThan(5);
    expect(card.querySelectorAll("li.ot-taps").length).toBe(6);
  });
});
