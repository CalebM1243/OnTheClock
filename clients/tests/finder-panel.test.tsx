/** The finder in the panel: it narrows the lists and never re-ranks them or touches the
 * best-pick card, it keeps its text and focus when the advice changes under it, and it
 * clears itself when a new pick puts the person on the clock. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NO_FINDER, type FinderState } from "../src/core/finder";
import { buildView, type PanelView } from "../src/core/view";
import { Panel, type TabId } from "../src/ui/Panel";
import { NOW, demoState } from "./helpers";

afterEach(cleanup);

const between = (): PanelView => buildView(demoState({ picksMade: 26 }), 7, NOW);
const onClock = (): PanelView => buildView(demoState({ picksMade: 30 }), 7, NOW);

function draw(view: PanelView, extra: { initialFinder?: FinderState; initialTab?: TabId } = {}) {
  return <Panel view={view} onChooseSlot={() => {}} onRetry={() => {}} {...extra} />;
}

/** An element as markup, to see that nothing in it changed. */
const markup = (element: Element): string => {
  const copy = element.cloneNode(true) as Element;
  copy.querySelector(".otc-find-open")?.remove(); // the Find button shows its own state
  return new XMLSerializer().serializeToString(copy);
};
/** The box is behind the card's Find button until it is asked for. */
function open(): void {
  if (screen.queryByRole("searchbox") === null) {
    fireEvent.click(screen.getByRole("button", { name: "Find a player" }));
  }
}
const input = (): HTMLInputElement => {
  open();
  return screen.getByRole<HTMLInputElement>("searchbox");
};
const type = (text: string) => fireEvent.input(input(), { target: { value: text } });
const press = (name: string) => {
  open();
  fireEvent.click(screen.getByRole("button", { name }));
};

/** The rows' words in the table with this name. */
function tableRows(name: RegExp | string): string[] {
  const table = screen.getByRole("table", { name });
  return within(table)
    .getAllByRole("row")
    .slice(1)
    .map((row) => row.textContent ?? "");
}

describe("the position buttons", () => {
  it("are All and only the positions the list has, in the usual order", () => {
    render(draw(onClock()));
    open();
    const group = screen.getByRole("group", { name: "Position" });
    const labels = within(group)
      .getAllByRole("button")
      .map((button) => button.textContent);
    expect(labels).toEqual(["All", "QB", "RB", "WR", "TE"]);
    expect(within(group).getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });

  it("filter with one tap and keep the rows in their true order", () => {
    const view = onClock();
    render(draw(view));
    press("RB");
    const wanted = view.advice.listed.filter((row) => row.position === "RB");
    const rows = tableRows(`Matches (${wanted.length})`);
    expect(rows).toHaveLength(wanted.length);
    for (const [i, row] of wanted.entries()) expect(rows[i]).toContain(row.name);
    expect(wanted.map((row) => row.rank)).toContain(2);
    expect(screen.getByRole("button", { name: "RB" }).getAttribute("aria-pressed")).toBe("true");
    press("All");
    expect(screen.queryByRole("table", { name: /Matches/ })).toBeNull();
  });
});

describe("the name box", () => {
  it("finds an option anywhere in the list by part of a last name", () => {
    const view = onClock();
    render(draw(view));
    type("metcalf");
    const rows = tableRows("Matches (1)");
    expect(rows).toHaveLength(1);
    expect(rows[0]).toContain("DK Metcalf");
  });

  it("covers the best pick and the plan rows, and ignores case, periods and apostrophes", () => {
    render(draw(onClock()));
    type("MCBRIDE");
    expect(tableRows("Matches (1)")[0]).toContain("Trey McBride");
    type("tj hock");
    expect(tableRows("Matches (1)")[0]).toContain("Hockenson");
    type("dandre");
    expect(tableRows("Matches (1)")[0]).toContain("D'Andre Swift");
  });

  it("narrows by the position and the name together", () => {
    render(draw(onClock()));
    press("RB");
    type("jam");
    expect(tableRows("Matches (2)")).toHaveLength(2); // James Cook and James Conner
    press("WR");
    expect(screen.queryByRole("table", { name: /Matches/ })).toBeNull();
  });

  it("says so when nobody is found anywhere", () => {
    render(draw(onClock()));
    type("zzzz");
    expect(screen.getByText("Nobody by that name in our lists")).toBeTruthy();
    expect(screen.queryByRole("table", { name: /Matches/ })).toBeNull();
    // With a position pressed it says no more than that position was looked at.
    press("RB");
    expect(screen.getByText("No RB by that name")).toBeTruthy();
    type("metcalf"); // a WR, who is among the options: not "no player"
    expect(screen.getByText("No RB by that name")).toBeTruthy();
  });

  it("says who took a player already drafted, and when", () => {
    render(draw(onClock()));
    type("jefferson");
    const list = screen.getByRole("list", { name: "Already drafted" });
    expect(list.textContent).toContain("Justin Jefferson");
    expect(list.textContent).toContain("Gone: Sunday Scaries, 1.03");
  });

  it("shows a man who is only in the who-lasts table as one row, with no 'vs best'", () => {
    const view = onClock();
    const left = view.advice.listed.filter((row) => row.name !== "Mark Andrews");
    render(draw({ ...view, advice: { ...view.advice, listed: left } }));
    type("andrews");
    expect(screen.getByText("Not among our top options", { selector: "p" })).toBeTruthy();
    const rows = tableRows("Not among our top options");
    expect(rows).toHaveLength(1);
    expect(rows[0]).toContain("Mark Andrews");
    expect(screen.queryByRole("table", { name: /Matches/ })).toBeNull();
    expect(screen.queryByText("vs best")).toBeNull();
  });

  it("leaves the best-pick card exactly as it was", () => {
    const view = onClock();
    render(draw(view));
    const card = () => markup(screen.getByLabelText("Best pick now"));
    const before = card();
    type("metcalf");
    expect(card()).toBe(before);
    press("QB");
    expect(card()).toBe(before);
  });

  it("leaves the plan card as it was between turns", () => {
    render(draw(between()));
    const card = () => markup(document.querySelector(".otc-plan")!);
    const before = card();
    type("metcalf");
    expect(card()).toBe(before);
    expect(screen.getByRole("table", { name: "Matches (1)" })).toBeTruthy();
  });

  it("clears with the Clear button and with Escape", () => {
    render(draw(onClock()));
    expect(screen.queryByRole("button", { name: "Clear" })).toBeNull();
    type("metcalf");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(input().value).toBe("");
    expect(screen.queryByRole("table", { name: /Matches/ })).toBeNull();
    type("metcalf");
    fireEvent.keyDown(input(), { key: "Escape" });
    expect(input().value).toBe("");
    expect(screen.queryByRole("button", { name: "Clear" })).toBeNull();
  });
});

describe("the box on the page", () => {
  it("lets no key reach the page's own shortcuts", () => {
    const page = vi.fn();
    const host = document.createElement("div");
    document.body.append(host);
    for (const name of ["keydown", "keypress", "keyup", "input"]) host.addEventListener(name, page);
    document.addEventListener("keydown", page);
    render(draw(onClock()), { container: host });
    for (const name of ["keydown", "keypress", "keyup"]) {
      fireEvent(input(), new KeyboardEvent(name, { key: "j", bubbles: true, composed: true }));
    }
    type("j"); // the typing itself is not heard either
    expect(page).not.toHaveBeenCalled();
    host.remove();
  });

  it("never takes focus by itself", () => {
    render(draw(onClock(), { initialFinder: { query: "metcalf", position: null } }));
    expect(document.activeElement).not.toBe(input());
    expect(input().value).toBe("metcalf");
  });

  it("asks a phone for no zoom: the font is at least 16 px", async () => {
    const { PANEL_CSS } = await import("../src/ui/styles");
    const rule = /\.otc-find-input \{[^}]*font-size: calc\((\d+) \* var\(--otc-u\)\)/.exec(
      PANEL_CSS,
    );
    expect(Number(rule?.[1])).toBeGreaterThanOrEqual(16);
  });

  it("keeps the text and the focus when new advice and a new board arrive mid-word", () => {
    const first = between();
    const view = render(draw(first));
    const box = input();
    box.focus();
    type("met");
    expect(document.activeElement).toBe(box);
    // Another team's pick, new advice: a different card arrives under the box.
    const next = buildView(demoState({ picksMade: 28 }), 7, NOW);
    expect(next.finder.mineKey).toBeNull();
    view.rerender(draw(next));
    expect(input()).toBe(box);
    expect(document.activeElement).toBe(box);
    expect(box.value).toBe("met");
    view.rerender(draw(first));
    expect(input()).toBe(box);
    expect(box.value).toBe("met");
  });
});

describe("clearing on your turn", () => {
  it("clears when a new pick puts the person on the clock, and not while others pick", () => {
    const waiting = demoState({ picksMade: 26 });
    const view = render(draw(buildView(waiting, 7, NOW)));
    type("metcalf");
    // Other teams pick: the filter stays.
    view.rerender(draw(buildView(demoState({ picksMade: 27 }), 7, NOW)));
    expect(input().value).toBe("metcalf");
    expect(screen.getByRole("button", { name: "Clear" })).toBeTruthy();
    // The person is on the clock: an old filter must not hide the advice.
    view.rerender(draw(onClock()));
    expect(input().value).toBe("");
    expect(screen.queryByRole("table", { name: /Matches/ })).toBeNull();
    // A filter typed on the clock stays while the clock runs.
    type("metcalf");
    view.rerender(draw(onClock()));
    expect(input().value).toBe("metcalf");
    expect(NO_FINDER.query).toBe("");
  });
});

describe("the who-lasts tab", () => {
  it("filters its rows, keeps their numbers, and names who took a drafted player", () => {
    const view = onClock();
    render(draw(view, { initialTab: "odds" }));
    type("kelce");
    expect(screen.queryByRole("table")).toBeNull();
    type("hall");
    const rows = tableRows("Chance each player is still available");
    expect(rows).toHaveLength(1);
    expect(rows[0]).toContain("Breece Hall");
    type("chase");
    expect(screen.getByRole("list", { name: "Already drafted" }).textContent).toContain(
      "Gone: Hail Marys, 1.01",
    );
    press("TE");
    expect(screen.getByText(/No TE (by that name|among the options)/)).toBeTruthy();
  });
});

describe("the auction's 'Worth to you' list", () => {
  it("is filtered by name and position, keeps the rows' own numbers, and the card stays", async () => {
    const { auctionState } = await import("./helpers");
    const view = buildView(auctionState(), 7, NOW);
    const sheet = view.advice.auction!;
    const wanted = sheet.rows.at(-1)!;
    render(draw(view));
    const rows = () =>
      within(screen.getByRole("table", { name: "Worth to you" }))
        .getAllByRole("row")
        .slice(1)
        .map((row) => row.textContent ?? "");
    const all = rows();
    const budget = markup(screen.getByLabelText("Your budget"));
    type(wanted.name.split(" ").at(-1)!);
    const kept = rows();
    expect(kept.length).toBeGreaterThan(0);
    expect(kept.every((text) => all.includes(text))).toBe(true); // the same rows, as they were
    expect(kept.some((text) => text.includes(wanted.name))).toBe(true);
    expect(markup(screen.getByLabelText("Your budget"))).toBe(budget);
    expect(input().value).not.toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(rows()).toEqual(all);
  });

  it("leaves the player on the block to his own card, and finds him by name", async () => {
    const { auctionState } = await import("./helpers");
    const state = auctionState();
    const block = { playerId: "a1", bid: 10, bidderSlot: 3, nominatorSlot: 3, endsAt: null };
    const listed = () => tableRows("Worth to you").map((row) => /Player a\d/.exec(row)?.[0]);
    const all = ["Player a1", "Player a2", "Player a3"];
    const { rerender } = render(draw(buildView(state, 7, NOW)));
    expect(listed()).toEqual(all);
    const up = buildView({ ...state, block: { block, at: 1 } }, 7, NOW);
    rerender(draw(up));
    expect(listed()).toEqual(all.slice(1));
    // Bidding is over and the sheet without him is still on its way: he stays off.
    rerender(draw(buildView({ ...state, block: { block: null, at: 2 } }, 7, NOW)));
    expect(listed()).toEqual(all.slice(1));
    rerender(draw(up));
    type("a1");
    expect(listed()).toEqual(["Player a1"]);
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    // Somebody else is up: he is listed again, and the new one is not.
    const next = { ...block, playerId: "a2" };
    rerender(draw(buildView({ ...state, block: { block: next, at: 3 } }, 7, NOW)));
    expect(listed()).toEqual(["Player a1", "Player a3"]);
    expect(screen.queryByRole("table", { name: "Put up next" })).toBeNull();
  });

  it("leaves no empty heading when he was the only row", async () => {
    const { auctionState, auctionOption } = await import("./helpers");
    const state = auctionState({ options: [auctionOption("a1", 60, 48)], nominate: [] });
    const block = { playerId: "a1", bid: 10, bidderSlot: 3, nominatorSlot: 3, endsAt: null };
    render(draw(buildView({ ...state, block: { block, at: 1 } }, 7, NOW)));
    expect(screen.queryByRole("table", { name: "Worth to you" })).toBeNull();
    expect(screen.queryByRole("table", { name: "Put up next" })).toBeNull();
    expect(screen.getByLabelText("On the block")).toBeTruthy();
  });

  it("says when nobody is found", async () => {
    const { auctionState } = await import("./helpers");
    render(draw(buildView(auctionState(), 7, NOW)));
    type("zzzz");
    expect(screen.getByText("Nobody by that name in our lists")).toBeTruthy();
    expect(screen.queryByRole("table", { name: "Worth to you" })).toBeNull();
  });
});

describe("when the turn is new", () => {
  const withKey = (view: PanelView, mineKey: string | null): PanelView => ({
    ...view,
    finder: { ...view.finder, mineKey },
  });

  it("keeps the filter through a break in the turn, and clears it for the next pick", () => {
    const view = render(draw(withKey(onClock(), "d:30")));
    type("metcalf");
    // A pause, or a lost feed: the turn goes null and comes back, with no new pick.
    view.rerender(draw(withKey(onClock(), null)));
    expect(input().value).toBe("metcalf");
    view.rerender(draw(withKey(onClock(), "d:30")));
    expect(input().value).toBe("metcalf");
    // A later turn is new.
    view.rerender(draw(withKey(onClock(), null)));
    view.rerender(draw(withKey(onClock(), "d:50")));
    expect(input().value).toBe("");
  });

  it("clears for a second turn straight after the first (two picks in a row)", () => {
    const view = render(draw(withKey(onClock(), "d:30")));
    type("metcalf");
    view.rerender(draw(withKey(onClock(), "d:31")));
    expect(input().value).toBe("");
  });

  it("builds the key from the pick count, so each pick is a new one", () => {
    const first = buildView(demoState({ picksMade: 30 }), 7, NOW).finder.mineKey;
    const second = buildView(demoState({ picksMade: 31 }), 7, NOW).finder.mineKey;
    expect(first).not.toBeNull();
    expect(second).toBeNull(); // pick 32 is someone else's: no key
    expect(first).toMatch(/:30$/);
  });
});

describe("what the finder says about the draft", () => {
  it("words a keeper as a keeper, not as a pick number", () => {
    const state = structuredClone(demoState({ picksMade: 30 }));
    (state.live!.snapshot.picks[0] as { isKeeper: boolean }).isKeeper = true;
    const taken = buildView(state, 7, NOW).finder.taken;
    expect(taken[0]!.by).toMatch(/, keeper$/);
    expect(taken[1]!.by).not.toMatch(/keeper/);
    expect(taken[1]!.by).toMatch(/, \d+\.\d\d$/);
  });

  it("limits a long list of taken players, with Show more", () => {
    render(draw(onClock()));
    type("e"); // a letter every other name has
    const items = () =>
      screen.queryAllByRole("listitem").filter((li) => li.textContent?.includes("Gone:"));
    expect(items().length).toBeGreaterThan(0);
    expect(items()).toHaveLength(12);
    fireEvent.click(screen.getByRole("list", { name: "Already drafted" }).nextElementSibling!);
    expect(items().length).toBeGreaterThan(12);
  });

  it("shows the dynasty banner once with the finder, and the plan's heading between turns", async () => {
    const { demoDynasty } = await import("../src/demo/scenario");
    const { reduce } = await import("../src/core/state");
    const { demoMessages } = await import("../src/demo/scenario");
    const { demo } = await import("./helpers");
    const message = demoMessages(demo({ picksMade: 30 })).find((m) => m.type === "advice")!;
    const dynasty = reduce(demoState({ picksMade: 30 }), {
      kind: "message",
      message: demoDynasty(message, "startup"),
    });
    render(draw(buildView(dynasty, 7, NOW)));
    expect(screen.getAllByLabelText("Dynasty draft")).toHaveLength(1);
    cleanup();
    render(draw(between()));
    const plan = between().advice.plan!;
    expect(screen.getByRole("table", { name: plan.afterLabel })).toBeTruthy();
    type("metcalf");
    expect(screen.queryByRole("table", { name: plan.afterLabel })).toBeNull();
  });
});

describe("the Find button", () => {
  const findButton = () => screen.getByRole("button", { name: "Find a player" });

  it("keeps the box and the positions out of the way until asked for, on both cards", () => {
    render(draw(onClock()));
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(screen.queryByRole("group", { name: "Position" })).toBeNull();
    expect(findButton().getAttribute("aria-expanded")).toBe("false");
    cleanup();
    render(draw(between()));
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(findButton().getAttribute("aria-expanded")).toBe("false");
  });

  it("opens with one tap and puts the cursor in the box, once", () => {
    render(draw(onClock()));
    fireEvent.click(findButton());
    const box = screen.getByRole<HTMLInputElement>("searchbox");
    expect(document.activeElement).toBe(box);
    expect(findButton().getAttribute("aria-expanded")).toBe("true");
    expect(findButton().getAttribute("aria-controls")).toBe(
      screen.getByLabelText(/Find a player in the options/).id,
    );
  });

  it("does not take the cursor again when the panel is drawn again", () => {
    const view = render(draw(onClock()));
    fireEvent.click(findButton());
    (document.activeElement as HTMLElement).blur();
    view.rerender(draw(onClock()));
    expect(document.activeElement).not.toBe(screen.getByRole("searchbox"));
  });

  it("closes with a second tap, clearing what was typed", () => {
    render(draw(onClock()));
    type("metcalf");
    fireEvent.click(findButton());
    expect(screen.queryByRole("searchbox")).toBeNull();
    fireEvent.click(findButton());
    expect(input().value).toBe("");
  });

  it("stays open, though empty, after Clear when it was opened with the button", () => {
    render(draw(onClock()));
    type("metcalf");
    press("Clear");
    expect(screen.getByRole("searchbox")).toBeTruthy();
  });

  it("is open at the start when something is already being found", () => {
    render(draw(onClock(), { initialFinder: { query: "metcalf", position: null } }));
    expect(screen.getByRole("searchbox")).toBeTruthy();
    expect(document.activeElement).not.toBe(screen.getByRole("searchbox"));
  });

  it("stays open, emptied, when the turn starts while the person types in it", () => {
    const view = render(draw(between()));
    type("metc");
    const box = input();
    box.focus();
    expect(document.activeElement).toBe(box);
    view.rerender(draw(onClock()));
    expect(screen.getByRole("searchbox")).toBe(box); // the same box, not a new one
    expect(box.value).toBe("");
    expect(document.activeElement).toBe(box);
    // And it is the old filter that went: the full list is back.
    expect(screen.queryByRole("table", { name: /Matches/ })).toBeNull();
  });

  it("closes when the turn starts and the box does not have the cursor", () => {
    const view = render(draw(between()));
    type("metc");
    input().blur();
    view.rerender(draw(onClock()));
    expect(screen.queryByRole("searchbox")).toBeNull();
  });

  it("closes when a new pick puts the person on the clock", () => {
    const view = render(draw(between()));
    fireEvent.click(findButton());
    expect(screen.getByRole("searchbox")).toBeTruthy();
    screen.getByRole<HTMLInputElement>("searchbox").blur(); // the cursor is elsewhere
    view.rerender(draw(onClock()));
    expect(screen.queryByRole("searchbox")).toBeNull();
  });
});

describe("the finder on a phone", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("goes to the top, over the keyboard, and has a Close that goes back to the card", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query === "(max-width: 600px)",
      addEventListener() {},
      removeEventListener() {},
    }));
    const to: string[] = [];
    Element.prototype.scrollIntoView = function (this: Element) {
      to.push(this.className);
    };
    render(draw(onClock()));
    expect(to).toEqual([]);
    const box = input();
    expect(to).toEqual(["otc-finder"]);
    type("metcalf");
    expect(input()).toBe(box);
    expect(to).toEqual(["otc-finder"]); // typing moves nothing
    press("Close");
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(to.at(-1)).toBe("otc-fade");
  });

  it("has no Close of its own on a wide screen, where the card's button is in sight", () => {
    render(draw(onClock()));
    open();
    expect(screen.queryByRole("button", { name: "Close" })).toBeNull();
  });
});

describe("the keyboard's place", () => {
  it("is the Find button once the box it stood in is closed", () => {
    render(draw(onClock()));
    const find = screen.getByRole("button", { name: "Find a player" });
    fireEvent.click(find);
    expect(document.activeElement).toBe(input());
    fireEvent.click(find);
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(document.activeElement).toBe(find);
  });

  it("is the box after Clear by keyboard, and a tap on Clear leaves the box alone", () => {
    render(draw(onClock()));
    type("a");
    const clear = (): HTMLElement => screen.getByRole("button", { name: "Clear" });
    clear().focus();
    fireEvent.click(clear(), { detail: 1 });
    expect(document.activeElement).not.toBe(input());
    type("a");
    clear().focus();
    fireEvent.click(clear(), { detail: 0 });
    expect(document.activeElement).toBe(input());
  });
});
