import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import type { BoardFetch } from "../src/board/load";
import {
  MAX_FILE_BYTES,
  MAX_NOTES,
  notesFileName,
  notesFileText,
  parseNotesFile,
  planLoad,
  planText,
} from "../src/board/notes-file";
import type { BoardOut, BoardPlayer, NoteOut } from "../src/core/api.gen";

beforeAll(() => {
  // The notes in these tests are dated in 2027; a date after "now" counts as unknown.
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2027-08-20T12:00:00Z") });
});
afterAll(() => vi.useRealTimers());

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function player(n: number): BoardPlayer {
  return {
    playerId: `sleeper:${n}`,
    name: `Player ${n}`,
    position: "WR",
    team: "KC",
    points: 300 - n,
    value: 100 - n,
    valueRank: n,
    overallTier: 1,
    positionTier: 1,
    adp: n,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
    bye: null,
  };
}

const BOARD: BoardOut = {
  season: "2027",
  standsInFor: null,
  picksFrom: "sleeper",
  unread: false,
  source: "madeup",
  teams: 12,
  ppr: 1,
  passTd: 4,
  superflex: false,
  listField: "adp_ppr",
  adpSeason: null,
  researchUsed: false,
  adpDays: 7,
  historyDays: 8,
  replacement: { RB: 150 },
  players: [1, 2, 3, 4].map(player),
};

const note = (
  n: number,
  tag: NoteOut["tag"],
  text: string,
  at = "2027-07-01T10:00:00Z",
): NoteOut => ({
  playerId: `sleeper:${n}`,
  tag,
  note: text,
  updatedAt: at,
});

class Memory {
  readonly items = new Map<string, string>();
  getItem(key: string): string | null {
    return this.items.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.items.set(key, value);
  }
  removeItem(key: string): void {
    this.items.delete(key);
  }
}

/** A server that keeps notes between calls, like the real one, and can start failing. */
function server(start: NoteOut[] = [], failAfter = Infinity, limitAt = 0) {
  const store = new Map(start.map((n) => [n.playerId, n]));
  let puts = 0;
  const fetch: BoardFetch = (url, init) => {
    const reply = (status: number, body: unknown) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (url.includes("/api/v1/board/notes/") && init.method === "PUT") {
      puts += 1;
      if (puts === limitAt) return reply(429, {});
      if (puts > failAfter) return reply(503, {});
      const body = JSON.parse(init.body ?? "{}") as { tag: NoteOut["tag"]; note: string };
      const id = decodeURIComponent(url.split("/").at(-1) ?? "");
      if (body.tag === null && body.note === "") {
        store.delete(id);
        return reply(200, null);
      }
      const saved = {
        playerId: id,
        tag: body.tag,
        note: body.note,
        updatedAt: "2027-08-01T00:00:00Z",
      };
      store.set(id, saved);
      return reply(200, saved);
    }
    if (url.endsWith("/api/v1/board/notes")) return reply(200, [...store.values()]);
    return reply(200, BOARD);
  };
  return { fetch, store, puts: () => puts };
}

const waits = vi.fn(() => Promise.resolve());
const SAVED = new Date("2027-08-20T12:00:00Z");

describe("the notes file", () => {
  it("holds only ids, tags, text and dates, with the player's name", () => {
    const text = notesFileText(
      [note(2, "avoid", "no"), note(1, "target", "yes"), note(3, null, "")],
      (id) => (id === "sleeper:1" ? "Player 1" : undefined),
      SAVED,
    );
    const body = JSON.parse(text) as { notes: Record<string, unknown>[]; [k: string]: unknown };
    expect(Object.keys(body).sort()).toEqual(["kind", "notes", "savedAt", "version"]);
    expect(body.notes).toEqual([
      {
        playerId: "sleeper:1",
        name: "Player 1",
        tag: "target",
        note: "yes",
        updatedAt: note(1, null, "").updatedAt,
      },
      { playerId: "sleeper:2", tag: "avoid", note: "no", updatedAt: note(2, null, "").updatedAt },
    ]);
    expect(notesFileName(SAVED)).toBe("handcuff-draft-notes-2027-08-20.json");
  });

  it("reads back what it wrote", () => {
    const text = notesFileText(
      [note(1, "target", "yes"), note(2, null, "just text")],
      () => undefined,
      SAVED,
    );
    const parsed = parseNotesFile(text);
    expect(parsed.kind).toBe("ok");
    if (parsed.kind === "ok")
      expect(parsed.notes.map((n) => [n.playerId, n.tag, n.note])).toEqual([
        ["sleeper:1", "target", "yes"],
        ["sleeper:2", null, "just text"],
      ]);
  });

  const file = (notes: unknown, extra: object = {}) =>
    JSON.stringify({ kind: "ontheclock-draft-notes", version: 1, notes, ...extra });
  const good = {
    playerId: "sleeper:1",
    tag: "target",
    note: "x",
    updatedAt: "2027-07-01T00:00:00Z",
  };

  it.each([
    ["not json", "<html>"],
    ["a list", "[]"],
    ["null", "null"],
    ["another kind of file", JSON.stringify({ kind: "other", version: 1, notes: [] })],
    ["a newer version", file([], { version: 2 })],
    ["no list", JSON.stringify({ kind: "ontheclock-draft-notes", version: 1 })],
    ["a player id with a path in it", file([{ ...good, playerId: "sleeper:../x" }])],
    ["a player of another platform", file([{ ...good, playerId: "espn:1" }])],
    ["an unknown tag", file([{ ...good, tag: "star" }])],
    ["a note that is not text", file([{ ...good, note: 5 }])],
    ["a note that is too long", file([{ ...good, note: "x".repeat(501) }])],
    ["an entry that is not an object", file([5])],
    ["the same player twice", file([good, good])],
    [
      "too many notes",
      file(
        Array.from({ length: MAX_NOTES + 1 }, (_, i) => ({ ...good, playerId: `sleeper:${i}` })),
      ),
    ],
    ["a huge file", "x".repeat(MAX_FILE_BYTES + 1)],
  ])("refuses %s with one sentence", (_name, text) => {
    const parsed = parseNotesFile(text);
    expect(parsed.kind).toBe("bad");
    if (parsed.kind === "bad") {
      expect(parsed.message).toMatch(/Nothing was changed\.$/);
      expect(parsed.message.split(". ").length).toBeLessThanOrEqual(2);
    }
  });

  it("ignores extra fields, such as an account number, and empty notes", () => {
    const parsed = parseNotesFile(
      file(
        [
          { ...good, account: "acct-9", email: "a@b.c" },
          { ...good, playerId: "sleeper:2", tag: null, note: "" },
        ],
        {
          account: "acct-9",
        },
      ),
    );
    expect(parsed).toEqual({
      kind: "ok",
      notes: [
        { playerId: "sleeper:1", tag: "target", note: "x", updatedMs: Date.parse(good.updatedAt) },
      ],
    });
  });

  it("plans adds, newer changes, kept newer notes and unchanged notes", () => {
    const have = new Map(
      [
        note(1, "target", "same"),
        note(2, "avoid", "old text", "2027-06-01T00:00:00Z"),
        note(3, "watch", "my newer text", "2027-08-10T00:00:00Z"),
        note(4, "target", "kept: file has no date"),
      ].map((n) => [n.playerId, n]),
    );
    const incoming = [
      { playerId: "sleeper:1", tag: "target" as const, note: "same", updatedMs: 0 },
      {
        playerId: "sleeper:2",
        tag: "sleeper" as const,
        note: "new text",
        updatedMs: Date.parse("2027-07-01"),
      },
      {
        playerId: "sleeper:3",
        tag: "avoid" as const,
        note: "file's older text",
        updatedMs: Date.parse("2027-07-01"),
      },
      { playerId: "sleeper:4", tag: null, note: "undated", updatedMs: 0 },
      { playerId: "sleeper:5", tag: "target" as const, note: "brand new", updatedMs: 0 },
    ];
    const plan = planLoad(have, incoming);
    expect(plan.add.map((n) => n.playerId)).toEqual(["sleeper:5"]);
    expect(plan.change.map((n) => n.playerId)).toEqual(["sleeper:2"]);
    expect([plan.keep, plan.same, plan.tooMany]).toEqual([2, 1, false]);
    expect(planText(plan)).toBe(
      "Loading will add 1 note and change 1 note. 2 notes stay as they are, because yours is newer.",
    );
  });

  it("says nothing would change for a file already loaded, and refuses to pass the limit", () => {
    const have = new Map([[note(1, "target", "x").playerId, note(1, "target", "x")]]);
    const same = planLoad(have, [
      { playerId: "sleeper:1", tag: "target", note: "x", updatedMs: 0 },
    ]);
    expect(planText(same)).toBe("");
    const many = Array.from({ length: MAX_NOTES }, (_, i) => ({
      playerId: `sleeper:${i + 10}`,
      tag: "watch" as const,
      note: "",
      updatedMs: 0,
    }));
    const over = planLoad(have, many);
    expect(over.tooMany).toBe(true);
    expect(planText(over)).toMatch(/Nothing was changed\.$/);
  });
});

describe("saving and loading on My notes", () => {
  let shared: { name: string; text: string } | null;
  beforeEach(() => {
    shared = null;
    Object.defineProperty(navigator, "canShare", { value: () => true, configurable: true });
    Object.defineProperty(navigator, "share", {
      configurable: true,
      value: async (data: { files: File[] }) => {
        const f = data.files[0] as File;
        shared = { name: f.name, text: await f.text() };
      },
    });
  });

  const open = async (api: ReturnType<typeof server>) => {
    render(
      <BoardApp
        serverUrl="https://otc.example"
        storage={new Memory()}
        fetch={api.fetch}
        wait={waits}
      />,
    );
    await screen.findByText("Overall tiers");
    fireEvent.click(screen.getByRole("button", { name: "My notes" }));
    await screen.findByRole("region", { name: "My notes" });
  };
  const choose = (text: string, name = "notes.json") => {
    const input = screen.getByLabelText<HTMLInputElement>("Notes file");
    fireEvent.change(input, {
      target: { files: [new File([text], name, { type: "application/json" })] },
    });
  };

  it("saves, then restores into an empty store for a new account", async () => {
    const first = server([note(1, "target", "my guy"), note(2, "avoid", "hurt twice")]);
    await open(first);
    fireEvent.click(screen.getByRole("button", { name: "Save my notes to a file" }));
    await screen.findByText(/handed over/);
    expect(shared?.name).toMatch(/^handcuff-draft-notes-\d{4}-\d\d-\d\d\.json$/);
    const text = shared?.text ?? "";
    expect(text).toContain("Player 1");
    cleanup();
    // A new visit: the address a tab left behind would open there again.
    history.replaceState(null, "", " ");

    const fresh = server();
    await open(fresh);
    expect(screen.getByText(/Nothing tagged yet/)).toBeTruthy();
    choose(text);
    const group = await screen.findByRole("group", { name: "Load these notes?" });
    expect(within(group).getByText("Loading will add 2 notes and change 0 notes.")).toBeTruthy();
    expect(fresh.puts()).toBe(0); // nothing is written before the person agrees
    fireEvent.click(within(group).getByRole("button", { name: "Load them" }));
    await screen.findByText("Loaded 2 notes.");
    expect([...fresh.store.values()].map((n) => [n.playerId, n.tag, n.note])).toEqual([
      ["sleeper:1", "target", "my guy"],
      ["sleeper:2", "avoid", "hurt twice"],
    ]);
    const mine = screen.getByRole("region", { name: "My notes" });
    expect(within(mine).getByText("Player 1")).toBeTruthy();

    // loading the same file again changes nothing
    choose(text);
    await screen.findByText("Everything in this file is already in your notes.");
    expect(fresh.puts()).toBe(2);
  });

  it("falls back to a download where there is no share sheet", async () => {
    Object.defineProperty(navigator, "share", { value: undefined, configurable: true });
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await open(server([note(1, "target", "x")]));
    fireEvent.click(screen.getByRole("button", { name: "Save my notes to a file" }));
    await screen.findByText("Your notes were saved to a file.");
    expect(click).toHaveBeenCalledOnce();
  });

  it.each([
    ["broken", "{nope"],
    ["foreign", JSON.stringify({ kind: "other" })],
    ["oversized", "x".repeat(MAX_FILE_BYTES + 1)],
  ])("a %s file gives one clear sentence and changes nothing", async (_n, text) => {
    const api = server([note(1, "target", "keep me")]);
    await open(api);
    choose(text);
    const status = await screen.findByText(/Nothing was changed\.$/);
    expect(status.textContent).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Load these notes?" })).toBeNull();
    expect(api.puts()).toBe(0);
    expect([...api.store.keys()]).toEqual(["sleeper:1"]);
  });

  it("cancel writes nothing; a failure stops with a count and a second load finishes", async () => {
    const list = Array.from({ length: 3 }, (_, i) => note(i + 1, "watch", `n${i + 1}`));
    const text = notesFileText(list, () => undefined, SAVED);
    const api = server([], 1);
    await open(api);
    choose(text);
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(api.puts()).toBe(0);
    choose(text);
    fireEvent.click(await screen.findByRole("button", { name: "Load them" }));
    await screen.findByText(
      /^Loaded 1 of 3 notes, then stopped: .*Load the same file again to finish\.$/,
    );
    expect(api.store.size).toBe(1);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Load notes from a file" })).toBeTruthy(),
    );
  });

  it("keeps the newer text already saved", async () => {
    const api = server([note(1, "target", "mine, typed later", "2027-08-10T00:00:00Z")]);
    await open(api);
    choose(
      notesFileText(
        [note(1, "avoid", "from the file", "2027-07-01T00:00:00Z"), note(2, "watch", "x")],
        () => undefined,
        SAVED,
      ),
    );
    const group = await screen.findByRole("group", { name: "Load these notes?" });
    expect(group.textContent).toContain("1 note stays as it is, because yours is newer.");
    fireEvent.click(within(group).getByRole("button", { name: "Load them" }));
    await screen.findByText("Loaded 1 note.");
    expect(api.store.get("sleeper:1")?.note).toBe("mine, typed later");
  });

  it("shows note text as text, never as HTML", async () => {
    const api = server();
    await open(api);
    choose(
      notesFileText([note(1, "target", '<img src=x onerror="alert(1)">')], () => undefined, SAVED),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Load them" }));
    await screen.findByText("Loaded 1 note.");
    // The only pictures are the player's own (ui/PlayerPic.tsx).
    const others = [...document.querySelectorAll("img")].filter((i) => !i.closest(".op-pic"));
    expect(others).toEqual([]);
    expect(screen.getByText(/<img src=x/)).toBeTruthy();
  });

  it("does nothing but say so when the saved notes can't be read", async () => {
    const api = server([note(1, "target", "newer, typed later", "2027-08-10T00:00:00Z")]);
    const real = api.fetch;
    let down = false;
    const fetch: BoardFetch = (url, init) =>
      down && url.endsWith("/board/notes")
        ? Promise.resolve({ status: 503, json: () => Promise.resolve({}) })
        : real(url, init);
    await open({ ...api, fetch });
    down = true;
    fireEvent.click(screen.getByRole("button", { name: "Save my notes to a file" }));
    await screen.findByText(/couldn't be read just now, so nothing was done/);
    expect(shared).toBeNull();
    choose(
      notesFileText([note(1, "avoid", "old", "2027-07-01T00:00:00Z")], () => undefined, SAVED),
    );
    await screen.findByText(/couldn't be read just now, so nothing was done/);
    expect(screen.queryByRole("group", { name: "Load these notes?" })).toBeNull();
    expect(api.puts()).toBe(0);
  });

  it("does not say saved when the share sheet is closed", async () => {
    Object.defineProperty(navigator, "share", {
      configurable: true,
      value: () => Promise.reject(Object.assign(new Error("x"), { name: "AbortError" })),
    });
    await open(server([note(1, "target", "x")]));
    fireEvent.click(screen.getByRole("button", { name: "Save my notes to a file" }));
    await screen.findByText("Not saved.");
    expect(screen.queryByText("Your notes were saved to a file.")).toBeNull();
  });
});

describe("file edge cases", () => {
  const n = (c: string) =>
    Array.from({ length: MAX_NOTES }, (_, i) =>
      note(i, "target", c.repeat(c === "😀" ? 250 : 500)),
    );
  it.each(["a", "é", "—", "😀", "\n"])("accepts a full file of %j notes", (c) => {
    const text = notesFileText(n(c), () => "Player Name Long", SAVED);
    expect(new Blob([text]).size).toBeLessThanOrEqual(MAX_FILE_BYTES);
    expect(parseNotesFile(text).kind).toBe("ok");
  });
  it("reads a file that starts with a byte order mark", () => {
    const text = "\uFEFF" + notesFileText([note(1, "target", "x")], () => undefined, SAVED);
    expect(parseNotesFile(text).kind).toBe("ok");
  });
  it("never lets a date in the future win over a saved note", () => {
    const text = JSON.stringify({
      kind: "ontheclock-draft-notes",
      version: 1,
      notes: [
        { playerId: "sleeper:1", tag: "avoid", note: "f", updatedAt: "2099-01-01T00:00:00Z" },
      ],
    });
    const parsed = parseNotesFile(text);
    if (parsed.kind !== "ok") throw new Error("should parse");
    const have = new Map([[note(1, "target", "mine").playerId, note(1, "target", "mine")]]);
    expect(planLoad(have, parsed.notes).change).toHaveLength(0);
  });
});

describe("the review's other findings", () => {
  const open = async (api: { fetch: BoardFetch }) => {
    render(
      <BoardApp
        serverUrl="https://otc.example"
        storage={new Memory()}
        fetch={api.fetch}
        wait={waits}
      />,
    );
    await screen.findByText("Overall tiers");
    fireEvent.click(screen.getByRole("button", { name: "My notes" }));
    await screen.findByRole("region", { name: "My notes" });
  };
  const choose = (text: string) =>
    fireEvent.change(screen.getByLabelText<HTMLInputElement>("Notes file"), {
      target: { files: [new File([text], "n.json")] },
    });

  it("offers only Load on an empty tab, and says so for a file with no notes", async () => {
    await open(server());
    expect(screen.queryByRole("button", { name: "Save my notes to a file" })).toBeNull();
    choose(notesFileText([], () => undefined, SAVED));
    await screen.findByText("This file has no notes in it.");
  });

  it("says the notes couldn't be read, not 'Nothing tagged yet'", async () => {
    const api = server();
    const fetch: BoardFetch = (url, init) =>
      url.endsWith("/board/notes")
        ? Promise.resolve({ status: 503, json: () => Promise.resolve({}) })
        : api.fetch(url, init);
    await open({ fetch });
    expect(screen.queryByText(/Nothing tagged yet/)).toBeNull();
    expect((await screen.findByRole("alert")).textContent).toMatch(/couldn't be read just now/);
  });

  it("waits and goes on when the server asks for a pause", async () => {
    waits.mockClear();
    const list = Array.from({ length: 3 }, (_, i) => note(i + 1, "watch", `n${i + 1}`));
    const api = server([], Infinity, 2);
    await open(api);
    choose(notesFileText(list, () => undefined, SAVED));
    fireEvent.click(await screen.findByRole("button", { name: "Load them" }));
    await screen.findByText("Loaded 3 notes.");
    expect(waits).toHaveBeenCalledOnce();
    expect(api.store.size).toBe(3);
  });

  it("moves the focus to the question, and back to Load when it is answered", async () => {
    await open(server());
    const load = screen.getByRole("button", { name: "Load notes from a file" });
    choose(notesFileText([note(1, "target", "x")], () => undefined, SAVED));
    const group = await screen.findByRole("group", { name: "Load these notes?" });
    await waitFor(() => expect(document.activeElement).toBe(group));
    fireEvent.click(within(group).getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(document.activeElement).toBe(load));
    choose(notesFileText([note(1, "target", "x")], () => undefined, SAVED));
    fireEvent.click(await screen.findByRole("button", { name: "Load them" }));
    await screen.findByText("Loaded 1 note.");
    await waitFor(() => expect(document.activeElement).toBe(load));
  });
});
