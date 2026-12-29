// "My list" in a live draft: the person's own players in Who lasts and on the Advice tab,
// the star that puts one there, and the save behind it.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { GoneHit } from "../src/core/finder";
import {
  EMPTY_LIST,
  listChance,
  listTag,
  mostAtRisk,
  myList,
  noteId,
  starred,
  withTag,
} from "../src/core/my-list";
import { DraftStore } from "../src/core/state";
import { saveTag } from "../src/core/save-tag";
import { useTags } from "../src/dashboard/useTags";
import { tagsById, type PlayerTag, type TagKind, type TagsFetch } from "../src/core/tags";
import type { OddsRow } from "../src/core/view";
import { demoAuctionMessages, demoMessages, type ChannelMessage } from "../src/demo/scenario";
import { LivePanel, type LivePanelProps } from "../src/ui/LivePanel";
import type { SaveTag } from "../src/ui/useStars";
import { AT, NOW, demo } from "./helpers";

afterEach(cleanup);

const tag = (id: string, kind: TagKind | null, note = ""): PlayerTag => ({
  playerId: id,
  tag: kind,
  note,
});
const tags = (...list: PlayerTag[]) => tagsById(list);
const row = (id: string, name: string, next = 0.5, following: number | null = 0.1): OddsRow => ({
  playerId: id,
  name,
  position: "WR",
  nflTeam: "NYJ",
  injury: null,
  adp: 20,
  next,
  following,
});
const hit = (key: string, name: string, by = "Team 1, 1.01", playerId = key): GoneHit => ({
  playerId,
  key,
  name,
  position: "WR",
  by,
});

describe("who is on the list", () => {
  it("is a Target, a bargain or a Watch, however the id is spelled", () => {
    const mine = tags(
      tag("sleeper:1", "target"),
      tag("sleeper:2", "sleeper"),
      tag("sleeper:3", "watch"),
      tag("sleeper:4", "avoid"),
      tag("sleeper:5", null, "a note"),
    );
    expect(listTag(mine, "1")).toBe("target");
    expect(listTag(mine, "sleeper:2")).toBe("sleeper");
    expect(listTag(mine, "3")).toBe("watch");
    expect(listTag(mine, "4")).toBeNull();
    expect(listTag(mine, "5")).toBeNull();
    expect(listTag(mine, "6")).toBeNull();
    // Another site's id is never read as a Sleeper one.
    expect(listTag(mine, "espn:1")).toBeNull();
  });

  it("saves under the key the notes use, and never for another site's id", () => {
    expect(noteId("9221")).toBe("sleeper:9221");
    expect(noteId("sleeper:9221")).toBe("sleeper:9221");
    expect(noteId("KC")).toBe("sleeper:KC");
    expect(noteId("espn:4241389")).toBeNull();
    expect(noteId("yahoo:1")).toBeNull();
    expect(noteId("")).toBeNull();
    expect(noteId("a b")).toBeNull();
    expect(noteId("x".repeat(41))).toBeNull();
    expect(noteId("x".repeat(40))).toBe(`sleeper:${"x".repeat(40)}`);
  });
});

describe("myList", () => {
  it("is empty without list tags", () => {
    expect(myList(new Map(), [row("1", "A")], [])).toBe(EMPTY_LIST);
    expect(myList(tags(tag("sleeper:1", "avoid")), [row("1", "A")], [])).toBe(EMPTY_LIST);
  });

  it("keeps the table's order for the ones still there", () => {
    const mine = tags(tag("sleeper:3", "watch"), tag("sleeper:1", "target"));
    const list = myList(mine, [row("1", "A"), row("2", "B"), row("sleeper:3", "C")], []);
    expect(list.here.map((r) => r.name)).toEqual(["A", "C"]);
    expect(list).toMatchObject({ gone: [], unseen: 0, size: 2 });
  });

  it("names the taken ones latest first, with who took them", () => {
    const mine = tags(tag("sleeper:1", "target"), tag("sleeper:2", "sleeper"));
    const taken = [hit("sleeper:1", "A", "Team 4, 1.04"), hit("sleeper:2", "B", "Team 9, 1.09")];
    const list = myList(mine, [], taken);
    expect(list.gone.map((g) => [g.name, g.by, g.tag])).toEqual([
      ["B", "Team 9, 1.09", "sleeper"],
      ["A", "Team 4, 1.04", "target"],
    ]);
    expect(list.size).toBe(2);
  });

  it("goes by the pick's own key: a site's id equal to a listed number is nobody's", () => {
    const mine = tags(tag("sleeper:4034", "target"));
    // ESPN's id 4034 is another player; his key says who he really is.
    const other = hit("sleeper:7777", "Someone Else", "Team 2, 1.02", "4034");
    const unmatched = hit("espn:4034", "Unmatched", "Team 3, 1.03", "4034");
    const list = myList(mine, [row("4034", "Mine")], [other, unmatched]);
    expect(list.gone).toEqual([]);
    expect(list.here.map((r) => r.name)).toEqual(["Mine"]);
    // A pick with no key at all (an older page's board) is never matched by guess.
    const { key: _, ...bare } = hit("sleeper:4034", "Mine");
    expect(myList(mine, [], [bare]).gone).toEqual([]);
  });

  it("shows a taken player as gone even while an old table still lists him", () => {
    const mine = tags(tag("sleeper:1", "target"));
    const list = myList(mine, [row("1", "A")], [hit("sleeper:1", "A")]);
    expect(list.here).toEqual([]);
    expect(list.gone).toHaveLength(1);
  });

  it("counts the ones too far down for the table, and nobody twice", () => {
    const mine = tags(tag("sleeper:1", "target"), tag("sleeper:2", "watch"), tag("9", "target"));
    const list = myList(mine, [row("1", "A"), row("sleeper:1", "A again")], []);
    expect(list.here.map((r) => r.name)).toEqual(["A"]);
    expect(list.unseen).toBe(2);
    expect(list.size).toBe(3);
  });

  it("counts a player tagged under both spellings once", () => {
    const mine = tags(tag("sleeper:1", "target"), tag("1", "target"));
    expect(myList(mine, [row("1", "A")], [])).toMatchObject({ size: 1, unseen: 0 });
  });
});

describe("the line's players", () => {
  const rows = [
    row("1", "Safe", 0.9, 0.5),
    row("2", "Risky", 0.1, 0.02),
    row("3", "Unknown", 0.5, null),
  ];

  it("reads the chance to the next pick, or on your own turn to the one after", () => {
    expect(listChance(rows[0]!, true)).toBe(0.9);
    expect(listChance(rows[0]!, false)).toBe(0.5);
    expect(listChance(rows[2]!, false)).toBeNull();
  });

  it("puts the likeliest to be taken first and an unknown chance last", () => {
    expect(mostAtRisk(rows, true, 3).map((r) => r.name)).toEqual(["Risky", "Unknown", "Safe"]);
    expect(mostAtRisk(rows, false, 2).map((r) => r.name)).toEqual(["Risky", "Safe"]);
    // The table's own order is left alone.
    expect(rows.map((r) => r.name)).toEqual(["Safe", "Risky", "Unknown"]);
    expect(mostAtRisk([], true, 3)).toEqual([]);
  });
});

describe("a pressed star", () => {
  it("makes an untagged player a Target and keeps a list tag he has", () => {
    expect(starred(new Map(), "sleeper:1", true)).toEqual(tag("sleeper:1", "target"));
    const mine = tags(tag("sleeper:1", "watch", "camp buzz"), tag("sleeper:2", "avoid", "hurt"));
    expect(starred(mine, "sleeper:1", true)).toEqual(tag("sleeper:1", "watch", "camp buzz"));
    // A player to avoid who is starred is wanted now; what was written about him stays.
    expect(starred(mine, "sleeper:2", true)).toEqual(tag("sleeper:2", "target", "hurt"));
  });

  it("taken off again keeps the note and drops the tag", () => {
    const mine = tags(tag("1", "target", "love him"));
    expect(starred(mine, "sleeper:1", false)).toEqual(tag("sleeper:1", null, "love him"));
    expect(starred(new Map(), "sleeper:1", false)).toEqual(tag("sleeper:1", null));
  });

  it("replaces the old entry under either spelling, and drops an empty one", () => {
    const mine = tags(tag("1", "watch"), tag("sleeper:2", "target"));
    const next = withTag(mine, tag("sleeper:1", "target"));
    expect([...next.keys()].sort()).toEqual(["sleeper:1", "sleeper:2"]);
    expect(next.get("sleeper:1")?.tag).toBe("target");
    expect(mine.get("1")?.tag).toBe("watch"); // the old map is not changed
    expect(withTag(next, tag("sleeper:2", null)).has("sleeper:2")).toBe(false);
    expect(withTag(next, tag("sleeper:2", null, "note")).get("sleeper:2")?.note).toBe("note");
  });
});

describe("saveTag", () => {
  const answer = (status: number) => ({ status, json: () => Promise.resolve(null), headers: null });

  it("puts the tag on the player's own address, and leaves the note to the server", async () => {
    const calls: [string, Parameters<TagsFetch>[1]][] = [];
    const fetchFn: TagsFetch = (url, init) => {
      calls.push([url, init]);
      return Promise.resolve(answer(200));
    };
    const saved = await saveTag(fetchFn, "https://x.example", "", tag("sleeper:92", "target", "n"));
    expect(saved).toBe(true);
    expect(calls).toHaveLength(1);
    expect(calls[0]![0]).toBe("https://x.example/api/v1/board/notes/sleeper%3A92");
    expect(calls[0]![1].method).toBe("PUT");
    expect(JSON.parse(calls[0]![1].body ?? "")).toEqual({ tag: "target" });
  });

  it("is false for a full notebook, a signed-out session, a broken server and no answer", async () => {
    for (const status of [409, 401, 422, 500, 204]) {
      const fetchFn: TagsFetch = () => Promise.resolve(answer(status));
      expect(await saveTag(fetchFn, "https://x.example", "", tag("sleeper:1", null))).toBe(false);
    }
    const down: TagsFetch = () => Promise.reject(new Error("offline"));
    expect(await saveTag(down, "https://x.example", "", tag("sleeper:1", "target"))).toBe(false);
  });

  it("gives up on an answer that never comes", async () => {
    // As a real fetch: the time limit's abort ends the wait.
    const never: TagsFetch = (_url, init) =>
      new Promise((_ok, fail) =>
        init.signal.addEventListener("abort", () => fail(new Error("aborted"))),
      );
    expect(await saveTag(never, "https://x.example", "", tag("sleeper:1", "target"), 20)).toBe(
      false,
    );
  });
});

// ---------------------------------------------------------------- the panel

/** The demo draft: players are `sleeper:9000` on, taken in order. Slot 7 is on the clock
 * after 30 picks and four picks away after 26. */
const ID = { hill: 9024, wilson: 9026, jsn: 9027, hurts: 9029, mcbride: 9030, kyren: 9031 };
const key = (n: number) => `sleeper:${n}`;

function live(
  picksMade: number,
  extra: Partial<LivePanelProps> = {},
  messages: readonly ChannelMessage[] = demoMessages(demo({ picksMade, lastPickAt: AT })),
) {
  const store = new DraftStore();
  store.dispatch({ kind: "status", status: { phase: "open" }, at: NOW });
  for (const message of messages) store.dispatch({ kind: "message", message, heardAt: NOW });
  const props: LivePanelProps = {
    store,
    slot: 7,
    now: () => NOW,
    onChooseSlot: () => undefined,
    onRetry: () => undefined,
    // Read, and nothing kept: a star waits for the tags.
    tags: new Map(),
    ...extra,
  };
  return { store, props, ...render(<LivePanel {...props} />) };
}

const openTab = (name: string) => fireEvent.click(screen.getByRole("tab", { name }));
const mineChip = () => screen.queryByRole("button", { name: /^My list/ });
const star = (name: string) => screen.queryByRole("button", { name: `${name} on my list` });
const table = (name: string) => screen.getByRole("table", { name });
const names = (part: HTMLElement) =>
  [...part.querySelectorAll(".otc-row .otc-player-name")].map((n) => n.firstChild?.textContent);

describe("the panel without a list", () => {
  it("is as it was: no stars, no filter, no line", () => {
    live(26);
    expect(screen.queryByText("My list")).toBeNull();
    openTab("Who lasts");
    expect(mineChip()).toBeNull();
    expect(document.querySelector(".otc-star")).toBeNull();
  });

  it("offers the star and an empty list where a star can be saved", () => {
    live(26, { saveTag: () => Promise.resolve(true) });
    // Nothing on the Advice tab until there is a list.
    expect(document.querySelector(".otc-mine-line")).toBeNull();
    openTab("Who lasts");
    expect(star("Garrett Wilson")?.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(mineChip()!);
    expect(
      screen.getByText("Nobody on your list yet. Tap the star beside a player to put him on it."),
    ).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });
});

describe("the list from the prep board, where nothing can be saved", () => {
  const mine = tags(
    tag(key(ID.hill), "target"),
    tag(key(ID.jsn), "target"),
    tag(key(ID.kyren), "watch"),
    tag(key(ID.wilson), "avoid"),
    tag("sleeper:1", "sleeper"),
  );

  it("filters Who lasts to the person's players, and names the taken with who took them", () => {
    live(26, { tags: mine });
    openTab("Who lasts");
    const all = names(table("Chance each player is still available"));
    const chip = mineChip()!;
    expect(chip.getAttribute("aria-label")).toBe("My list, 4");
    expect(chip.getAttribute("aria-pressed")).toBe("false");
    expect(document.querySelector(".otc-star")).toBeNull();
    fireEvent.click(chip);
    expect(chip.getAttribute("aria-pressed")).toBe("true");
    expect(names(table("My list"))).toEqual(["Jaxon Smith-Njigba", "Kyren Williams"]);
    const gone = screen.getByRole("list", { name: "Already drafted" });
    expect(within(gone).getByText("Tyreek Hill")).toBeTruthy();
    expect(within(gone).getByText(/^Gone: .+, 3\.01$/)).toBeTruthy();
    expect(
      screen.getByText("1 more on your list is further down than this table goes."),
    ).toBeTruthy();
    // Off again: the whole table, in the order it had.
    fireEvent.click(chip);
    expect(names(table("Chance each player is still available"))).toEqual(all);
    expect(screen.queryByRole("list", { name: "Already drafted" })).toBeNull();
  });

  it("is narrowed by a position and a name like the table", () => {
    live(26, { tags: mine });
    openTab("Who lasts");
    fireEvent.click(mineChip()!);
    fireEvent.click(screen.getByRole("button", { name: "RB" }));
    expect(names(table("My list"))).toEqual(["Kyren Williams"]);
    expect(screen.queryByText("Tyreek Hill")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "QB" }));
    expect(screen.getByText("No QB like that on your list")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    fireEvent.input(screen.getByRole("searchbox"), { target: { value: "hill" } });
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByText("Tyreek Hill")).toBeTruthy();
  });

  it("says so when everyone on it has been taken", () => {
    live(30, { tags: tags(tag(key(ID.hill), "target"), tag(key(ID.jsn), "watch")) });
    openTab("Who lasts");
    fireEvent.click(mineChip()!);
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getAllByText(/^Gone: /)).toHaveLength(2);
    expect(screen.queryByText("Everyone on your list has been taken.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "TE" }));
    expect(screen.getByText("No TE like that on your list")).toBeTruthy();
  });

  it("leaves the order and numbers of Who lasts alone", () => {
    const plain = live(26);
    openTab("Who lasts");
    const before = table("Chance each player is still available").textContent;
    plain.unmount();
    live(26, { tags: tags(tag(key(ID.jsn), "target", "note")) });
    openTab("Who lasts");
    const after = table("Chance each player is still available").textContent;
    expect(after?.replace("Target: note", "")).toBe(before);
  });
});

describe("the list's line on the Advice tab", () => {
  const mine = tags(
    tag(key(ID.hill), "target"),
    tag(key(ID.jsn), "target"),
    tag(key(ID.kyren), "watch"),
    tag(key(ID.mcbride), "sleeper"),
    tag(key(ID.hurts), "target"),
  );
  const line = () => document.querySelector<HTMLElement>(".otc-mine-line");
  const shown = () => [...line()!.querySelectorAll(".otc-mine-one")].map((n) => n.textContent);

  it("names the players likeliest to go before the next pick, and counts the rest", () => {
    live(26, { tags: mine });
    expect(shown()).toEqual(["J. Smith-Njigba46%", "J. Hurts62%", "T. McBride69%"]);
    expect(line()!.querySelector(".otc-sr")!.textContent).toBe(
      "My list: Jaxon Smith-Njigba 46% to last, Jalen Hurts 62% to last, " +
        "Trey McBride 69% to last, 1 more, 1 taken. Open my list.",
    );
    const rest = [...line()!.querySelectorAll(".otc-mine-rest")].map((n) => n.textContent);
    // A phone's width names one player, a wide one three: each counts what it leaves out.
    expect(rest).toEqual(["+3 · 1 gone", "+1 · 1 gone"]);
    expect(line()!.querySelector('.otc-mine-one[data-wide="true"]')).toBeTruthy();
    expect(line()!.querySelector(".otc-mine-one")!.getAttribute("data-level")).toBe("mid");
  });

  it("on your own turn shows the chance to the pick after", () => {
    live(30, { tags: mine });
    expect(shown()).toEqual(["T. McBride7%", "K. Williams9%"]);
    expect(line()!.querySelector(".otc-sr")!.textContent).toBe(
      "My list: Trey McBride 7% to last, Kyren Williams 9% to last, 3 taken. Open my list.",
    );
    expect(line()!.querySelector(".otc-mine-one")!.getAttribute("data-level")).toBe("low");
  });

  it("opens Who lasts on the list", () => {
    live(26, { tags: mine });
    fireEvent.click(line()!);
    expect(screen.getByRole("tab", { name: "Who lasts" }).getAttribute("aria-selected")).toBe(
      "true",
    );
    expect(mineChip()!.getAttribute("aria-pressed")).toBe("true");
    expect(names(table("My list"))).toHaveLength(4);
  });

  it("still leads to the list when all of it is gone or out of the table's reach", () => {
    const gone = live(30, { tags: tags(tag(key(ID.hill), "target")) });
    expect(line()!.textContent).toBe("My list: 1 taken. Open my list.My list1 gone1 gone");
    gone.unmount();
    live(30, { tags: tags(tag("sleeper:1", "target")) });
    expect(line()!.querySelector(".otc-sr")!.textContent).toBe(
      "My list: none in this table. Open my list.",
    );
    expect(line()!.querySelector(".otc-mine-rest")!.textContent).toBe("further down");
  });

  it("gives way to the finder, and is not drawn in an auction", () => {
    const snake = live(30, { tags: mine });
    fireEvent.click(screen.getByRole("button", { name: "Find a player" }));
    expect(line()).toBeNull();
    snake.unmount();
    live(30, { tags: mine }, demoAuctionMessages(demo({ lastPickAt: AT })));
    expect(line()).toBeNull();
  });
});

describe("the star", () => {
  const saver = (answer: boolean | Promise<boolean> = true) =>
    vi.fn<SaveTag>(() => Promise.resolve(answer));

  it("puts a player on the list at once and saves him as a Target", async () => {
    const save = saver();
    live(26, { saveTag: save });
    openTab("Who lasts");
    fireEvent.click(star("Kyren Williams")!);
    expect(star("Kyren Williams")!.getAttribute("aria-pressed")).toBe("true");
    expect(save).toHaveBeenCalledTimes(1);
    expect(save).toHaveBeenCalledWith({ playerId: key(ID.kyren), tag: "target", note: "" });
    expect(mineChip()!.getAttribute("aria-label")).toBe("My list, 1");
    await waitFor(() => expect(star("Kyren Williams")!.hasAttribute("data-failed")).toBe(false));
    // The star says it: no "Target" badge beside it.
    const cell = star("Kyren Williams")!.closest(".otc-starred")!;
    expect(cell.querySelector(".otc-tag")).toBeNull();
    // On the Advice tab, where there is no star, the badge does.
    openTab("Advice");
    expect(document.querySelector(".otc-mine-line")).toBeTruthy();
    expect(document.querySelector('.otc-tag[data-tag="target"]')).toBeTruthy();
  });

  it("takes him off again and keeps what was written about him", async () => {
    const save = saver();
    live(26, { saveTag: save, tags: tags(tag(key(ID.kyren), "watch", "camp buzz")) });
    openTab("Who lasts");
    const cell = star("Kyren Williams")!.closest(".otc-starred")!;
    expect(star("Kyren Williams")!.getAttribute("aria-pressed")).toBe("true");
    expect(cell.querySelector('.otc-tag[data-tag="watch"]')).toBeTruthy();
    fireEvent.click(star("Kyren Williams")!);
    expect(star("Kyren Williams")!.getAttribute("aria-pressed")).toBe("false");
    expect(save).toHaveBeenCalledWith({ playerId: key(ID.kyren), tag: null, note: "camp buzz" });
    expect(cell.querySelector('.otc-tag[data-tag="note"]')).toBeTruthy();
    // And back on: a Target now, the note still his.
    fireEvent.click(star("Kyren Williams")!);
    await waitFor(() =>
      expect(save).toHaveBeenLastCalledWith({
        playerId: key(ID.kyren),
        tag: "target",
        note: "camp buzz",
      }),
    );
  });

  it("goes back and says so when the save fails, and can be tried again", async () => {
    const save = vi
      .fn<SaveTag>()
      .mockResolvedValueOnce(false)
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(true);
    live(26, { saveTag: save });
    openTab("Who lasts");
    const button = () => star("Garrett Wilson")!;
    for (const _ of [1, 2]) {
      fireEvent.click(button());
      expect(button().getAttribute("aria-pressed")).toBe("true");
      await waitFor(() => expect(button().getAttribute("data-failed")).toBe("true"));
      expect(button().getAttribute("aria-pressed")).toBe("false");
      expect(within(button()).getByRole("status").textContent).toBe("Not saved. Try again.");
    }
    fireEvent.click(button());
    await waitFor(() => expect(save).toHaveBeenCalledTimes(3));
    await waitFor(() => expect(button().hasAttribute("data-failed")).toBe(false));
    expect(button().getAttribute("aria-pressed")).toBe("true");
  });

  it("a failed save puts back the tag he had, not none", async () => {
    live(26, { saveTag: saver(false), tags: tags(tag(key(ID.wilson), "sleeper", "cheap")) });
    openTab("Who lasts");
    fireEvent.click(star("Garrett Wilson")!);
    expect(star("Garrett Wilson")!.getAttribute("aria-pressed")).toBe("false");
    await waitFor(() => expect(star("Garrett Wilson")!.getAttribute("aria-pressed")).toBe("true"));
    const cell = star("Garrett Wilson")!.closest(".otc-starred")!;
    expect(cell.querySelector('.otc-tag[data-tag="sleeper"]')).toBeTruthy();
  });

  it("a second press before the first is saved wins", async () => {
    let finish: (saved: boolean) => void = () => undefined;
    const save = vi
      .fn<SaveTag>()
      .mockImplementationOnce(() => new Promise<boolean>((done) => (finish = done)))
      .mockResolvedValue(true);
    live(26, { saveTag: save });
    openTab("Who lasts");
    fireEvent.click(star("Garrett Wilson")!); // on, still saving
    fireEvent.click(star("Garrett Wilson")!); // off, saved
    await waitFor(() => expect(save).toHaveBeenCalledTimes(2));
    finish(false); // the first one fails late: it must not put the star back on
    await new Promise((done) => setTimeout(done, 0));
    expect(star("Garrett Wilson")!.getAttribute("aria-pressed")).toBe("false");
  });

  it("offers no star before the tags arrive, so a note can't be written over", async () => {
    const save = saver();
    const { props, rerender } = live(26, { saveTag: save, tags: undefined });
    openTab("Who lasts");
    expect(document.querySelector(".otc-star")).toBeNull();
    rerender(<LivePanel {...props} tags={tags(tag(key(ID.kyren), "watch", "camp buzz"))} />);
    await waitFor(() => expect(star("Kyren Williams")!.getAttribute("aria-pressed")).toBe("true"));
    fireEvent.click(star("Kyren Williams")!);
    expect(save).toHaveBeenCalledWith({ playerId: key(ID.kyren), tag: null, note: "camp buzz" });
  });

  it.each([
    ["answers with nothing", () => Promise.resolve(null)],
    ["fails", () => Promise.reject(new Error("offline"))],
  ])("offers no star when the read of the tags %s", async (_, load) => {
    const { props } = live(26, { saveTag: saver(), tags: undefined });
    cleanup();
    function Read() {
      return <LivePanel {...props} tags={useTags(load, "key")} />;
    }
    render(<Read />);
    await new Promise((done) => setTimeout(done, 0));
    openTab("Who lasts");
    expect(screen.getByRole("table", { name: /still available/ })).toBeTruthy();
    expect(document.querySelector(".otc-star")).toBeNull();
  });

  it("makes a player to avoid a Target, and shows what other tags say", () => {
    const save = saver();
    live(26, {
      saveTag: save,
      tags: tags(tag(key(ID.wilson), "avoid"), tag(key(ID.jsn), "target", "wr1")),
    });
    openTab("Who lasts");
    const cellOf = (name: string) => star(name)!.closest(".otc-starred")!;
    expect(star("Garrett Wilson")!.getAttribute("aria-pressed")).toBe("false");
    expect(cellOf("Garrett Wilson").querySelector('.otc-tag[data-tag="avoid"]')).toBeTruthy();
    // A Target with a note keeps its badge: the note is read from it.
    expect(cellOf("Jaxon Smith-Njigba").querySelector(".otc-tag")?.textContent).toBe("Target: wr1");
    fireEvent.click(star("Garrett Wilson")!);
    expect(save).toHaveBeenCalledWith({ playerId: key(ID.wilson), tag: "target", note: "" });
  });

  it("has a name, a pressed state and a row of its own for every player shown", () => {
    live(26, { saveTag: saver() });
    openTab("Who lasts");
    const rows = table("Chance each player is still available").querySelectorAll(".otc-row");
    const stars = document.querySelectorAll(".otc-star");
    expect(stars).toHaveLength(rows.length);
    for (const one of stars) {
      expect(one.getAttribute("aria-label")).toMatch(/ on my list$/);
      expect(one.getAttribute("type")).toBe("button");
    }
  });
});
