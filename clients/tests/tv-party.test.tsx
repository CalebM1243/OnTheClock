// The draft party TV: the round summary, sound and the break (issue #2717).
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DraftState, DraftStore } from "../src/core/state";
import { BigScreen, CARD_MS as BIG_CARD_MS } from "../src/dashboard/BigScreen";
import { dueKey as bigDue, recapOf as bigRecap, startsOf } from "../src/dashboard/big-screen-recap";
import { parseDraft } from "../src/host/keep";
import { type Draft, endBreak, enter, newDraft, pause, startBreak, undo } from "../src/host/model";
import { dueKey, recapOf } from "../src/host/tv-recap";
import { CARD_MS, TvView } from "../src/host/TvView";
import { longestRun, positionCounts, SUMMARY_MS } from "../src/site/tv-round";
import { loadSound, pickWords, TV_SOUND_KEY, VOICE_AFTER_MS } from "../src/site/tv-sound";
import { demoState, NOW } from "./helpers";

const chime = vi.fn();
const chimeAtTap = vi.fn();
vi.mock("../src/ui/TurnAlert", () => ({
  chime: () => void chime(),
  chimeAtTap: () => void chimeAtTap(),
}));

const spoken: string[] = [];
beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("SpeechSynthesisUtterance", function (this: { text: string }, text: string) {
    this.text = text;
  });
  window.speechSynthesis = {
    speak: (said: { text: string }) => void spoken.push(said.text),
    cancel: () => undefined,
  } as unknown as SpeechSynthesis;
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  spoken.length = 0;
  chime.mockClear();
  chimeAtTap.mockClear();
});

const memory = (sound?: object) => {
  const data = new Map<string, string>();
  if (sound !== undefined) data.set(TV_SOUND_KEY, JSON.stringify(sound));
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
  };
};

const names = (count: number): string[] => Array.from({ length: count }, (_, at) => `Side ${at}`);

const fresh = (teams = 8, seconds = 0): Draft =>
  newDraft(
    {
      teams: names(teams),
      rounds: 3,
      snake: true,
      lineup: { QB: 1, RB: 1, WR: 1, TE: 0, FLEX: 0, K: 0, DEF: 0, BN: 0 },
      seconds,
    },
    0,
  );

const POSITIONS = ["RB", "WR", "WR", "WR", "TE", "QB"];
/** `count` picks in order, a made-up player each. */
function picked(draft: Draft, count: number, from = 1): Draft {
  let out = draft;
  for (let n = from; n < from + count; n += 1) {
    const position = POSITIONS[n % POSITIONS.length]!;
    const player = { id: String(n), name: `Made Up${n}`, position, team: "CHI" };
    out = enter(out, n, player, false, 0);
  }
  return out;
}

const summary = () => screen.queryByRole("region", { name: /Round \d is done/ });
const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

/** A TV that hears each change to the draft. */
function tv(first: Draft, storage = memory()) {
  const view = render(<TvView draft={first} now={() => 0} storage={storage} />);
  const show = async (draft: Draft) => {
    view.rerender(<TvView draft={draft} now={() => 0} storage={storage} />);
    await wait(0);
  };
  return { show };
}

describe("the round summary", () => {
  it("counts positions and names a run of three or more", () => {
    const recap = recapOf(picked(fresh(), 8), 1);
    expect(positionCounts(recap.picks)[0]).toEqual(["WR", 5]);
    expect(longestRun(recap.picks)).toBe("3 receivers in a row");
    expect(longestRun(recap.picks.slice(0, 2))).toBeNull();
  });

  it.each([8, 12, 14])("covers the whole round of %i teams, and who is next", (teams) => {
    const draft = picked(fresh(teams), teams);
    expect(dueKey(draft)).toBe("round 1");
    const recap = recapOf(draft, 1);
    expect(recap.picks).toHaveLength(teams);
    expect(recap.next[0]).toBe(`Side ${teams - 1}`);
    expect(recap.firsts).toEqual([]);
  });

  it("names a position first taken after the first round", () => {
    let draft = picked(fresh(), 8);
    draft = enter(draft, 9, { id: "90", name: "Kay Kick", position: "K", team: null }, false, 0);
    expect(recapOf(draft, 2).firsts).toEqual(["First kicker: Kay Kick, Side 7"]);
  });

  it("comes after the card, leaves, and never covers the next pick", async () => {
    const { show } = tv(picked(fresh(), 7));
    await show(picked(fresh(), 8));
    expect(summary()).toBeNull();
    await wait(CARD_MS);
    expect(summary()).not.toBeNull();
    await wait(SUMMARY_MS);
    expect(summary()).toBeNull();
  });

  it("goes at the next pick, comes back after an undo and redo", async () => {
    const { show } = tv(picked(fresh(), 7));
    const round = picked(fresh(), 8);
    await show(round);
    await wait(CARD_MS);
    await show(picked(round, 1, 9));
    expect(summary()).toBeNull();
    await show(round);
    await show(undo(round, 0));
    await wait(CARD_MS);
    expect(summary()).toBeNull();
    await show(round);
    await wait(CARD_MS);
    expect(summary()).not.toBeNull();
    await show(undo(round, 0));
    expect(summary()).toBeNull();
  });

  it("skips a round long gone when picks arrive at once, and shows the newest only", async () => {
    const { show } = tv(picked(fresh(), 2), memory({ chime: true, voice: true }));
    fireEvent.click(screen.getByRole("button", { name: "Press to turn sound on again" }));
    spoken.length = 0;
    await show(picked(fresh(), 17));
    await wait(CARD_MS + VOICE_AFTER_MS);
    expect(summary()).toBeNull();
    expect(chime).toHaveBeenCalledTimes(1);
    expect(spoken).toEqual([expect.stringContaining("Made Up17")]);
  });

  it("is not shown to a screen opened on a round already done", async () => {
    tv(picked(fresh(), 8));
    await wait(CARD_MS);
    expect(summary()).toBeNull();
  });

  it("closes the draft with everyone's first three, then the teams", async () => {
    const { show } = tv(picked(fresh(), 23));
    await show(picked(fresh(), 24));
    await wait(CARD_MS);
    expect(screen.getByRole("region", { name: "The draft is over" }).textContent).toContain(
      "Made Up1",
    );
    await wait(SUMMARY_MS);
    expect(screen.queryByRole("region", { name: "The draft is over" })).toBeNull();
    expect(document.querySelector(".oth-teams")).not.toBeNull();
  });
});

describe("the sound", () => {
  const next = async (show: (draft: Draft) => Promise<void>) => {
    await show(picked(fresh(), 1));
    await wait(VOICE_AFTER_MS);
  };

  it("is off until asked for", async () => {
    expect(loadSound(memory())).toEqual({ chime: false, voice: false });
    const { show } = tv(fresh());
    await next(show);
    expect(chime).not.toHaveBeenCalled();
    expect(spoken).toEqual([]);
  });

  it("plays at once when turned on, and for each pick", async () => {
    const storage = memory();
    const { show } = tv(fresh(), storage);
    fireEvent.click(screen.getByRole("checkbox", { name: "Chime" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Voice" }));
    expect(chimeAtTap).toHaveBeenCalled();
    spoken.length = 0;
    await next(show);
    expect(chime).toHaveBeenCalledTimes(1);
    expect(spoken).toEqual(["With the 1st pick, Side 0 takes Made Up1, wide receiver, Bears"]);
    expect(loadSound(storage)).toEqual({ chime: true, voice: true });
    fireEvent.click(screen.getByRole("button", { name: "Test" }));
    expect(spoken.at(-1)).toBe("This is how a pick will sound");
  });

  it("stays silent after a reload until pressed", async () => {
    const { show } = tv(fresh(), memory({ chime: true, voice: true }));
    await next(show);
    expect(chime).not.toHaveBeenCalled();
    expect(spoken).toEqual([]);
    expect(screen.getByRole("button", { name: "Press to turn sound on again" })).toBeTruthy();
  });

  it("reads ordinals and an auction's price", () => {
    const pick = { team: "Aces", name: "Al", position: null, club: null };
    expect(pickWords({ ...pick, no: 11 })).toBe("With the 11th pick, Aces takes Al");
    expect(pickWords({ ...pick, no: 22 })).toBe("With the 22nd pick, Aces takes Al");
    expect(pickWords({ ...pick, no: 3, price: 20 })).toBe("Aces takes Al, for 20 dollars");
  });
});

describe("the break", () => {
  it("stops the clock, counts down, and a pick ends it", () => {
    const running = fresh(8, 90);
    const away = startBreak(running, 5, 0);
    expect(away.clock.endsAt).toBeNull();
    expect(parseDraft(JSON.stringify(away))?.recess).toEqual(away.recess);
    tv(away);
    expect(screen.getByRole("timer", { name: "Break left" }).textContent).toBe("5:00");
    const back = picked(away, 1);
    expect(back.recess).toBeNull();
    expect(back.clock.endsAt).not.toBeNull();
    expect(endBreak(back, 0)).toBe(back);
  });

  it("takes the screen from a round summary", async () => {
    const { show } = tv(picked(fresh(), 7));
    await show(picked(fresh(), 8));
    await wait(CARD_MS);
    await show(startBreak(picked(fresh(), 8), 5, 0));
    expect(summary()).toBeNull();
    expect(screen.getByRole("timer", { name: "Break left" })).toBeTruthy();
  });

  it("resumes the clock it stopped, and not one already paused", () => {
    expect(endBreak(startBreak(fresh(8, 90), 5, 0), 0).clock.endsAt).not.toBeNull();
    const paused = pause(fresh(8, 90), 0);
    expect(endBreak(startBreak(paused, 5, 0), 0).clock.left).not.toBeNull();
  });
});

describe("the big screen", () => {
  const all = demoState({ picksMade: 24 });
  const snapshot = all.live!.snapshot;

  it("sums up a finished round from public picks", () => {
    expect(bigDue(snapshot)).toBe("round 2");
    const recap = bigRecap(snapshot, 2);
    expect(recap.picks).toHaveLength(snapshot.context.settings.teams);
    expect(recap.firsts).toBeUndefined();
    expect(startsOf(snapshot).every((team) => team.picks.length <= 3)).toBe(true);
  });

  it("shows it after the last card of the round, with nothing of the person's", async () => {
    const cut = (n: number): DraftState => ({
      ...all,
      live: { ...all.live!, snapshot: { ...snapshot, picks: snapshot.picks.slice(0, n) } },
    });
    const listeners: ((state: DraftState) => void)[] = [];
    const store = {
      state: cut(23),
      subscribe: (listener: (state: DraftState) => void) => {
        listeners.push(listener);
        return () => undefined;
      },
    } as unknown as DraftStore;
    render(<BigScreen store={store} onClose={() => undefined} now={() => NOW} />);
    void act(() => listeners.forEach((listener) => listener(cut(24))));
    await wait(BIG_CARD_MS);
    const shown = summary()!;
    expect(shown.textContent).not.toMatch(/Target|Avoid|steal|reach|advice/i);
  });
});
