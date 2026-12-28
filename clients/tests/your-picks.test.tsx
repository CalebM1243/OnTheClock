/** "Your picks and ours" (issue #2466), on the demo draft. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DraftSnapshot, RosterEntry } from "../src/core/api.gen";
import { DraftStore } from "../src/core/state";
import type { PanelView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { noteMyPicks, takenNotes } from "../src/dashboard/pick-note-taker";
import {
  loadPickNotes,
  PICK_NOTES_KEY,
  savePickNotes,
  type DraftNotes,
  type PickNote,
} from "../src/dashboard/pick-notes";
import { yourPicksWords, YourPicks } from "../src/ui/YourPicks";
import { demo } from "./helpers";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const player = (key: string, name: string) => ({ playerKey: key, name });
const entry = (pickNo: number, key: string, name: string): RosterEntry =>
  ({ pickNo, isKeeper: false, player: player(key, name) }) as unknown as RosterEntry;

/** A board with `made` picks; `mine` are the person's, `others` anyone else's. */
function board(made: number, mine: RosterEntry[], others: [number, string][] = []): DraftSnapshot {
  return {
    picksMade: made,
    onTheClock: { pickNo: made + 1, round: Math.ceil((made + 1) / 10) },
    teams: [{ managerId: "me", entries: mine }],
    picks: [
      ...mine.map((one) => ({ pickNo: one.pickNo, player: one.player })),
      ...others.map(([pickNo, key]) => ({ pickNo, player: player(key, key) })),
    ],
  } as unknown as DraftSnapshot;
}

/** The panel on the person's turn, with a final answer unless said otherwise. */
const turn = (id: string, name: string, more: object = {}): PanelView =>
  ({
    clock: { mode: "mine" },
    boardBehind: false,
    advice: {
      fresh: true,
      pending: null,
      connectionLost: false,
      auction: null,
      best: { playerId: id, name, tossUp: null },
      ...more,
    },
  }) as unknown as PanelView;

const WAITING = {
  clock: { mode: "waiting" },
  boardBehind: false,
  advice: {},
} as unknown as PanelView;
const NONE: DraftNotes = { draftId: "d1", made: 0, picks: [] };

const note = (
  round: number,
  took: string,
  ours: string,
  more: Partial<PickNote> = {},
): PickNote => ({
  pickNo: round * 10,
  round,
  ours: { id: ours, name: ours },
  took: { id: took, name: took },
  tossUp: false,
  ...more,
});

describe("noting your turns", () => {
  it("keeps what was on screen, what you took and when ours went", () => {
    let notes = takenNotes(NONE, turn("a", "Ace"), board(2, []), "me");
    expect(notes.picks).toEqual([
      { pickNo: 3, round: 1, ours: { id: "a", name: "Ace" }, tossUp: false },
    ]);
    const mine = [entry(3, "b", "Bo")];
    notes = takenNotes(notes, WAITING, board(3, mine), "me");
    expect(notes).toMatchObject({ made: 1, picks: [{ took: { id: "b", name: "Bo" } }] });
    notes = takenNotes(notes, WAITING, board(9, mine, [[7, "a"]]), "me");
    expect(notes.picks[0]?.went).toBe(4);
  });

  it.each([
    ["still being worked out", { pending: "working" }],
    ["shown as the answer so far", { pending: "soFar" }],
    ["for an earlier board", { fresh: false }],
    ["from a lost connection", { connectionLost: true }],
  ])("leaves out an answer %s", (_, advice) => {
    expect(takenNotes(NONE, turn("a", "Ace", advice), board(2, []), "me").picks).toEqual([]);
  });

  it("counts a pick made with no answer on screen, and notes nothing for it", () => {
    // The page was opened after it, or the platform picked at once.
    const notes = takenNotes(NONE, WAITING, board(59, [entry(6, "b", "Bo")]), "me");
    expect(notes).toEqual({ draftId: "d1", made: 1, picks: [] });
  });

  it("takes an undone pick's note away", () => {
    let notes = takenNotes(NONE, turn("a", "Ace"), board(2, []), "me");
    notes = takenNotes(notes, WAITING, board(3, [entry(3, "a", "Ace")]), "me");
    expect(notes.picks).toHaveLength(1);
    expect(takenNotes(notes, WAITING, board(2, []), "me").picks).toEqual([]);
  });
});

describe("on a followed draft", () => {
  it("notes the best pick on the person's turn, from the server's own messages", () => {
    const store = new DraftStore();
    // Slot 7 of the demo's snake draft is on the clock after 30 picks.
    const messages = demoMessages(demo({ picksMade: 30, slot: 7 }));
    for (const message of messages) {
      store.dispatch({ kind: "message", message, heardAt: Date.now() });
    }
    const { draftId } = messages[0].snapshot.context;
    noteMyPicks(localStorage, store.state, draftId, 7);
    const best = messages[2].advice.advice.options[0];
    expect(loadPickNotes(localStorage, draftId)?.picks).toMatchObject([
      { pickNo: 31, ours: { id: best?.playerId } },
    ]);
  });
});

describe("what the report says", () => {
  const notes: DraftNotes = {
    draftId: "d1",
    made: 5,
    picks: [
      note(1, "Ace", "Ace"),
      note(2, "Bo", "Cy", { went: 1, tossUp: true }),
      note(3, "Di", "Ed"),
    ],
  };

  it("says how often you took ours, each other pick, the toss-ups and what is left out", () => {
    expect(yourPicksWords(notes)).toEqual({
      first: "You took our pick 1 time out of 3.",
      different: [
        "Round 2: you took Bo, we said Cy. He went 1 pick later.",
        "Round 3: you took Di, we said Ed. Nobody took him.",
      ],
      after: [
        "One of these was a toss-up.",
        "2 of your 5 picks aren't counted: no final answer was on this screen.",
      ],
    });
    expect(yourPicksWords(NONE)).toBeNull();
  });

  it("is a closed part of the report, for that draft only", () => {
    savePickNotes(localStorage, notes);
    render(<YourPicks reportKey="d1:42" />);
    expect(screen.getByText("Your picks and ours").closest("details")?.open).toBe(false);
    cleanup();
    const { container } = render(<YourPicks reportKey="d2:42" />);
    expect(container.textContent).toBe("");
  });
});

describe("storage", () => {
  it("keeps the last four drafts", () => {
    for (const id of ["1", "2", "3", "4", "5"])
      savePickNotes(localStorage, { ...NONE, draftId: id });
    expect(loadPickNotes(localStorage, "1")).toBeNull();
    expect(loadPickNotes(localStorage, "5")).not.toBeNull();
  });

  it("is quiet when full or odd", () => {
    const full = {
      getItem: () => "{odd",
      setItem: () => {
        throw new Error("full");
      },
    };
    expect(() => savePickNotes(full, NONE)).not.toThrow();
    expect(loadPickNotes(full, "d1")).toBeNull();
    localStorage.setItem(PICK_NOTES_KEY, JSON.stringify([{ draftId: "d1", made: 1, picks: [{}] }]));
    expect(loadPickNotes(localStorage, "d1")).toBeNull();
  });
});
