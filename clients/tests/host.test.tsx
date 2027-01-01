import { BroadcastChannel as NodeChannel } from "node:worker_threads";

import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { HostApp } from "../src/host/HostApp";
import { readDraft } from "../src/host/keep";
import { newDraft, totalPicks } from "../src/host/model";
import { PLAYERS_KEY, type PlayersFetch } from "../src/host/players";
import { problemWith } from "../src/host/SetupView";
import { CARD_MS } from "../src/host/TvView";

function store(): {
  data: Map<string, string>;
  getItem(k: string): string | null;
  setItem(k: string, v: string): void;
} {
  const data = new Map<string, string>();
  return { data, getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v) };
}

/** Two hundred made-up players, each with a name of his own. */
const NAMES = Array.from({ length: 200 }, (_, at) => `Made Up${String(at).padStart(3, "0")}x`);
const SLEEPER = Object.fromEntries(
  NAMES.map((name, at) => {
    const [first, last] = name.split(" ");
    const info = { active: true, position: "RB", team: "CHI", search_rank: at };
    return [String(at + 1), { ...info, first_name: first, last_name: last }];
  }),
);
const online: PlayersFetch = () =>
  Promise.resolve({ ok: true, json: () => Promise.resolve(SLEEPER) });
const offline: PlayersFetch = () => Promise.reject(new Error("offline"));
const now = (): number => 1_000_000;

// The shared test windows (vitest.config.ts) have none, and the two windows talk over one.
beforeAll(() => vi.stubGlobal("BroadcastChannel", NodeChannel));
afterAll(() => vi.unstubAllGlobals());

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const open = (storage = store(), fetch = online, tv = false) => ({
  storage,
  ...render(<HostApp storage={storage} fetch={fetch} tv={tv} now={now} />),
});

const searchBox = (): HTMLElement => screen.getAllByRole("searchbox", { name: "Player" })[0]!;

async function ready(): Promise<void> {
  // The list has arrived once a name is found.
  fireEvent.input(searchBox(), { target: { value: "up000" } });
  await screen.findByRole("button", { name: /Made Up000x/ });
  fireEvent.input(searchBox(), { target: { value: "" } });
}

/** Three letters and Enter. */
function draftPlayer(at: number): void {
  const box = searchBox();
  fireEvent.input(box, { target: { value: `up${String(at).padStart(3, "0")}` } });
  fireEvent.keyDown(box, { key: "Enter" });
}

const press = (name: string | RegExp): void => {
  fireEvent.click(screen.getByRole("button", { name }));
};

describe("hosting a draft", () => {
  it("asks for enough teams", () => {
    expect(problemWith("a\nb")).toBe("Name at least 4 teams.");
    expect(problemWith("x\n".repeat(33))).toBe("At most 32 teams.");
    expect(problemWith("a\nb\n\nc\nd\n")).toBeNull();
  });

  it("runs a whole 12 by 15 draft by keys, with undos and a change, and keeps it", async () => {
    const storage = store();
    const first = open(storage);
    press("Start the draft");
    await ready();
    const picks = totalPicks(readDraft(storage)!.setup);
    expect(picks).toBe(12 * 15);
    for (let at = 0; at < 90; at += 1) draftPlayer(at);
    press("Undo");
    press("Undo");
    for (let at = 88; at < picks; at += 1) draftPlayer(at);
    expect(screen.getByText("The draft is done.")).toBeTruthy();
    // Change the first pick, on the board again.
    press("Board");
    press(/^1\.01 M\. Up000x.*Team 1$/);
    const change = within(screen.getByRole("region", { name: "Change a pick" }));
    const box = change.getByRole("searchbox", { name: "Player" });
    fireEvent.input(box, { target: { value: "up199" } });
    fireEvent.keyDown(box, { key: "Enter" });
    const kept = readDraft(storage)!;
    expect(Object.keys(kept.picks)).toHaveLength(picks);
    expect(kept.picks["1"]?.player.name).toBe("Made Up199x");
    expect(kept.picks["90"]?.player.name).toBe("Made Up089x");
    first.unmount();
    open(storage, offline);
    press("Board");
    expect(screen.getByRole("button", { name: /^1\.01 M\. Up199x.*Team 1$/ })).toBeTruthy();
    expect(screen.getByText("The draft is done.")).toBeTruthy();
  }, 30_000);

  it("says who has a player already taken, and adds one the list lacks", async () => {
    const { storage } = open();
    press("Start the draft");
    await ready();
    draftPlayer(1);
    fireEvent.input(searchBox(), { target: { value: "up001" } });
    const taken = screen.getByRole<HTMLButtonElement>("button", { name: /taken by Team 1/ });
    expect(taken.disabled).toBe(true);
    fireEvent.keyDown(searchBox(), { key: "Enter" });
    expect(Object.keys(readDraft(storage)!.picks)).toEqual(["1"]);
    fireEvent.input(searchBox(), { target: { value: "Somebody Else" } });
    fireEvent.change(
      screen.getByRole("combobox", { name: "Position of the player added by name" }),
      {
        target: { value: "WR" },
      },
    );
    press("Add “Somebody Else”");
    expect(readDraft(storage)!.picks["2"]?.player).toMatchObject({ position: "WR" });
  });

  it("still offers the free ones when the best known by that name are gone", async () => {
    const { storage } = open();
    press("Start the draft");
    await ready();
    for (let at = 0; at < 8; at += 1) draftPlayer(at);
    fireEvent.input(searchBox(), { target: { value: "up0" } });
    const found = screen.getAllByRole<HTMLButtonElement>("button", { name: /Made Up/ });
    expect(found.map((one) => one.disabled)).toEqual([true, true, false, false, false, false]);
    fireEvent.keyDown(searchBox(), { key: "Enter" });
    expect(readDraft(storage)!.picks["9"]?.player.name).toBe("Made Up008x");
  });

  it("asks for the teams in the order they pick, or name players in an auction", () => {
    open();
    expect(screen.getByLabelText("Teams, one a line, in draft order (12)")).toBeTruthy();
    press("Auction");
    expect(
      screen.getByLabelText("Teams, one a line, in the order they name players (12)"),
    ).toBeTruthy();
  });

  it("puts kept players and traded picks on the board before the start", async () => {
    const { storage } = open();
    press("Start the draft");
    await ready();
    press(/^3\.02.*Team 2, empty$/);
    fireEvent.change(screen.getByRole("combobox", { name: "Whose pick" }), {
      target: { value: "4" },
    });
    const change = within(screen.getByRole("region", { name: "Change a pick" }));
    const box = change.getByRole("searchbox", { name: "Player" });
    fireEvent.input(box, { target: { value: "up007" } });
    fireEvent.keyDown(box, { key: "Enter" });
    const kept = readDraft(storage)!;
    expect(kept.picks["26"]).toMatchObject({ kept: true });
    expect(kept.owners).toEqual({ 26: 4 });
    expect(kept.log).toEqual([]);
  });

  it("skips, pauses, and starts over only when told twice", () => {
    const { storage } = open();
    press("Start the draft");
    press("Skip for now");
    expect(screen.getByRole("status").textContent).toContain("Team 2");
    press("Pause");
    expect(screen.getByRole("timer").textContent).toBe("1:30 paused");
    press("Go on");
    press("Start over");
    expect(readDraft(storage)).not.toBeNull();
    press("Yes, clear this draft");
    expect(readDraft(storage)).toBeNull();
    expect(screen.getByRole("button", { name: "Start the draft" })).toBeTruthy();
  });

  it("runs without a connection once the list is kept, and says so when there is none", async () => {
    const storage = store();
    open(storage, offline);
    expect(await screen.findByText("We couldn't load the player list")).toBeTruthy();
    cleanup();
    open(storage);
    await waitFor(() => expect(storage.data.has(PLAYERS_KEY)).toBe(true));
    cleanup();
    open(storage, offline);
    press("Start the draft");
    draftPlayer(3);
    expect(readDraft(storage)!.picks["1"]?.player.name).toBe("Made Up003x");
  });

  it("opens a saved file and refuses another", async () => {
    const { storage } = open();
    const input = document.querySelector('input[type="file"]')!;
    const give = (text: string): void => {
      Object.defineProperty(input, "files", {
        configurable: true,
        value: [new File([text], "draft.json")],
      });
      fireEvent.change(input);
    };
    give("not a draft");
    expect(await screen.findByText("That file isn't a saved draft.")).toBeTruthy();
    const setup = { teams: ["Ann", "Bo", "Cy", "Dee"], rounds: 2 };
    give(JSON.stringify({ setup }));
    await waitFor(() => expect(readDraft(storage)?.setup.teams[0]).toBe("Ann"));
  });

  it("saves the files and opens the TV window", () => {
    open();
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    const printed = vi.fn();
    window.print = printed;
    const made: string[] = [];
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      made.push(this.download);
    });
    press("Start the draft");
    press("Save a file");
    press("Spreadsheet");
    press("Print team lists");
    press("Picture of the board");
    press("Open the TV window");
    expect(made).toEqual(["draft.json", "draft.csv"]);
    expect(printed).toHaveBeenCalled();
    expect(opened).toHaveBeenCalledWith("?tv", "handcuff-tv", expect.any(String));
    click.mockRestore();
    opened.mockRestore();
  });
});

describe("the TV window", () => {
  it("follows the hosting window, holds up each new pick, and comes back after closing", async () => {
    const storage = store();
    const host = open(storage);
    const tv = open(storage, online, true);
    const screenOf = within(tv.container as HTMLElement);
    expect(screenOf.getByText("Start the draft in the other window")).toBeTruthy();
    fireEvent.click(
      within(host.container as HTMLElement).getByRole("button", { name: "Start the draft" }),
    );
    await waitFor(() => expect(screenOf.getByRole("table")).toBeTruthy());
    await ready();
    draftPlayer(5);
    await waitFor(() => expect(screenOf.getAllByText("M. Up005x").length).toBe(1));
    expect(await screenOf.findByText("Made Up005x")).toBeTruthy();
    expect(screenOf.queryByRole("searchbox")).toBeNull();
    await act(() => new Promise<void>((done) => setTimeout(done, CARD_MS + 100)));
    expect(screenOf.queryByText("Made Up005x")).toBeNull();
    tv.unmount();
    const again = open(storage, online, true);
    expect(within(again.container as HTMLElement).getByText("M. Up005x")).toBeTruthy();
    // A card is only for picks made while the window watches.
    expect(within(again.container as HTMLElement).queryByText("Made Up005x")).toBeNull();
  }, 20_000);

  it("shows a board of 32 teams and 30 rounds", () => {
    const storage = store();
    const teams = Array.from({ length: 32 }, (_, at) => `T${at}`);
    const lineup = { QB: 1, RB: 2, WR: 2, TE: 1, FLEX: 1, K: 1, DEF: 1, BN: 21 };
    const draft = newDraft({ teams, rounds: 30, snake: true, lineup, seconds: 0 }, 0);
    storage.setItem("ontheclock.host.v1", JSON.stringify(draft));
    open(storage, offline, true);
    expect(screen.getAllByRole("cell")).toHaveLength(960);
  });
});
