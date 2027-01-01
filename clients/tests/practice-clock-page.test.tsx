/** The practice page with a pick clock (#3120), in made-up time: the whole page on a small
 * draft whose server makes the other teams' picks at once, as the real one does. */
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type { PlayerTag } from "../src/core/tags";
import type { PracticeFetch, PracticeState } from "../src/practice/load";
import { loadPanel } from "../src/practice/PanelLater";
import { PracticeApp } from "../src/practice/PracticeApp";

const BASE = "https://otc.example";
const [TEAMS, ROUNDS, SLOT] = [4, 3, 2];
const TOTAL = TEAMS * ROUNDS;
/** Picks 2, 7 and 10 are the person's; 11 and 12 end the draft. */
const slotAt = (n: number): number => {
  const [at, round] = [(n - 1) % TEAMS, Math.ceil(n / TEAMS)];
  return round % 2 === 1 ? at + 1 : TEAMS - at;
};
const POOL = Array.from({ length: 30 }, (_, i) => ({
  playerId: String(100 + i),
  name: `Player ${String.fromCharCode(65 + i)}${i}`,
  position: i % 2 === 0 ? "RB" : "WR",
  nflTeam: "SF",
  adp: i + 1,
}));

function store(clock: object | null) {
  const setup = { v: 1 };
  const held = new Map<string, string>([["ontheclock.setup.v1", JSON.stringify(setup)]]);
  if (clock !== null) held.set("ontheclock.practice.clock.v1", JSON.stringify(clock));
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
  };
}

/** The practice server: computer teams take the best left; `slow` holds a pick's answer. */
function practiceServer() {
  let drafts = 0;
  let made: { id: string; slot: number }[] = [];
  const sent: { path: string; body: { playerId?: string; pickNo?: number } }[] = [];
  const how = { offline: false, hold: null as Promise<void> | null };
  const left = () => POOL.filter((p) => !made.some((m) => m.id === p.playerId));
  const run = (): void => {
    while (made.length < TOTAL && slotAt(made.length + 1) !== SLOT) {
      made.push({ id: left()[0]!.playerId, slot: slotAt(made.length + 1) });
    }
  };
  const state = (): PracticeState => {
    const picks = made.map((m, i) => ({
      ...POOL.find((p) => p.playerId === m.id)!,
      pickNo: i + 1,
      round: Math.ceil((i + 1) / TEAMS),
      team: m.slot === SLOT ? "You" : `Team ${m.slot}`,
      isYou: m.slot === SLOT,
      kept: false,
      price: null,
    }));
    const n = made.length + 1;
    const complete = n > TOTAL;
    const round = Math.ceil(n / TEAMS);
    return {
      draftId: `practice-${String(drafts).repeat(32)}`,
      slot: SLOT,
      managerId: "m2",
      teams: TEAMS,
      rounds: ROUNDS,
      picksMade: made.length,
      totalPicks: TOTAL,
      complete,
      yourTurn: !complete,
      clock: complete
        ? null
        : { pickNo: n, round, roundPick: n - (round - 1) * TEAMS, slot: SLOT, managerId: "m2" },
      clockTeam: complete ? null : "You",
      recent: picks.slice(-12),
      mine: picks.filter((p) => p.isYou),
      leaguemates: [1, 2, 3, 4].map((slot) => ({
        slot,
        name: slot === SLOT ? "You" : `Team ${slot}`,
        budgetLeft: null,
        spotsLeft: null,
      })),
      notes: [],
      auction: null,
      byHand: false,
      entered: [],
      canUndo: !complete && picks.some((p) => p.isYou),
    };
  };
  const answer = (path: string, body: { playerId?: string; pickNo?: number }) => {
    if (path === "practice") {
      drafts += 1;
      made = [];
      run();
      return { status: 201, body: state() };
    }
    if (path === "players") return { status: 200, body: { players: left(), picksFrom: "sleeper" } };
    if (path === "pick") {
      if (body.pickNo !== made.length + 1) return { status: 409, body: { detail: "made already" } };
      made.push({ id: body.playerId!, slot: SLOT });
      run();
    }
    if (path === "undo") {
      made = made.slice(0, made.map((m) => m.slot).lastIndexOf(SLOT));
    }
    return { status: 200, body: state() };
  };
  const fetch: PracticeFetch = async (url, init) => {
    const path = new URL(url).pathname.split("/").at(-1) ?? "";
    const body = JSON.parse(init.body ?? "{}") as { playerId?: string; pickNo?: number };
    if (init.method === "POST") sent.push({ path, body });
    if (how.offline) throw new Error("offline");
    if (path === "pick" && how.hold !== null) await how.hold;
    const got = answer(path, body);
    return { status: got.status, json: () => Promise.resolve(got.body) };
  };
  return { fetch, sent, how, picks: () => sent.filter((s) => s.path === "pick") };
}

const pass = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
const press = (name: string | RegExp) =>
  act(async () => {
    fireEvent.click(screen.getByRole("button", { name }));
    await vi.advanceTimersByTimeAsync(0);
  });
const strip = () => screen.getByRole("region", { name: "Pick clock" });
const count = () => within(strip()).queryByRole("timer")?.textContent ?? null;
const latest = () =>
  [...document.querySelectorAll(".otp-roll li .otp-name")].map((e) => e.firstChild?.textContent);
const team = () =>
  [...document.querySelectorAll('[aria-label="Your team"] .otp-name')].map(
    (e) => e.firstChild?.textContent,
  );
let hidden = false;
const hide = (on: boolean) =>
  act(() => {
    hidden = on;
    document.dispatchEvent(new Event("visibilitychange"));
  });

const CLOCK = { seconds: 30, oneAtATime: true };
async function open(clock: object | null = CLOCK, tags: readonly PlayerTag[] = []) {
  const [server, storage] = [practiceServer(), store(clock)];
  const page = () => (
    <PracticeApp
      serverUrl={BASE}
      storage={storage}
      fetch={server.fetch}
      loadTags={() => Promise.resolve(tags)}
      createClient={() => ({
        start: () => undefined,
        stop: () => undefined,
        retry: () => undefined,
      })}
    />
  );
  const drawn = render(page());
  await pass(100);
  await press(/^Start the/);
  await pass(0);
  return { ...server, storage, page, drawn };
}

beforeAll(async () => {
  await loadPanel();
});
beforeEach(() => {
  hidden = false;
  vi.useFakeTimers();
  vi.spyOn(document, "visibilityState", "get").mockImplementation(() =>
    hidden ? "hidden" : "visible",
  );
  window.scrollTo = () => undefined;
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("a practice draft with a pick clock", () => {
  it("shows the first pick, then counts on the person's turn and says so", async () => {
    await open();
    expect(strip().textContent).toContain("Team 1 is picking");
    expect(count()).toBeNull();
    // The player whose pick is still to come is in the list, and nobody can be drafted yet.
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: "Draft Player A0" }).disabled,
    ).toBe(true);
    await pass(3_100);
    expect(strip().textContent).toContain("You're on the clock");
    expect(screen.queryByRole("button", { name: "Draft Player A0" })).toBeNull();
    expect(
      screen.getByRole<HTMLButtonElement>("button", { name: "Draft Player B1" }).disabled,
    ).toBe(false);
    const at = count();
    await pass(5_000);
    expect([at, count()]).not.toContain(null);
    expect(within(strip()).getByRole("status").textContent).toMatch(/^Your turn\. \d+ seconds/);
    await pass(16_000);
    expect(strip().dataset.low).toBe("true");
    expect(within(strip()).getByRole("status").textContent).toBe("10 seconds");
  });

  it("takes the next player who fits when the time runs out, once, and says it", async () => {
    const { picks } = await open();
    await press("Skip to my turn");
    await pass(29_000);
    expect(picks()).toHaveLength(0);
    await pass(1_500);
    expect(picks().map((p) => p.body)).toEqual([{ playerId: "101", pickNo: 2 }]);
    expect(screen.getAllByText("Time ran out: Player B1 was taken for you.")).not.toHaveLength(0);
    expect(team()).toEqual(["Player B1"]);
    expect(latest()).toEqual(["Player B1", "Player A0"]);
    await pass(30_000);
    expect(picks()).toHaveLength(1);
  });

  it("takes the first of the person's own list instead, when they have one", async () => {
    const { picks } = await open(CLOCK, [
      { playerId: "sleeper:115", tag: "target", note: "", place: 1 },
      { playerId: "sleeper:120", tag: "watch", note: "", place: 0 },
    ]);
    await press("Skip to my turn");
    await pass(30_500);
    expect(picks().map((p) => p.body.playerId)).toEqual(["120"]);
  });

  it("makes one pick when the person taps in the last moment", async () => {
    const server = await open();
    let arrive: () => void = () => undefined;
    server.how.hold = new Promise((done) => (arrive = done));
    await press("Skip to my turn");
    await pass(29_800);
    await press("Draft Player D3");
    await pass(4_000);
    void act(() => arrive());
    await pass(100);
    expect(server.picks().map((p) => p.body.playerId)).toEqual(["103"]);
    expect(team()).toEqual(["Player D3"]);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(/Time ran out/)).toBeNull();
  });

  it("drops a tap for a turn that is over without an error", async () => {
    const server = await open();
    await press("Skip to my turn");
    // The same draft in another tab has made this pick.
    await server.fetch(`${BASE}/api/v1/practice/x/pick`, {
      method: "POST",
      headers: {},
      body: JSON.stringify({ playerId: "105", pickNo: 2 }),
    });
    await press("Draft Player D3");
    await pass(100);
    expect(team()).toEqual(["Player F5"]);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("waits while the tab is hidden, and until the person goes on", async () => {
    const { picks } = await open();
    await press("Skip to my turn");
    await pass(10_000);
    await hide(true);
    await pass(600_000);
    await hide(false);
    await pass(60_000);
    expect(strip().textContent).toContain("Paused while you were away");
    expect(count()).toBe("0:20");
    expect(picks()).toHaveLength(0);
    await press("Go on");
    await pass(5_000);
    expect(count()).toBe("0:15");
  });

  it("makes no pick when a phone wakes after the time was up", async () => {
    const { picks } = await open();
    await press("Skip to my turn");
    await pass(5_000);
    vi.setSystemTime(Date.now() + 3_600_000);
    await pass(1_000);
    expect(strip().textContent).toContain("Paused while you were away");
    expect(count()).toBe("0:25");
    expect(picks()).toHaveLength(0);
  });

  it("pauses in the middle of the others' picks, and goes on from there", async () => {
    await open();
    await press("Skip to my turn");
    await press("Draft Player B1");
    await pass(3_100);
    await press("Pause");
    const seen = latest();
    expect(seen.length).toBeLessThan(6);
    await pass(60_000);
    expect(latest()).toEqual(seen);
    await press("Go on");
    await pass(3_100);
    expect(latest().length).toBeGreaterThan(seen.length);
  });

  it("has a pick in every place or in none", async () => {
    await open();
    await press("Skip to my turn");
    await press("Draft Player B1");
    const heading = () => document.querySelector("#otp-turn")?.textContent ?? "";
    for (let shown = 2; shown < 6; shown += 1) {
      const names = latest();
      const rail = [...document.querySelectorAll('[aria-label="Latest picks"] .otp-name')];
      expect(rail.map((e) => e.firstChild?.textContent)).toEqual(names);
      for (const name of names) {
        expect(screen.queryByRole("button", { name: `Draft ${name}` })).toBeNull();
      }
      expect(heading()).toContain(`(${names.length + 1} overall)`);
      await pass(3_000);
      if (count() !== null) break;
    }
    await press(/^(Skip to my turn|Pause)$/);
    expect(document.querySelector(".otp-roll")).toBeNull();
  });

  it("gives an undone turn all its time, also after the time ran out", async () => {
    await open();
    await press("Skip to my turn");
    await pass(30_500);
    await press("Undo your pick of Player B1");
    await pass(0);
    expect(count()).toBe("0:30");
    expect(team()).toEqual([]);
    expect(screen.queryByText(/Time ran out/)).toBeNull();
  });

  it("stops when the server can't be reached, and asks again after Go on", async () => {
    const server = await open();
    await press("Skip to my turn");
    server.how.offline = true;
    await pass(31_000);
    await pass(60_000);
    expect(strip().textContent).toContain("Paused: the connection was lost");
    expect(server.picks()).toHaveLength(0);
    server.how.offline = false;
    await press("Go on");
    await pass(1_000);
    expect(server.picks()).toHaveLength(1);
  });

  it("shows the draft's last picks before its end, with the time in the report, and keeps the choice", async () => {
    const { storage } = await open();
    for (const [name, wait] of [
      ["Player B1", 4_000],
      ["Player G6", 8_000],
    ] as const) {
      await press("Skip to my turn");
      await pass(wait);
      await press(`Draft ${name}`);
    }
    await press("Skip to my turn");
    await pass(30_500);
    // Two computer picks are left: the end is not on the page yet.
    expect(screen.queryByRole("heading", { name: "Draft complete" })).toBeNull();
    screen.getByRole("button", { name: "Skip to the end" });
    for (let i = 0; i < 3; i += 1) await pass(3_100);
    screen.getByRole("heading", { name: "Draft complete" });
    screen.getByText(
      "You used 14 seconds a pick on average, 30 at most. The clock ran out once, in round 3.",
    );
    expect(screen.queryByRole("region", { name: "Pick clock" })).toBeNull();
    await press("Draft again");
    await pass(0);
    expect(strip().textContent).toContain("Team 1 is picking");
    expect(storage.getItem("ontheclock.practice.clock.v1")).toContain('"seconds":30');
  });

  it("comes back paused after a reload, with the time that was left", async () => {
    const { drawn, page } = await open();
    await press("Skip to my turn");
    await pass(12_000);
    void act(() => void window.dispatchEvent(new Event("pagehide")));
    drawn.unmount();
    await pass(100_000);
    render(page());
    await pass(100);
    expect(strip().textContent).toContain("Paused while you were away");
    expect(count()).toBe("0:18");
  });
});

describe("a practice draft without one", () => {
  it("is as it was: no strip, and every pick at once", async () => {
    await open(null);
    expect(screen.queryByRole("region", { name: "Pick clock" })).toBeNull();
    screen.getByRole("button", { name: "Draft Player B1" });
    expect(document.querySelector(".otp-roll")).toBeNull();
  });

  it("can still show the others one at a time, with no count on the person's turn", async () => {
    const { picks } = await open({ seconds: null, oneAtATime: true });
    expect(strip().textContent).toContain("Team 1 is picking");
    await pass(3_100);
    expect(strip().textContent).toContain("Round 1, pick 2");
    await pass(600_000);
    expect(picks()).toHaveLength(0);
  });
});

describe("the choice on the setup", () => {
  it("sets the others to one at a time with a clock, and says nothing by hand", async () => {
    render(<PracticeApp serverUrl={BASE} storage={store(null)} fetch={practiceServer().fetch} />);
    await pass(100);
    const clock = screen.getByLabelText<HTMLSelectElement>("Pick clock");
    const others = screen.getByLabelText<HTMLSelectElement>("Other teams pick");
    expect([clock.value, others.value]).toEqual(["", "all"]);
    void act(() => void fireEvent.change(clock, { target: { value: "60" } }));
    expect(others.value).toBe("one");
    void act(() => void fireEvent.change(others, { target: { value: "all" } }));
    expect(clock.value).toBe("60");
    void act(() => void fireEvent.click(screen.getByLabelText("I enter every pick")));
    expect(screen.queryByLabelText("Pick clock")).toBeNull();
  });
});
