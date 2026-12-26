import { describe, expect, it } from "vitest";

import {
  draftRoomFromUrl,
  forwardable,
  isDraftSocket,
  isUrgent,
  leagueForServer,
  playersForServer,
  readUrl,
  YAHOO_ROOM,
  yahooEnabled,
  type YahooRoomConfig,
} from "../src/core/yahoo";
import { installSocketTap, type TapWindow } from "../src/extension/socket-tap";
import { YAHOO_TAP_BACKLOG, YAHOO_TAP_LINES, installYahooTap } from "../src/extension/yahoo-tap";

/** A made-up room, for tests only: nothing here is Yahoo's. */
const CONFIG: YahooRoomConfig = {
  pageHosts: ["draft.example.test"],
  room: { path: /^\/room\/?$/, leagueKey: "league", seasonKey: "season", teamKey: "team" },
  socketHosts: ["socket.example.test"],
  reads: {
    league: "https://api.example.test/league/{league}/{season}",
    players: "https://api.example.test/players/{season}",
  },
};

describe("the room is not configured", () => {
  it("is empty until a recording fills it in, and then nothing is a room or a socket", () => {
    expect(yahooEnabled()).toBe(false);
    expect(YAHOO_ROOM.pageHosts).toEqual([]);
    expect(draftRoomFromUrl("https://draft.example.test/room?league=1")).toBeNull();
    expect(isDraftSocket("wss://socket.example.test/x", "https://draft.example.test/")).toBe(false);
    expect(readUrl("league", { leagueId: "1", season: "2027", teamId: null })).toBeNull();
  });

  it("is enabled only when every part is there", () => {
    expect(yahooEnabled(CONFIG)).toBe(true);
    expect(yahooEnabled({ ...CONFIG, reads: null })).toBe(false);
    expect(yahooEnabled({ ...CONFIG, socketHosts: [] })).toBe(false);
    expect(yahooEnabled({ ...CONFIG, pageHosts: [] })).toBe(false);
    expect(yahooEnabled({ ...CONFIG, room: null })).toBe(false);
  });
});

describe("forwardable", () => {
  const LISTED = ["R", "P", "0", "D", "C", "u", "r", "H", "X", "5"];

  it("lets only the listed frame letters leave the page", () => {
    // Every printable first character, as a frame of its own.
    const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789".split("");
    const left = letters.filter(
      (l) => forwardable(l === "H" ? "H|S|1|2" : `${l}|1|2|3`).length > 0,
    );
    expect(left.sort()).toEqual([...LISTED].sort());
  });

  it("never lets chat, presence, labels or what the page sends leave", () => {
    for (const line of ["E|hello there", "J|someone", "L|someone", "8|ping", "T|label", "|", ""]) {
      expect(forwardable(line)).toEqual([]);
    }
    expect(forwardable("EE|1")).toEqual([]);
    expect(forwardable(" R|1")).toEqual(["R|1"]);
    expect(forwardable("RR|1")).toEqual([]);
  });

  it("cuts a frame to the fields the server reads", () => {
    expect(forwardable("0|5|40001|7|BN|0|extra|more")).toEqual(["0|5|40001|7|BN|0"]);
    expect(forwardable("u|5|7|40001|chat")).toEqual(["u|5|7|40001"]);
    expect(forwardable("H|S|name of a draft|1")).toEqual(["H|S|1"]);
    expect(forwardable("H|X|1")).toEqual([]);
    expect(forwardable("H|S")).toEqual([]);
    expect(forwardable("R|7|3|11")).toEqual(["R|7|3|11"]);
  });

  it("splits a message into its lines and ignores what is not text or too long", () => {
    expect(forwardable("C|30\nE|chat\nr\n")).toEqual(["C|30", "r"]);
    expect(forwardable(5)).toEqual([]);
    expect(forwardable(null)).toEqual([]);
    expect(forwardable(`R|${"1|".repeat(100_000)}`)).toEqual([]);
  });

  it("passes the lines that change the board at once", () => {
    for (const line of ["0|1|2|3|BN|0", "P|1=2,3,0", "u|1|2|3", "r", "R|1|2"]) {
      expect(isUrgent(line)).toBe(true);
    }
    for (const line of ["C|30", "D|1|2|30", "H|S|1", "X|1", "5|2"]) {
      expect(isUrgent(line)).toBe(false);
    }
  });
});

describe("the room's address and sockets", () => {
  it("reads the league from the page address", () => {
    const room = draftRoomFromUrl(
      "https://draft.example.test/room?league=555&season=2027&team=4",
      new Date("2027-08-01"),
      CONFIG,
    );
    expect(room).toEqual({ leagueId: "555", season: "2027", teamId: 4 });
    expect(
      draftRoomFromUrl(
        "https://draft.example.test/room?league=555",
        new Date("2027-08-01"),
        CONFIG,
      ),
    ).toEqual({ leagueId: "555", season: "2027", teamId: null });
  });

  it.each([
    "https://elsewhere.example.test/room?league=555",
    "https://draft.example.test/other?league=555",
    "https://draft.example.test/room",
    "https://draft.example.test/room?league=abc",
    "not a url",
  ])("is not a room: %s", (href) => {
    expect(draftRoomFromUrl(href, new Date(), CONFIG)).toBeNull();
  });

  it("knows only the draft's socket", () => {
    const base = "https://draft.example.test/room";
    expect(isDraftSocket("wss://socket.example.test/x", base, CONFIG)).toBe(true);
    expect(isDraftSocket("wss://a.socket.example.test/x", base, CONFIG)).toBe(true);
    expect(isDraftSocket("wss://notsocket.example.test/x", base, CONFIG)).toBe(false);
    expect(isDraftSocket("wss://other.example.test/x", base, CONFIG)).toBe(false);
  });

  it("makes the addresses it reads once each", () => {
    const room = { leagueId: "55 5", season: "2027", teamId: null };
    expect(readUrl("league", room, CONFIG)).toBe("https://api.example.test/league/55%205/2027");
    expect(readUrl("players", room, CONFIG)).toBe("https://api.example.test/players/2027");
  });
});

describe("what is cut from the league", () => {
  it("keeps only the fields the server reads, never a manager's name or account", () => {
    const cut = leagueForServer({
      name: "League",
      num_teams: 12,
      owner_email: "a@b.test",
      draft: { draft_type: "live", is_auction: false, status: "predraft", secret: 1 },
      roster_positions: [{ position: "QB", count: 1, who: "x" }],
      scoring: [{ stat_id: 4, name: "Passing Yards", value: 0.04, position_type: "O", token: "t" }],
      teams: [{ team_id: 1, name: "Team", manager: "Someone", email: "e@f.test", guid: "g" }],
    });
    expect(JSON.stringify(cut)).not.toMatch(/Someone|e@f|a@b|guid|token|secret|who/);
    expect(cut).toMatchObject({
      num_teams: 12,
      draft: { draft_type: "live" },
      teams: [{ team_id: 1, name: "Team" }],
    });
    expect(leagueForServer("x")).toBeNull();
    expect(leagueForServer([])).toBeNull();
  });

  it("keeps the players' ids, names, positions, teams and ranks only", () => {
    expect(
      playersForServer([
        { id: 1, name: "A", position: "RB", team: "DET", rank: 3, notes: "long text" },
        { name: "no id" },
        null,
      ]),
    ).toEqual([{ id: 1, name: "A", position: "RB", team: "DET", rank: 3 }]);
    expect(playersForServer({})).toBeNull();
  });
});

class FakeSocket {
  static instances: FakeSocket[] = [];
  readonly sent: unknown[] = [];
  private listener: ((event: MessageEvent) => void) | null = null;
  constructor(readonly url: string) {
    FakeSocket.instances.push(this);
  }
  addEventListener(_type: "message", listener: (event: MessageEvent) => void): void {
    this.listener = listener;
  }
  send(data: unknown): void {
    this.sent.push(data);
  }
  hear(data: unknown): void {
    this.listener?.({ data } as MessageEvent);
  }
}

function fakeWindow(): TapWindow & {
  posted: unknown[];
  listeners: ((e: MessageEvent) => void)[];
} {
  const win = {
    WebSocket: FakeSocket as unknown as typeof WebSocket,
    location: { href: "https://draft.example.test/room", origin: "https://draft.example.test" },
    posted: [] as unknown[],
    listeners: [] as ((e: MessageEvent) => void)[],
    postMessage(message: unknown): void {
      this.posted.push(message);
    },
    addEventListener(_t: "message", listener: (e: MessageEvent) => void): void {
      this.listeners.push(listener);
    },
  };
  return win;
}

describe("the socket tap", () => {
  const spec = (win: TapWindow) => ({
    flag: "__ontheclockYahooTap" as const,
    linesKind: YAHOO_TAP_LINES,
    backlogKind: YAHOO_TAP_BACKLOG,
    maxBuffered: 5,
    isSocket: (url: unknown) => isDraftSocket(url, win.location.href, CONFIG),
    forwardable,
  });

  it("hears the draft's socket, posts only the listed frames, and never sends", () => {
    FakeSocket.instances = [];
    const win = fakeWindow();
    expect(installSocketTap(win, spec(win))).toBe(true);
    const draft = new win.WebSocket("wss://socket.example.test/draft");
    const other = new win.WebSocket("wss://analytics.example.test/");
    const sockets = FakeSocket.instances;
    sockets[0]?.hear("E|chat\nR|7|3\nJ|someone");
    sockets[1]?.hear("R|9|9");
    expect(win.posted).toEqual([{ kind: YAHOO_TAP_LINES, lines: ["R|7|3"] }]);
    expect(draft instanceof win.WebSocket).toBe(true);
    expect(other).toBeTruthy();
    // Nothing was sent on any socket, and the tap offers no way to.
    for (const s of sockets) expect(s.sent).toEqual([]);
  });

  it("installs once, keeps a short backlog and gives it only to its own page", () => {
    FakeSocket.instances = [];
    const win = fakeWindow();
    expect(installSocketTap(win, spec(win))).toBe(true);
    expect(installSocketTap(win, spec(win))).toBe(false);
    new win.WebSocket("wss://socket.example.test/draft");
    for (let i = 1; i <= 8; i += 1) FakeSocket.instances[0]?.hear(`0|${i}|1|1|BN|0`);
    win.posted.length = 0;
    const ask = { data: { kind: YAHOO_TAP_BACKLOG }, source: win } as unknown as MessageEvent;
    for (const l of win.listeners) l(ask);
    const reply = win.posted[0] as { lines: string[]; backlog: boolean };
    expect(reply.backlog).toBe(true);
    expect(reply.lines).toHaveLength(5);
    expect(reply.lines.at(-1)).toBe("0|8|1|1|BN|0");
    win.posted.length = 0;
    for (const l of win.listeners)
      l({ data: { kind: YAHOO_TAP_BACKLOG }, source: {} } as unknown as MessageEvent);
    expect(win.posted).toEqual([]);
  });

  it("with the room unconfigured hears nothing at all", () => {
    FakeSocket.instances = [];
    const win = fakeWindow();
    expect(installYahooTap(win)).toBe(true);
    new win.WebSocket("wss://socket.example.test/draft");
    FakeSocket.instances[0]?.hear("R|7|3");
    expect(win.posted).toEqual([]);
  });
});
