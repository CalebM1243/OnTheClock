/** The tab says it's your pick, with a buzz and a sound if asked (#1346). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TurnSignaler, turnTitle } from "../src/core/turn-signal";
import type { ClockView, PanelView } from "../src/core/view";
import { DraftStore } from "../src/core/state";
import { demoMessages } from "../src/demo/scenario";
import { LivePanel } from "../src/ui/LivePanel";
import type { TextStore } from "../src/dashboard/remembered";
import { demo } from "./helpers";

class Store implements TextStore {
  private readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function view(clock: Partial<ClockView> | null, tone = "live", behind = false): PanelView {
  return {
    connection: { tone },
    boardBehind: behind,
    clock:
      clock === null
        ? null
        : { mode: "mine", headline: "", sub: "", secondsLeft: 45, turn: "pick-7", ...clock },
  } as unknown as PanelView;
}

const waiting = (picksBefore: number): Partial<ClockView> => ({ mode: "waiting", picksBefore });

describe("the tab title", () => {
  it("says it's your pick, with the time in steps of 5 seconds", () => {
    expect(turnTitle(view({ secondsLeft: 44 }), "Handcuff")).toBe("Your pick! 0:40 - Handcuff");
    expect(turnTitle(view({ secondsLeft: 40 }), "Handcuff")).toBe("Your pick! 0:40 - Handcuff");
    expect(turnTitle(view({ secondsLeft: 3 }), "Handcuff")).toBe("Your pick! - Handcuff");
    expect(turnTitle(view({ secondsLeft: null }), "Handcuff")).toBe("Your pick! - Handcuff");
  });

  it("counts picks away from three", () => {
    expect(turnTitle(view(waiting(4)), "Handcuff")).toBe("Handcuff");
    expect(turnTitle(view(waiting(3)), "Handcuff")).toBe("3 picks away - Handcuff");
    expect(turnTitle(view(waiting(1)), "Handcuff")).toBe("1 pick away - Handcuff");
  });

  it("names an auction nomination", () => {
    const nominate = view({ headline: "Your turn to nominate", secondsLeft: null });
    expect(turnTitle(nominate, "Handcuff")).toBe("Your turn to nominate - Handcuff");
  });

  it("never says your pick when the connection is lost or the board is behind", () => {
    expect(turnTitle(view({}, "problem"), "Handcuff")).toBe("Handcuff");
    expect(turnTitle(view({}, "busy"), "Handcuff")).toBe("Handcuff");
    expect(turnTitle(view({}, "live", true), "Handcuff")).toBe("Handcuff");
    expect(turnTitle(view(null), "Practice")).toBe("Practice");
  });
});

describe("the signals", () => {
  it("gives one at the start of a turn and one at 10 seconds", () => {
    const s = new TurnSignaler();
    expect(s.observe(view(waiting(1)))).toBeNull();
    expect(s.observe(view({ secondsLeft: 45 }))).toBe("start");
    expect(s.observe(view({ secondsLeft: 44 }))).toBeNull();
    expect(s.observe(view({ secondsLeft: 11 }))).toBeNull();
    expect(s.observe(view({ secondsLeft: 10 }))).toBe("low");
    expect(s.observe(view({ secondsLeft: 9 }))).toBeNull();
  });

  it("gives none for a turn that had already begun when the page opened", () => {
    const s = new TurnSignaler();
    expect(s.observe(view({ secondsLeft: 30 }))).toBeNull();
    expect(s.observe(view({ secondsLeft: 5 }))).toBeNull();
    expect(s.observe(view(waiting(9)))).toBeNull();
    expect(s.observe(view({ turn: "pick-20" }))).toBe("start");
  });

  it("does not signal the same turn twice after a reconnect", () => {
    const s = new TurnSignaler();
    s.observe(view(waiting(1)));
    expect(s.observe(view({}))).toBe("start");
    expect(s.observe(view({}, "busy"))).toBeNull();
    expect(s.observe(view({}))).toBeNull();
  });

  it("signals a turn that began while the line was down", () => {
    const s = new TurnSignaler();
    s.observe(view(waiting(2)));
    s.observe(view(waiting(2), "problem"));
    expect(s.observe(view({ secondsLeft: 8 }))).toBe("start");
    expect(s.observe(view({ secondsLeft: 7 }))).toBeNull(); // not twice in a row
  });

  it("gives no second signal when the pick is made first", () => {
    const s = new TurnSignaler();
    s.observe(view(waiting(1)));
    s.observe(view({ secondsLeft: 40 }));
    expect(s.observe(view(waiting(9)))).toBeNull();
  });

  it("waits until a team is known", () => {
    const s = new TurnSignaler();
    expect(s.observe(view({ mode: "waiting" }))).toBeNull();
    expect(s.observe(view({}))).toBeNull(); // under way when the team became known
  });
});

describe("Tell me when I'm up", () => {
  const vibrate = vi.fn();
  beforeEach(() => {
    Object.defineProperty(navigator, "vibrate", { value: vibrate, configurable: true });
    document.title = "Handcuff";
    vibrate.mockClear();
  });
  afterEach(cleanup);

  function show(storage: TextStore, slot = 7) {
    const store = new DraftStore();
    const feed = async (picksMade: number): Promise<void> => {
      await act(() => {
        store.dispatch({ kind: "status", status: { phase: "open" } });
        for (const message of demoMessages(
          demo({ picksMade, slot, lastPickAt: new Date().toISOString() }),
        ))
          store.dispatch({ kind: "message", message, heardAt: Date.now() });
      });
    };
    const rendered = render(
      <LivePanel
        store={store}
        slot={slot}
        turnSignal={{ storage }}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
      />,
    );
    return { feed, ...rendered };
  }

  it("is off until turned on, then buzzes once to show what it is", async () => {
    const storage = new Store();
    const { feed } = show(storage);
    await feed(30);
    const buzzBox = screen.getByRole<HTMLInputElement>("checkbox", { name: "Buzz" });
    expect(buzzBox.checked).toBe(false);
    expect(screen.getByRole<HTMLInputElement>("checkbox", { name: "Sound" }).checked).toBe(false);
    expect(vibrate).not.toHaveBeenCalled();
    fireEvent.click(buzzBox);
    expect(vibrate).toHaveBeenCalledTimes(1);
  });

  it("follows a real board: picks away, then your pick with one buzz", async () => {
    const storage = new Store();
    storage.setItem("ontheclock.turnsignal.v1", JSON.stringify({ buzz: true, sound: false }));
    const { feed } = show(storage, 7);
    await feed(29);
    expect(document.title).toBe("1 pick away - Handcuff");
    expect(vibrate).not.toHaveBeenCalled();
    await feed(30);
    expect(document.title).toMatch(/^Your pick!/);
    expect(vibrate).toHaveBeenCalledTimes(1);
    await feed(30); // the same board again, as after a reconnect
    expect(vibrate).toHaveBeenCalledTimes(1);
  });

  it("plays at a turn only where the browser lets it sound at that moment", async () => {
    const started = vi.fn();
    const sound = { state: "suspended" };
    const gain = { setValueAtTime: vi.fn(), exponentialRampToValueAtTime: vi.fn() };
    const node = { connect: vi.fn(), frequency: {}, gain, start: started, stop: vi.fn() };
    vi.stubGlobal(
      "AudioContext",
      vi.fn(function () {
        return Object.assign(sound, {
          currentTime: 0,
          resume: () => Promise.resolve(),
          createOscillator: () => node,
          createGain: () => node,
        });
      }),
    );
    const storage = new Store();
    storage.setItem("ontheclock.turnsignal.v1", JSON.stringify({ buzz: false, sound: true }));
    const { feed, unmount } = show(storage, 7);
    await feed(29);
    await feed(30); // held back: nothing waits to sound at a later tap
    expect(started).not.toHaveBeenCalled();
    unmount();

    sound.state = "running";
    const again = show(storage, 7);
    await again.feed(29);
    await again.feed(30);
    expect(started).toHaveBeenCalledTimes(2); // its two notes

    const box = screen.getByRole("checkbox", { name: "Sound" });
    fireEvent.click(box);
    sound.state = "suspended";
    fireEvent.click(box); // turning it on is the tap
    await act(() => Promise.resolve());
    expect(started).toHaveBeenCalledTimes(4);
    vi.unstubAllGlobals();
  });

  it("sets the title, and puts it back when the panel goes", async () => {
    const storage = new Store();
    const { feed, unmount } = show(storage, 7);
    await feed(30);
    expect(document.title).toMatch(/- Handcuff$|^Handcuff$/);
    unmount();
    expect(document.title).toBe("Handcuff");
  });

  it("hides Buzz where the device has none", async () => {
    Object.defineProperty(navigator, "vibrate", { value: undefined, configurable: true });
    const { feed } = show(new Store());
    await feed(30);
    expect(screen.queryByRole("checkbox", { name: "Buzz" })).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Sound" })).toBeTruthy();
  });

  it("is not there without somewhere to keep the choice (the practice page)", async () => {
    const store = new DraftStore();
    render(
      <LivePanel
        store={store}
        slot={7}
        turnSignal={{}}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
      />,
    );
    await act(() => {
      store.dispatch({ kind: "status", status: { phase: "open" } });
      for (const message of demoMessages(demo())) store.dispatch({ kind: "message", message });
    });
    expect(screen.queryByRole("group", { name: "Tell me when I'm up" })).toBeNull();
  });
});
