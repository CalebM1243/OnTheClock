/** While the server's whole-draft check runs, the first answer on your turn is labelled
 * as provisional; the player and the order are the same either way. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ChannelMessage } from "../src/core/messages";
import { parseMessage } from "../src/core/messages";
import { signedPoints } from "../src/core/format";
import { reduce, type DraftState } from "../src/core/state";
import { CHECKING, adviceTitle, buildView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { Panel, Pill } from "../src/ui/Panel";
import { NOW, demo, demoState } from "./helpers";

afterEach(cleanup);

type AdviceMessage = Extract<ChannelMessage, { type: "advice" }>;

function adviceWith(change: (message: any) => void): AdviceMessage {
  const message = structuredClone(
    demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "advice"),
  ) as AdviceMessage;
  change(message);
  return message;
}

const pending = (flag: boolean | undefined) =>
  adviceWith((m) => {
    if (flag === undefined) delete m.planPending;
    else m.planPending = flag;
  });

/** The check's own answer: the second player first. */
const swapped = () =>
  adviceWith((m) => {
    const options = m.advice.advice.options;
    [options[0], options[1]] = [options[1], options[0]];
    options[0].behindBest = 0;
    options[1].behindBest = 5;
    m.planPending = false;
  });

/** The board and the odds, before any advice. */
function noAdviceYet(): DraftState {
  let state = reduce(demoState({ picksMade: 30 }), { kind: "reset" });
  state = reduce(state, { kind: "status", status: { phase: "open" } });
  for (const message of demoMessages(demo({ picksMade: 30 })))
    if (message.type !== "advice") state = reduce(state, { kind: "message", message });
  return state;
}

const on = (state: DraftState, message: AdviceMessage) =>
  reduce(state, { kind: "message", message });
const advice = (state: DraftState) => buildView(state, 7, NOW).advice;

describe("the card while the check runs", () => {
  it("is labelled as checking, keeps the player, and is not the on-the-clock amber", () => {
    const checking = advice(on(demoState({ picksMade: 30 }), pending(true)));
    expect(checking.checking).toBe(true);
    expect(checking.title).toBe(CHECKING);
    render(
      <Panel
        view={buildView(on(demoState({ picksMade: 30 }), pending(true)), 7, NOW)}
        onChooseSlot={() => {}}
        onRetry={() => {}}
      />,
    );
    expect(document.querySelector(".otc-card[data-mine]")?.getAttribute("data-mine")).toBe("false");
    expect(screen.getByText("so far")).toBeTruthy();
    // Not said out loud: the label is in no live region.
    expect(screen.getByText(CHECKING).closest("[role=status],[role=alert],[aria-live]")).toBeNull();
  });

  it("is the card as today when the check is over, or the server says nothing", () => {
    for (const flag of [false, undefined]) {
      const view = advice(on(demoState({ picksMade: 30 }), pending(flag)));
      expect(view.checking).toBe(false);
      expect(view.title).toBe("Best pick now");
    }
  });

  it("shows the same player and the same options with the flag on and off", () => {
    const on1 = advice(on(demoState({ picksMade: 30 }), pending(true)));
    const off = advice(on(demoState({ picksMade: 30 }), pending(false)));
    expect({ ...on1, checking: false, title: off.title }).toEqual(off);
  });

  it("is not claimed for another pick, nor for advice on a board that moved on", () => {
    expect(advice(on(demoState({ picksMade: 26 }), pending(true))).checking).toBe(false);
  });

  it("says so in the folded pill", () => {
    cleanup();
    const state = on(demoState({ picksMade: 30 }), pending(true));
    render(<Pill view={buildView(state, 7, NOW)} onExpand={() => undefined} />);
    expect(screen.getByRole("button").textContent).toMatch(/^You're up: .+ so far$/);
  });
});

describe("'Was NAME' and the check", () => {
  it("is not said for a change the check makes", () => {
    const state = on(on(noAdviceYet(), pending(true)), swapped());
    expect(advice(state).checking).toBe(false);
    expect(advice(state).best?.changedFrom).toBeNull();
    expect(state.firstShown).toMatchObject({ pickNo: 31 });
    // A later change, with the check over, is still said.
    const again = on(
      state,
      adviceWith((m) => {
        m.planPending = false;
      }),
    );
    expect(advice(again).best?.changedFrom).not.toBeNull();
  });

  it("is not said while the label still says checking", () => {
    const first = on(noAdviceYet(), pending(false));
    const state = on(
      first,
      adviceWith((m) => {
        const options = m.advice.advice.options;
        [options[0], options[1]] = [options[1], options[0]];
        m.planPending = true;
      }),
    );
    expect(advice(state).best?.changedFrom).toBeNull();
  });
});

describe("the message reader and zero points", () => {
  it("accepts advice without the flag and refuses one that is not true or false", () => {
    const raw = (flag: unknown) => {
      const message = pending(undefined) as any;
      if (flag !== "absent") message.planPending = flag;
      return parseMessage(JSON.stringify(message)).ok;
    };
    expect(raw("absent")).toBe(true);
    expect(raw(true)).toBe(true);
    expect(raw("yes")).toBe(false);
  });

  it("never prints a sign on zero", () => {
    expect(signedPoints(0)).toBe("0");
    expect(signedPoints(0.04)).toBe("0");
    expect(signedPoints(-0.04, "\u2212")).toBe("0");
    expect(signedPoints(-0.04)).toBe("0");
    expect(signedPoints(4.5)).toBe("+4.5");
    expect(signedPoints(-4.5, "\u2212")).toBe("\u22124.5");
    expect(signedPoints(-12)).toBe("-12");
  });
});

const MINUS = "\u2212";

describe("the figures on the card", () => {
  const shown = (state: DraftState) => {
    render(<Panel view={buildView(state, 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />);
    return {
      value: document.querySelector(".otc-best-value b")?.textContent,
      behind: [...document.querySelectorAll(".otc-behind")].map((cell) => cell.textContent),
    };
  };
  const withNumbers = (value: number, behind: number[]) =>
    on(
      demoState({ picksMade: 30 }),
      adviceWith((m) => {
        const options = m.advice.advice.options;
        options[0].teamValue = value;
        behind.forEach((amount, i) => (options[i + 1].behindBest = amount));
      }),
    );

  it("prints zero without a sign, in the team value and in 'vs best'", () => {
    const { value, behind } = shown(withNumbers(0.04, [0.04, 0.02]));
    expect(value).toBe("0");
    expect(behind.slice(0, 2)).toEqual(["0", "0"]);
  });

  it("uses the typographic minus below zero, in both", () => {
    const { value, behind } = shown(withNumbers(-4.5, [2, 3.5]));
    expect(value).toBe(`${MINUS}4.5`);
    expect(behind.slice(0, 2)).toEqual([`${MINUS}2`, `${MINUS}3.5`]);
  });
});

describe("the title with the connection down", () => {
  it("says how old the advice is, not that it is checking", () => {
    expect(adviceTitle(true, "3.07", null, false, true)).toBe(CHECKING);
    expect(adviceTitle(true, "3.07", 30, false, true)).toMatch(/^Best pick as of /);
    const lost = { ...on(demoState({ picksMade: 30 }), pending(true)), troubleSince: NOW - 30_000 };
    expect(advice(lost).title).toMatch(/^Best pick as of /);
    expect(advice(lost).checking).toBe(true);
  });
});

describe("what a screen reader hears", () => {
  const spoken = () => document.querySelector(".otc-card .otc-sr[role=status]")?.textContent;
  const draw = (state: DraftState) => (
    <Panel view={buildView(state, 7, NOW)} onChooseSlot={() => {}} onRetry={() => {}} />
  );

  it("is nothing while checking, then the first player once, when the check is over", () => {
    const checking = on(demoState({ picksMade: 30 }), pending(true));
    const done = on(checking, swapped());
    const name = advice(done).best!.name;
    const view = render(draw(checking));
    const heard = [spoken()];
    view.rerender(draw(done));
    heard.push(spoken());
    view.rerender(draw(done));
    heard.push(spoken());
    expect(heard).toEqual(["", `Best pick: ${name}`, `Best pick: ${name}`]);
    expect(name).not.toBe(advice(checking).best!.name);
  });

  it("is nothing while the board is ahead of the advice, so the old first choice is not read", () => {
    const old = demoState({ picksMade: 29 });
    const live = demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "live")!;
    const ahead = reduce(old, { kind: "message", message: live });
    const view = buildView(ahead, 7, NOW);
    expect(view.clock?.mode).toBe("mine");
    expect(view.advice.fresh).toBe(false);
    render(draw(ahead));
    expect(spoken()).toBe("");
  });
});
