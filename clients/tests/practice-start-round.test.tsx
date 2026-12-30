/** Practice from round 4, 7 or 10 (#3235): the choice, what is sent, and what it says after. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PracticeState } from "../src/practice/load";
import { DEFAULT_SETTINGS, type PracticeSettings } from "../src/practice/load";
import {
  drillKind,
  kindOfSettings,
  loadPast,
  rememberPast,
  pastOf,
} from "../src/practice/past-list";
import {
  PickedForYou,
  StartRound,
  typedRounds,
  useFilling,
  withStart,
} from "../src/practice/start-round";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const league: PracticeSettings = { ...DEFAULT_SETTINGS, sleeperLeague: "1" };

describe("what is sent", () => {
  it("adds nothing for round 1 or a draft too short for the choice", () => {
    expect(withStart(DEFAULT_SETTINGS, 1, "plan", 15)).toBe(DEFAULT_SETTINGS);
    expect(withStart(DEFAULT_SETTINGS, 10, "advice", 9)).toBe(DEFAULT_SETTINGS);
  });

  it("sends the round, and My plan only in a league", () => {
    expect(withStart(league, 7, "plan", 15)).toEqual({ ...league, startRound: 7, early: "plan" });
    expect(withStart(DEFAULT_SETTINGS, 7, "plan", 15)).toEqual({
      ...DEFAULT_SETTINGS,
      startRound: 7,
    });
  });

  it("counts a round for each spot of typed settings", () => {
    expect(typedRounds(DEFAULT_SETTINGS)).toBe(15);
    expect(typedRounds({ ...DEFAULT_SETTINGS, lineup: "sf", bench: 0, kicker: false })).toBe(9);
    expect(typedRounds({ ...DEFAULT_SETTINGS, slots: { QB: 1, BN: 4 } })).toBe(5);
  });

  it("keeps a part draft apart from whole ones, and the league's key unchanged", () => {
    const part = { ...league, startRound: 7 as const };
    expect(kindOfSettings(part)).toBe("sleeper:1");
    expect(drillKind(part)).toBe("sleeper:1 from 7");
    expect(drillKind(league)).toBe("sleeper:1");
    expect(drillKind({ ...DEFAULT_SETTINGS, startRound: 4 })).toBe(
      `${kindOfSettings(DEFAULT_SETTINGS)} from 4`,
    );
  });
});

describe("the choice", () => {
  const base = { from: 1 as const, early: "advice" as const, onEarly: () => undefined };

  it("offers only the rounds the draft has, and nothing when there is no choice", () => {
    render(<StartRound {...base} rounds={8} league={false} onFrom={() => undefined} />);
    expect([...screen.getByRole("combobox").children].map((o) => o.textContent)).toEqual([
      "1",
      "4",
      "7",
    ]);
    cleanup();
    const short = render(
      <StartRound {...base} rounds={3} league={false} onFrom={() => undefined} />,
    );
    expect(short.container.textContent).toBe("");
  });

  it("asks who picks before a later round in a league", () => {
    const onFrom = vi.fn();
    render(<StartRound {...base} rounds={0} league onFrom={onFrom} />);
    expect(screen.queryByText("Picked for you by")).toBeNull();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "10" } });
    expect(onFrom).toHaveBeenCalledWith(10);
    cleanup();
    render(<StartRound {...base} from={4} rounds={15} league onFrom={onFrom} />);
    expect(screen.getByText("Picked for you by")).toBeTruthy();
  });
});

const draft = (more: Partial<PracticeState>): PracticeState =>
  ({
    draftId: `practice-${"0".repeat(32)}`,
    teams: 12,
    rounds: 15,
    slot: 3,
    auction: null,
    yourTurn: true,
    clock: { pickNo: 75, round: 7, roundPick: 3, slot: 3, managerId: "3" },
    mine: [],
    ...more,
  }) as PracticeState;

describe("after the start", () => {
  it("says on the first turn what was picked, and no later", () => {
    const view = render(<PickedForYou draft={draft({ startRound: 7 })} />);
    expect(view.container.textContent).toBe("Rounds 1 to 6 were picked for you.");
    view.rerender(<PickedForYou draft={draft({ startRound: 4 })} />);
    expect(view.container.textContent).toBe("");
    view.rerender(<PickedForYou draft={draft({})} />);
    expect(view.container.textContent).toBe("");
  });

  it("keeps the round and the count with the finished draft", () => {
    const report = { grade: "B", powerRank: 4, playoffs: 0.5 } as Parameters<typeof pastOf>[1];
    const kept = pastOf(draft({ startRound: 7, pickedForYou: 6 }), report, null, 1);
    expect([kept.from, kept.picked]).toEqual([7, 6]);
    const map = new Map<string, string>();
    const storage = {
      getItem: (k: string) => map.get(k) ?? null,
      setItem: (k: string, v: string) => void map.set(k, v),
      removeItem: (k: string) => void map.delete(k),
    };
    rememberPast(storage, kept);
    expect(loadPast(storage)[0]).toMatchObject({ from: 7, picked: 6 });
  });

  it("names the round being picked while the start waits", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = {
      baseUrl: "https://x.test",
      token: "t",
      fetch: () => Promise.resolve({ status: 200, json: () => Promise.resolve({ round: 3 }) }),
    };
    function Says(props: { readonly on: boolean }) {
      return <p>{useFilling(api, props.on) ?? "idle"}</p>;
    }
    const view = render(<Says on />);
    expect(view.container.textContent).toBe("Picking the early rounds for you…");
    await vi.advanceTimersByTimeAsync(800);
    await waitFor(() => expect(view.container.textContent).toBe("Picking round 3 for you…"));
    view.rerender(<Says on={false} />);
    expect(view.container.textContent).toBe("idle");
  });
});
