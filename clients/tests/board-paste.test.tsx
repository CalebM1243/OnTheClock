/** Pasting your own rankings into My list (issue #2069): the reader, the matching, the plan
 * and the sheet. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import type { BoardFetch } from "../src/board/load";
import { candidates, fileProblem, planPaste, readRankings } from "../src/board/rankings-text";
import type { BoardOut, BoardPlayer, NoteOut } from "../src/core/api.gen";

afterEach(cleanup);

const names = (text: string) => readRankings(text).map((r) => r.name);

describe("the reader", () => {
  it("takes numbered lines, with what rank lists write after a name", () => {
    const read = readRankings(
      "1. Jo Li RB1 SF (9)\r\n2) Ty Vance, WR - KC\r\n\r\n3 Al Stone (TE - LV)",
    );
    expect(read.map((r) => [r.name, r.position, r.team])).toEqual([
      ["Jo Li", "RB", "SF"],
      ["Ty Vance", "WR", "KC"],
      ["Al Stone", "TE", "LV"],
    ]);
  });

  it("passes by pick numbers, a leading position, a price and a labelled bye", () => {
    const read = readRankings(
      "1.01 Jahmyr Gibbs\nRB1 Bijan Robinson\nWR Ja'Marr Chase\n12. CeeDee Lamb $55\nJosh Allen QB BUF Bye: 7",
    );
    expect(read.map((r) => r.name)).toEqual([
      "Jahmyr Gibbs",
      "Bijan Robinson",
      "Ja'Marr Chase",
      "CeeDee Lamb",
      "Josh Allen",
    ]);
    expect(read.map((r) => r.position)).toEqual([null, "RB", "WR", null, "QB"]);
    expect(read[4]?.team).toBe("BUF");
  });

  it("takes tabs, semicolons, commas and quoted cells", () => {
    expect(names("1\tJo Li\tRB\n2\tTy Vance\tWR")).toEqual(["Jo Li", "Ty Vance"]);
    expect(names("1;Jo Li;RB;SF")).toEqual(["Jo Li"]);
    expect(names('"1","Vance, Ty Jr.","WR"\r"2","Jo ""J"" Li","RB"')).toEqual([
      "Vance, Ty Jr.",
      'Jo "J" Li',
    ]);
  });

  it("uses the player column of a header row, and passes tier headings by", () => {
    const read = readRankings(
      "Rank,Team,Player Name,Pos,Bye\nTier 1,,,,\n1,SF,Jo Li,RB,9\nTIER 2:\n2,KC,Ty Vance,WR3,6",
    );
    expect(read.map((r) => [r.name, r.position, r.team])).toEqual([
      ["Jo Li", "RB", "SF"],
      ["Ty Vance", "WR", "KC"],
    ]);
  });

  it("refuses a big file and one that isn't text", () => {
    expect(fileProblem(200_001, "")).toContain("200 kB");
    expect(fileProblem(9, "PK\u0000\u0003")).toContain("plain text");
    expect(fileProblem(9, "Jo Li")).toBeNull();
  });
});

function player(n: number, extra: Partial<BoardPlayer> = {}): BoardPlayer {
  return {
    playerId: `sleeper:${n}`,
    name: `Player${n} Name`,
    position: "RB",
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
    ...extra,
  };
}

const PEOPLE = [
  player(1, { name: "Ken Walker III" }),
  player(2, { name: "Ja'Marr Chase", position: "WR" }),
  player(3, { name: "José Pérez" }),
  player(4, { name: "Mike Same", position: "WR", team: "TB" }),
  player(5, { name: "Mike Same", position: "TE", team: "LAC" }),
  player(6, { name: "San Francisco 49ers", position: "DEF", team: "SF" }),
  player(7, { name: "New York Jets", position: "DEF", team: "NYJ" }),
  player(8, { name: "New York Giants", position: "DEF", team: "NYG" }),
];

const who = (line: string) => {
  const [read] = readRankings(line);
  return read ? candidates(read, PEOPLE).map((p) => p.playerId.slice(8)) : [];
};

describe("the matching", () => {
  it("overlooks suffixes, apostrophes, dots and accents", () => {
    expect(who("kenneth walker")).toEqual([]);
    expect(who("Ken Walker Jr.")).toEqual(["1"]);
    expect(who("JaMarr Chase")).toEqual(["2"]);
    expect(who("Jose Perez")).toEqual(["3"]);
  });

  it("settles two of one name by position or club, and asks when neither is there", () => {
    expect(who("Mike Same")).toEqual(["4", "5"]);
    expect(who("Mike Same TE")).toEqual(["5"]);
    expect(who("Mike Same (TB)")).toEqual(["4"]);
  });

  it("knows a defense by its nickname, club letters or city", () => {
    for (const line of ["49ers", "SF", "San Francisco", "49ers D/ST", "San Francisco 49ers DST"])
      expect(who(line), line).toEqual(["6"]);
    expect(who("New York")).toEqual(["7", "8"]);
  });
});

const note = (n: number, tag: NoteOut["tag"], text = ""): NoteOut => ({
  playerId: `sleeper:${n}`,
  tag,
  note: text,
  updatedAt: "2026-12-01T00:00:00Z",
});
const noted = (...notes: NoteOut[]) => new Map(notes.map((n) => [n.playerId, n]));
const ids = (...n: number[]) => n.map((i) => `sleeper:${i}`);

describe("the plan", () => {
  const notes = noted(note(1, "target"), note(2, "avoid"), note(3, null, "knee"), note(4, "watch"));
  const order = ids(4, 1);

  it("replaces the order or adds after it, starring only the untagged", () => {
    const plan = planPaste(ids(3, 2, 5, 1, 5), notes, order, "replace");
    expect(plan.order).toEqual(ids(3, 5, 1, 4));
    expect(plan.star).toEqual([
      { playerId: "sleeper:3", tag: "target", note: "knee" },
      { playerId: "sleeper:5", tag: "target", note: "" },
    ]);
    expect(plan.tagged).toBe(1);
    expect(planPaste(ids(3, 1), notes, order, "after").order).toEqual(ids(4, 1, 3));
  });

  it("keeps the first ones when an account is nearly full", () => {
    const full = noted(...Array.from({ length: 399 }, (_, i) => note(1000 + i, null, "x")));
    const plan = planPaste(ids(1, 2, 3), full, [], "replace");
    expect(plan.order).toEqual(ids(1));
    expect(plan.over).toBe(2);
  });
});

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
  players: [player(1), player(2), player(3), player(4)],
};

class Memory {
  readonly items = new Map<string, string>();
  getItem = (key: string) => this.items.get(key) ?? null;
  setItem = (key: string, value: string) => void this.items.set(key, value);
  removeItem = (key: string) => void this.items.delete(key);
}

/** A server that keeps notes and the order; `broken` names a player whose save fails. */
function server(start: NoteOut[]) {
  const notes = noted(...start);
  const state = { order: ids(1), broken: "", sent: [] as string[] };
  const fetch: BoardFetch = (url, init) => {
    const json = (body: unknown, status = 200) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    const body = init.body === undefined ? null : (JSON.parse(init.body) as Record<string, never>);
    if (url.endsWith("/notes/order")) {
      if (init.method === "PUT") state.order = body?.players ?? [];
      return json({ players: state.order });
    }
    if (url.endsWith("/notes")) return json([...notes.values()]);
    if (!url.includes("/notes/")) return json(BOARD);
    const playerId = decodeURIComponent(url.split("/notes/")[1] ?? "");
    state.sent.push(url + (init.body ?? ""));
    if (playerId === state.broken) return json({}, 500);
    const saved = { playerId, tag: null, note: "", ...body, updatedAt: "2026-12-02T00:00:00Z" };
    if (saved.tag === null && saved.note === "") notes.delete(playerId);
    else notes.set(playerId, saved);
    return json(saved);
  };
  return { fetch, notes, state };
}

async function open(from: ReturnType<typeof server>) {
  render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={from.fetch} />);
  await screen.findByText("Overall tiers");
  fireEvent.click(screen.getByRole("button", { name: /My notes/ }));
  fireEvent.click(await screen.findByRole("button", { name: "Paste your own rankings" }));
  return within(await screen.findByRole("dialog", { name: "Paste your own rankings" }));
}

function paste(sheet: ReturnType<typeof within>, text: string) {
  fireEvent.input(sheet.getByRole("textbox"), { target: { value: text } });
  fireEvent.click(sheet.getByRole("button", { name: "Find the players" }));
}

const tags = (notes: ReadonlyMap<string, NoteOut>) =>
  [...notes.values()].map((n) => [n.playerId.slice(8), n.tag, n.note]).sort();

describe("the sheet", () => {
  const START = [note(1, "target"), note(2, "avoid"), note(3, null, "knee")];

  it("saves the order and the stars, keeps every note, and undoes both", async () => {
    const from = server(START);
    const sheet = await open(from);
    paste(sheet, "Player4 Name\nPlayer3 Name\nPlayer2 Name\nNobody Here");
    expect(sheet.getByText("3 of 4 players found")).toBeTruthy();
    fireEvent.click(sheet.getByRole("button", { name: "Leave out" }));
    expect(from.state.sent).toEqual([]);
    fireEvent.click(sheet.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(from.state.order).toEqual(ids(4, 3, 1)));
    expect(tags(from.notes)).toEqual([
      ["1", "target", ""],
      ["2", "avoid", ""],
      ["3", "target", "knee"],
      ["4", "target", ""],
    ]);
    expect(from.state.sent.join()).not.toContain("Nobody");
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await screen.findByText("Undone.");
    await waitFor(() => expect(from.state.order).toEqual(ids(1)));
    expect(tags(from.notes)).toEqual([
      ["1", "target", ""],
      ["2", "avoid", ""],
      ["3", null, "knee"],
    ]);
  });

  it("asks who a line is, and adds after the list", async () => {
    const from = server([note(1, "target")]);
    const sheet = await open(from);
    paste(sheet, "Plyer Two\nPlayer3 Name");
    fireEvent.input(sheet.getByRole("searchbox"), { target: { value: "Player2" } });
    fireEvent.click(sheet.getByRole("button", { name: /Player2 Name/ }));
    expect(sheet.getByText("2 of 2 players found")).toBeTruthy();
    fireEvent.click(sheet.getByRole("radio", { name: "Add after my list" }));
    fireEvent.click(sheet.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(from.state.order).toEqual(ids(1, 2, 3)));
  });

  it("says where a save stopped and finishes it on Try again", async () => {
    const from = server([]);
    from.state.broken = "sleeper:2";
    const sheet = await open(from);
    paste(sheet, "Player1 Name\nPlayer2 Name");
    fireEvent.click(sheet.getByRole("button", { name: "Save" }));
    expect((await sheet.findByRole("alert")).textContent).toContain("Stopped after 1 of 2");
    expect(from.state.order).toEqual(ids(1));
    from.state.broken = "";
    fireEvent.click(sheet.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(from.state.order).toEqual(ids(1, 2)));
    expect(tags(from.notes)).toHaveLength(2);
  });

  it("shows pasted markup as text, and reads nothing from a big file", async () => {
    const sheet = await open(server([]));
    paste(sheet, "<img src=x onerror=alert(1)>");
    expect(sheet.getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    fireEvent.click(sheet.getByRole("button", { name: "Back to the text" }));
    const file = new File(["x".repeat(200_001)], "big.csv", { type: "text/csv" });
    fireEvent.change(sheet.getByLabelText("Rankings file"), { target: { files: [file] } });
    expect((await sheet.findByRole("alert")).textContent).toContain("200 kB");
  });
});
