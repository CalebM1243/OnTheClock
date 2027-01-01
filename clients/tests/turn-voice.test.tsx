/** The voice that says it is your turn and names the best player (#3270). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DraftStore } from "../src/core/state";
import type { TurnSignal } from "../src/core/turn-signal";
import { NAME_WAIT_MS, TurnVoice } from "../src/core/turn-voice";
import type { AdviceView, BestPick, ClockView, PanelView } from "../src/core/view";
import type { TextStore } from "../src/dashboard/remembered";
import { demoMessages } from "../src/demo/scenario";
import { LivePanel } from "../src/ui/LivePanel";
import { demo } from "./helpers";

function best(over: Partial<BestPick> = {}): BestPick {
  return {
    playerId: "a",
    name: "Al Back",
    position: "RB",
    tossUp: null,
    level: [],
    ...over,
  } as BestPick;
}

function view(
  clock: Partial<ClockView>,
  advice: Partial<AdviceView> = {},
  tone = "live",
): PanelView {
  return {
    connection: { tone },
    boardBehind: false,
    clock: { mode: "mine", headline: "", secondsLeft: 45, turn: "pick-7", ...clock },
    advice: { fresh: true, pending: null, best: best(), listed: [], landed: null, ...advice },
  } as unknown as PanelView;
}

const waiting = (picksBefore: number) => view({ mode: "waiting", picksBefore });
const STILL = { pending: "working" } as const;
const say = (voice: TurnVoice, v: PanelView, signal: TurnSignal | null = null, now = 0) =>
  voice.observe(v, signal, now);

describe("two picks away", () => {
  it("is said once for each turn that comes", () => {
    const voice = new TurnVoice();
    expect(say(voice, waiting(3))).toBeNull();
    expect(say(voice, waiting(2))).toEqual({ say: "You're up in two picks." });
    expect(say(voice, waiting(1))).toBeNull();
    expect(say(voice, waiting(9))).toBeNull();
    expect(say(voice, waiting(1))).toEqual({ say: "You're up in one pick." });
  });
});

describe("on the clock", () => {
  const clockSentence = { say: "You're on the clock. Best pick: Al Back, running back." };

  it("names the best pick once", () => {
    const voice = new TurnVoice();
    expect(say(voice, view({}), "start")).toEqual(clockSentence);
    expect(say(voice, view({ secondsLeft: 44 }))).toBeNull();
  });

  it("waits for the advice to settle and says the last name", () => {
    const voice = new TurnVoice();
    expect(say(voice, view({}, STILL), "start", 0)).toBeNull();
    expect(say(voice, view({}, STILL), null, 2000)).toBeNull();
    const later = view({}, { best: best({ name: "Cy End", position: "TE" }) });
    expect(say(voice, later, null, 3000)).toEqual({
      say: "You're on the clock. Best pick: Cy End, tight end.",
    });
    expect(say(voice, view({}), null, 3500)).toBeNull();
  });

  it("waits four seconds at most", () => {
    const voice = new TurnVoice();
    say(voice, view({}, STILL), "start", 0);
    expect(say(voice, view({}, STILL), null, NAME_WAIT_MS - 1)).toBeNull();
    expect(say(voice, view({}, STILL), null, NAME_WAIT_MS)).toEqual(clockSentence);
  });

  it("names nobody from advice for an earlier board", () => {
    const voice = new TurnVoice();
    say(voice, view({}, { fresh: false }), "start", 0);
    expect(say(voice, view({}, { fresh: false }), null, NAME_WAIT_MS)).toEqual({
      say: "You're on the clock.",
    });
  });

  it("names at most three in a toss-up", () => {
    const listed = ["b", "c", "d"].map((id) => ({ playerId: id, name: id.toUpperCase() }));
    const advice = {
      best: best({ tossUp: "Toss-up with B and C", level: ["b", "c", "d"] }),
      listed: listed as unknown as AdviceView["listed"],
    };
    expect(say(new TurnVoice(), view({}, advice), "start")).toEqual({
      say: "You're on the clock. Toss-up: Al Back, B and C.",
    });
  });

  it("names the nomination in an auction", () => {
    const nominate = view({ headline: "Your turn to nominate", secondsLeft: null });
    expect(say(new TurnVoice(), nominate, "start")).toEqual({ say: "Your turn to nominate." });
  });

  it("says nothing of a pick made while it waited", () => {
    const voice = new TurnVoice();
    say(voice, view({}, STILL), "start", 0);
    expect(say(voice, view({ mode: "waiting", picksBefore: 9 }), null, 1000)).toBeNull();
    expect(say(voice, view({ turn: "pick-20" }), null, 9000)).toBeNull();
  });

  it("is cut off when the pick lands, or the line is lost", () => {
    for (const gone of [
      view({ mode: "waiting", picksBefore: 9 }),
      view({}, { landed: {} as AdviceView["landed"] }),
      view({}, {}, "busy"),
    ]) {
      const voice = new TurnVoice();
      say(voice, view({}), "start");
      expect(say(voice, gone)).toBe("hush");
      expect(say(voice, gone)).toBeNull();
    }
  });
});

describe("ten seconds left", () => {
  it("is said once", () => {
    const voice = new TurnVoice();
    say(voice, view({}), "start");
    expect(say(voice, view({ secondsLeft: 10 }), "low")).toEqual({ say: "Ten seconds left." });
    expect(say(voice, view({ secondsLeft: 9 }))).toBeNull();
  });

  it("joins a sentence still waiting", () => {
    const voice = new TurnVoice();
    say(voice, view({ secondsLeft: 12 }, STILL), "start", 0);
    expect(say(voice, view({ secondsLeft: 10 }, STILL), "low", 2000)).toEqual({
      say: "You're on the clock. Best pick: Al Back, running back. Ten seconds left.",
    });
  });
});

describe("the menu", () => {
  const spoken: string[] = [];
  const cancel = vi.fn();
  class Store implements TextStore {
    readonly data = new Map<string, string>();
    getItem = (key: string): string | null => this.data.get(key) ?? null;
    setItem = (key: string, value: string): void => void this.data.set(key, value);
  }

  beforeEach(() => {
    spoken.length = 0;
    cancel.mockClear();
    vi.stubGlobal(
      "SpeechSynthesisUtterance",
      class {
        constructor(readonly text: string) {}
      },
    );
    vi.stubGlobal("speechSynthesis", {
      cancel,
      speak: (u: { text: string }) => spoken.push(u.text),
    });
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  async function panel(storage: TextStore) {
    const store = new DraftStore();
    const page = render(
      <LivePanel
        store={store}
        slot={7}
        turnSignal={{ storage }}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
      />,
    );
    await act(() => {
      for (const message of demoMessages(demo({ picksMade: 30, slot: 7 }))) {
        store.dispatch({ kind: "message", message, heardAt: Date.now() });
      }
    });
    return page;
  }

  it("is off until chosen, says a sample, and is kept", async () => {
    const storage = new Store();
    await panel(storage);
    const box = screen.getByLabelText<HTMLInputElement>("Voice");
    expect(box.checked).toBe(false);
    expect(spoken).toEqual([]);
    fireEvent.click(box);
    expect(spoken).toEqual(["This is how your turn will sound."]);
    expect(storage.getItem("ontheclock.turnsignal.v1")).toContain('"voice":true');
  });

  it("keeps an old choice of buzz and sound", async () => {
    const storage = new Store();
    storage.setItem("ontheclock.turnsignal.v1", '{"buzz":false,"sound":true}');
    await panel(storage);
    expect(screen.getByLabelText<HTMLInputElement>("Sound").checked).toBe(true);
    expect(screen.getByLabelText<HTMLInputElement>("Voice").checked).toBe(false);
  });

  it("is not offered where the browser cannot speak", async () => {
    vi.stubGlobal("speechSynthesis", undefined);
    await panel(new Store());
    expect(screen.queryByLabelText("Voice")).toBeNull();
  });
});
