// @vitest-environment happy-dom
/**
 * The note on ESPN league pages (issue #952): what each read says, when it shows, the
 * resend after signing in, and that the note holds nothing private.
 */
import { describe, expect, it, vi } from "vitest";

import {
  classifySend,
  firstTime,
  LeagueNotes,
  noteMessage,
  noteView,
  NOTE_MESSAGE,
  retryable,
  forgetSeen,
  SignInWatch,
  SIGNED_IN,
  signedInChange,
  type WatchPort,
  SEEN_KEY,
  KEEP_LABEL,
  ONLY_WHEN_OPEN,
  type NoteKind,
  type NoteRequest,
} from "../src/extension/espn-league-note";
import {
  LeagueReader,
  WAIVERS_LAST_SEASON,
  WAIVERS_SENT,
  type ReaderFetch,
} from "../src/extension/espn-league";
import { SharePanel } from "../src/extension/espn-share-panel";
import { SIGN_IN_FIRST } from "../src/extension/settings";
import { hintForPage, hintText } from "../src/extension/page-hint";

const ME = "{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}";
const TEAM_PAGE = "https://fantasy.espn.com/football/team?leagueId=1249989&seasonId=2026";
const LEAGUE = {
  id: 1249989,
  scoringPeriodId: 14,
  status: { finalScoringPeriod: 17 },
  settings: { rosterSettings: { lineupSlotCounts: { 0: 1, 2: 2, 20: 6 } } },
  teams: [{ id: 3, owners: [ME], roster: { entries: [] } }],
};

describe("what a read says", () => {
  it.each(["409", "413", "422", "500", "404"])(
    "says nothing for the server's %s (so the history is still read)",
    (status) => {
      expect(classifySend(`waivers: the server answered ${status}`)).toBeNull();
    },
  );

  it("leaves an answer that isn't the worker's alone", () => {
    expect(classifySend("sent")).toBeNull();
    expect(classifySend("")).toBeNull();
  });

  it("says a page of an older season is last season's", () => {
    expect(classifySend(WAIVERS_LAST_SEASON)).toBe("last-season");
    expect(noteView("last-season").lines).toEqual(["We keep showing this season."]);
    expect(retryable("last-season")).toBe(false);
  });

  it.each<[string, NoteKind]>([
    [WAIVERS_SENT, "sent"],
    [`waivers: ${SIGN_IN_FIRST}`, "signin"],
    ["waivers: the server answered 401", "ended"],
    ["waivers: the server answered 403", "ended"],
    ["waivers: couldn't reach the server", "unreachable"],
    ["waivers: the server answered 502", "unreachable"],
    ["waivers: the server answered 503", "unreachable"],
    ["waivers: the server answered 504", "unreachable"],
  ])("%s is %s", (result, kind) => {
    expect(classifySend(result)).toBe(kind);
  });

  it("can be read again only when sign-in or the server was the trouble", () => {
    expect(["sent", "espn", "not-yours", null].map((k) => retryable(k as NoteKind | null))).toEqual(
      [false, false, false, false],
    );
    expect(retryable("signin") && retryable("unreachable")).toBe(true);
  });

  it("has words for all five notes and none holds an id or a secret", () => {
    for (const kind of ["sent", "signin", "espn", "not-yours", "unreachable"] as const) {
      const text = JSON.stringify(noteView(kind));
      expect(text).not.toMatch(/\d{5}|@|ots_|otc_|SWID|espn_s2/);
    }
    expect(noteView("signin").action?.run).toBe("settings");
    expect(noteView("sent").action?.run).toBe("league");
    expect(noteView("sent", true).action?.run).toBe("league"); // after the draft
    expect(noteView("sent", false).action).toEqual({
      label: "Get ready for your draft",
      run: "board",
    }); // before it: this week's lineup says the draft hasn't happened
    expect(noteView("signin", false).action?.run).toBe("settings");
    expect(noteView("espn").lines.join(" ")).toMatch(/Log in to ESPN, then reload/);
    expect(noteView("not-yours").lines.join(" ")).toMatch(/None of this league's teams is yours/);
    expect(noteView("unreachable").lines.join(" ")).toMatch(/try again by itself/);
  });
});

describe("messages and sign-in changes", () => {
  it("takes only a well-formed request", () => {
    const ok = { kind: NOTE_MESSAGE, action: "first-time", leagueId: "123", season: 2026 };
    expect(noteMessage(ok)).not.toBeNull();
    expect(noteMessage({ ...ok, action: "open-board" })).not.toBeNull();
    for (const bad of [
      null,
      "x",
      { ...ok, kind: "other" },
      { ...ok, action: "delete" },
      { ...ok, leagueId: "12a" },
      { ...ok, leagueId: "1".repeat(13) },
      { ...ok, season: 1999 },
      { ...ok, season: "2026" },
    ]) {
      expect(noteMessage(bad)).toBeNull();
    }
  });

  it("calls a new token a sign-in, and nothing else one", () => {
    const sign = (c: Record<string, { oldValue?: unknown; newValue?: unknown }>, area = "local") =>
      signedInChange(c, area);
    expect(sign({ token: { newValue: "ots_abc" } })).toBe(true);
    expect(sign({ token: { oldValue: "ots_a", newValue: "ots_b" } })).toBe(true);
    expect(sign({ token: { oldValue: "ots_a", newValue: "ots_a" } })).toBe(false);
    expect(sign({ token: { oldValue: "ots_a", newValue: "" } })).toBe(false);
    expect(sign({ serverUrl: { newValue: "http://x" } })).toBe(false);
    expect(sign({ token: { newValue: "ots_abc" } }, "session")).toBe(false);
  });

  it("says first time once per league and season, even for two at once", async () => {
    const data: Record<string, unknown> = {};
    const store = {
      get: (keys: string[]) => Promise.resolve(Object.fromEntries(keys.map((k) => [k, data[k]]))),
      set: (items: Record<string, unknown>) => {
        Object.assign(data, items);
        return Promise.resolve();
      },
    };
    const both = await Promise.all([firstTime(store, "1", 2026), firstTime(store, "1", 2026)]);
    expect(both.sort()).toEqual([false, true]);
    expect(await firstTime(store, "1", 2027)).toBe(true);
    expect(await firstTime(store, "2", 2026)).toBe(true);
    for (let i = 0; i < 150; i++) await firstTime(store, String(i + 10), 2026);
    expect((data[SEEN_KEY] as string[]).length).toBe(100);
  });
});

function pagePanel() {
  document.body.replaceChildren();
  const panel = new SharePanel({
    document,
    href: () => TEAM_PAGE,
    cookies: () => `SWID=${ME}`,
    read: () => Promise.resolve(null),
    send: () => Promise.reject(new Error("unused")),
    setInterval: () => 0,
    trusted: () => true,
  });
  panel.start();
  return panel;
}

/** What the panel shows, found through the test's view of the closed shadow root. */
function shown(panel: SharePanel): string {
  const spy = panel as unknown as { slot: HTMLElement | null };
  return spy.slot?.textContent ?? "";
}
function press(panel: SharePanel, label: string): void {
  const slot = (panel as unknown as { slot: HTMLElement }).slot;
  const found = [...slot.querySelectorAll("button")].find((b) => b.textContent === label);
  if (found === undefined) throw new Error(`no ${label} button`);
  found.click();
}

describe("the note on the page", () => {
  function notes(panel: SharePanel, first = [true]) {
    const asked: NoteRequest[] = [];
    const queue = [...first];
    const n = new LeagueNotes({
      panel: { setNote: (v, h) => panel.setNote(v, h) },
      ask: (request) => {
        asked.push(request);
        return Promise.resolve({
          first: request.action === "first-time" ? queue.shift() === true : false,
        });
      },
    });
    return { n, asked };
  }

  it("shows 'sent' once, then never again for that league and season", async () => {
    const panel = pagePanel();
    const { n } = notes(panel, [true, false]);
    await n.reported("1249989", 2026, "sent");
    expect(shown(panel)).toContain("Handcuff has this league");
    expect(shown(panel)).toContain("Read just now. It stays up to date while Chrome is open.");
    press(panel, "Close");
    expect(shown(panel)).toBe("");
    await n.reported("1249989", 2026, "sent"); // the page opened again
    expect(shown(panel)).toBe("");
  });

  it.each<[NoteKind, string]>([
    ["signin", "Sign in to Handcuff so it can read this league"],
    ["ended", "Sign in again or enter a new key, and this league is sent"],
    ["espn", "Log in to ESPN, then reload this page"],
    ["not-yours", "None of this league's teams is yours, so there is nothing to show"],
    ["unreachable", "Couldn't reach Handcuff. It will try again by itself"],
  ])("shows the %s note until it is closed on that page", async (kind, words) => {
    const panel = pagePanel();
    const { n } = notes(panel);
    await n.reported("1249989", 2026, kind);
    expect(shown(panel)).toContain(words);
    press(panel, "Close");
    await n.reported("1249989", 2026, kind); // the next refresh
    expect(shown(panel)).toBe("");
  });

  it("offers one button that starts the sign-in when it has ended", async () => {
    const panel = pagePanel();
    const { n, asked } = notes(panel);
    await n.reported("1249989", 2026, "ended");
    press(panel, "Open Handcuff's settings");
    expect(asked.map((request) => request.action)).toEqual(["sign-in"]);
  });

  it("replaces the sign-in note with 'sent' once the league is read", async () => {
    const panel = pagePanel();
    const { n } = notes(panel);
    await n.reported("1249989", 2026, "signin");
    await n.reported("1249989", 2026, "sent");
    expect(shown(panel)).toContain("Handcuff has this league");
    expect(shown(panel)).not.toContain("Sign in to Handcuff");
  });

  it("takes a sign-in note away when 'sent' was shown on an earlier visit", async () => {
    const panel = pagePanel();
    const { n } = notes(panel, [false]);
    await n.reported("1249989", 2026, "signin");
    await n.reported("1249989", 2026, "sent");
    expect(shown(panel)).toBe("");
  });

  it("before the draft the 'sent' note opens the Board's Get ready list", async () => {
    const panel = pagePanel();
    const { n, asked } = notes(panel);
    await n.reported("1249989", 2026, "sent", false);
    press(panel, "Get ready for your draft");
    await Promise.resolve();
    expect(asked.map((a) => a.action)).toEqual(["first-time", "open-board"]);
  });

  it("opens the settings or the league from the buttons, and says nothing if the extension is gone", async () => {
    const panel = pagePanel();
    const { n, asked } = notes(panel);
    await n.reported("1249989", 2026, "signin");
    press(panel, "Open Handcuff's settings");
    await n.reported("1249989", 2026, "sent");
    press(panel, "See this week's lineup");
    await Promise.resolve();
    expect(asked.map((a) => a.action)).toEqual(["open-settings", "first-time", "open-league"]);
    const broken = new LeagueNotes({
      panel: { setNote: (v, h) => panel.setNote(v, h) },
      ask: () => Promise.reject(new Error("Extension context invalidated")),
    });
    await expect(broken.reported("1249989", 2026, "sent")).resolves.toBeUndefined();
  });

  it("without the ESPN permission, says when it is read and offers to keep it current once", async () => {
    const panel = pagePanel();
    const asked: NoteRequest[] = [];
    let offer = true;
    const n = new LeagueNotes({
      panel: { setNote: (v, h) => panel.setNote(v, h) },
      ask: (request) => {
        asked.push(request);
        return Promise.resolve({ first: request.action === "first-time", away: false, offer });
      },
    });
    await n.reported("1249989", 2026, "sent");
    expect(shown(panel)).toContain(ONLY_WHEN_OPEN);
    expect(shown(panel)).not.toContain("stays up to date");
    press(panel, KEEP_LABEL);
    await Promise.resolve();
    expect(asked.map((a) => a.action)).toEqual(["first-time", "keep-current"]);
    expect(noteMessage(asked[1])).not.toBeNull();
    offer = false; // another league: offered already
    await n.reported("555", 2026, "sent");
    expect(shown(panel)).toContain(ONLY_WHEN_OPEN);
    expect(shown(panel)).not.toContain(KEEP_LABEL);
  });

  it("ignores a click a page script made", () => {
    document.body.replaceChildren();
    const panel = new SharePanel({
      document,
      href: () => TEAM_PAGE,
      cookies: () => "",
      read: () => Promise.resolve(null),
      send: () => Promise.reject(new Error("unused")),
      setInterval: () => 0,
      trusted: () => false,
    });
    panel.start();
    const run = vi.fn();
    panel.setNote(noteView("signin"), { run, close: vi.fn() });
    press(panel, "Open Handcuff's settings");
    expect(run).not.toHaveBeenCalled();
  });

  it("keeps the 'Share past drafts' button, and a note never stands on a non-league page", () => {
    const panel = pagePanel();
    expect(panel.content?.textContent).toContain("Share past drafts");
    expect(hintForPage("https://fantasy.espn.com/football/draft?leagueId=1")).toBe("draft");
  });
});

// ---- the reader: the resend after sign-in ----

function ok(body: unknown) {
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
}

function reader(results: string[]) {
  const calls: string[] = [];
  const notesSeen: (NoteKind | null)[] = [];
  const queue = [...results];
  let now = 0;
  const fetch: ReaderFetch = (url) => {
    calls.push(url);
    return ok(url.includes("kona_player_info") ? { players: [] } : LEAGUE);
  };
  const r = new LeagueReader({
    href: () => TEAM_PAGE,
    cookies: () => `SWID=${ME}`,
    fetch,
    send: (m) => Promise.resolve(m.route === undefined ? (queue.shift() ?? WAIVERS_SENT) : "ok"),
    setTimeout: () => 0,
    clearTimeout: () => undefined,
    setInterval: () => 0,
    now: () => now,
    today: () => new Date("2026-12-15T00:00:00Z"),
    history: true,
    onNote: (note) => notesSeen.push(note),
  });
  return { r, calls, notesSeen, tick: (ms: number) => (now += ms) };
}

/** How many requests to ESPN one whole read makes when nothing is wrong. */
async function oneRead(): Promise<number> {
  const normal = reader([]);
  await normal.r.check();
  return normal.calls.length;
}

describe("reading again after signing in", () => {
  const SIGNED_OUT = `waivers: ${SIGN_IN_FIRST}`;

  it("reads once more as soon as the person signs in, with no reload", async () => {
    const { r, calls, notesSeen } = reader([SIGNED_OUT]);
    await r.check();
    expect(notesSeen).toEqual(["signin"]);
    const first = calls.length;
    r.signedIn();
    await vi.waitFor(() => expect(notesSeen).toEqual(["signin", "sent"]));
    expect(calls.length).toBe(first + (await oneRead()));
  });

  it("does only the waivers send while signed out (the slower reads would be refused too)", async () => {
    const { r, calls } = reader([SIGNED_OUT]);
    await r.check();
    expect(calls.some((u) => u.includes("mTransactions2") || u.includes("mMatchup"))).toBe(false);
  });

  it("reads again for each sign-in, never twice for one, and never for a league that was read", async () => {
    const { r, calls, notesSeen } = reader([SIGNED_OUT]);
    await r.check();
    const base = calls.length;
    for (let i = 0; i < 20; i++) r.signedIn(); // 20 settings changes in a row
    await vi.waitFor(() => expect(notesSeen).toContain("sent"));
    await new Promise((resolve) => setTimeout(resolve, 20));
    const afterSignIn = calls.length;
    expect(afterSignIn).toBeGreaterThan(base);
    expect(afterSignIn - base).toBe(await oneRead()); // one more read, not twenty
    r.signedIn();
    r.signedIn();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(calls.length).toBe(afterSignIn);
  });

  it("reads again when the person signs in during a read that is failing for lack of it", async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => (release = resolve));
    const notesSeen: (NoteKind | null)[] = [];
    let sends = 0;
    const r = new LeagueReader({
      href: () => TEAM_PAGE,
      cookies: () => `SWID=${ME}`,
      fetch: (url) => ok(url.includes("kona_player_info") ? { players: [] } : LEAGUE),
      send: (m) => {
        if (m.route !== undefined) return Promise.resolve("ok");
        sends += 1;
        if (sends === 1) return gate.then(() => `waivers: ${SIGN_IN_FIRST}`);
        return Promise.resolve(WAIVERS_SENT);
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      onNote: (note) => notesSeen.push(note),
    });
    const running = r.check();
    await vi.waitFor(() => expect(sends).toBeGreaterThan(0));
    r.signedIn();
    release();
    await running;
    expect(notesSeen).toEqual(["signin", "sent"]);
  });

  it("does not read again for a league ESPN refused or that isn't the person's", async () => {
    const refused = new LeagueReader({
      href: () => TEAM_PAGE,
      cookies: () => `SWID=${ME}`,
      fetch: () => Promise.resolve({ ok: false, status: 401, json: () => Promise.resolve(null) }),
      send: () => Promise.resolve(WAIVERS_SENT),
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      onNote: vi.fn(),
    });
    await refused.check();
    refused.signedIn();
    await new Promise((resolve) => setTimeout(resolve, 10));
    const onNote = (refused as unknown as { deps: { onNote: ReturnType<typeof vi.fn> } }).deps
      .onNote;
    expect(onNote.mock.calls.map((c) => c[0])).toEqual(["espn"]);

    const stranger = reader([]);
    const swapped = new LeagueReader({
      href: () => TEAM_PAGE,
      cookies: () => "SWID={11111111-0000-4000-8000-ABCDEFABCDEF}",
      fetch: () => ok(LEAGUE),
      send: () => Promise.resolve(WAIVERS_SENT),
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      onNote: (n) => stranger.notesSeen.push(n),
    });
    await swapped.check();
    swapped.signedIn();
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(stranger.notesSeen).toEqual(["not-yours"]);
  });

  it("a server that couldn't be reached is read again on sign-in, and 'sent' is told once", async () => {
    const { r, notesSeen } = reader(["waivers: couldn't reach the server"]);
    await r.check();
    expect(notesSeen).toEqual(["unreachable"]);
    r.signedIn();
    await vi.waitFor(() => expect(notesSeen).toEqual(["unreachable", "sent"]));
  });
});

describe("the toolbar button on a league page", () => {
  it("says it is a league page, never the wrong page", () => {
    expect(hintForPage(TEAM_PAGE)).toBe("espn-league");
    expect(hintForPage("https://fantasy.espn.com/football/clubhouse")).toBe("espn");
    const text = hintText(
      "espn-league",
      Date.UTC(2026, 11, 15, 12, 0),
      Date.UTC(2026, 11, 15, 12, 5),
    );
    expect(text.title).toBe("This is your ESPN league");
    expect(text.lines.join(" ")).toMatch(/reads it for the Lineup and Waivers/);
    expect(text.lines.join(" ")).toMatch(/Last read 5 minutes ago/);
    expect(hintText("espn-league", "never").lines.join(" ")).toMatch(/hasn't been read yet/);
    expect(JSON.stringify(hintText("other"))).toMatch(/ESPN league pages/);
    expect(JSON.stringify(hintText("espn-league", 1))).not.toMatch(/isn't the draft room/);
  });
});

describe("after the server's answer", () => {
  it("still reads the history when a finished season's 409 says nothing", async () => {
    const calls: string[] = [];
    const sent: (string | undefined)[] = [];
    const notes: (NoteKind | null)[] = [];
    const r = new LeagueReader({
      href: () => TEAM_PAGE,
      cookies: () => `SWID=${ME}`,
      fetch: (url) => {
        calls.push(url);
        return ok(url.includes("kona_player_info") ? { players: [] } : LEAGUE);
      },
      send: (m) => {
        sent.push(m.route);
        return Promise.resolve(
          m.route === undefined ? "waivers: the server answered 409" : "history: ok",
        );
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      history: true,
      onNote: (n) => notes.push(n),
    });
    await r.check();
    expect(notes).toEqual([null]);
    // The slower reads still ran (after the 409 as before this change).
    expect(sent.slice(2).length).toBeGreaterThan(0);
  });

  it("says nothing about a league the page has left meanwhile", async () => {
    let href = TEAM_PAGE;
    const notes: (string | null)[] = [];
    const r = new LeagueReader({
      href: () => href,
      cookies: () => `SWID=${ME}`,
      fetch: (url) => ok(url.includes("kona_player_info") ? { players: [] } : LEAGUE),
      send: (m) => {
        if (m.route === undefined) href = TEAM_PAGE.replace("1249989", "77");
        return Promise.resolve(m.route === undefined ? WAIVERS_SENT : "ok");
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      onNote: (n) => notes.push(n),
    });
    await r.check();
    expect(notes).toEqual([]);
  });

  it("tells the page 'sent' before the slow history read", async () => {
    const order: string[] = [];
    const r = new LeagueReader({
      href: () => TEAM_PAGE,
      cookies: () => `SWID=${ME}`,
      fetch: (url) => ok(url.includes("kona_player_info") ? { players: [] } : LEAGUE),
      send: (m) => {
        if (m.route !== undefined) order.push(m.route);
        return Promise.resolve(m.route === undefined ? WAIVERS_SENT : "ok");
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      history: true,
      onNote: (n) => order.push(`note:${n}`),
    });
    await r.check();
    const note = order.indexOf("note:sent");
    expect(note).toBeGreaterThanOrEqual(0);
    const slow = order.filter((o) => !o.startsWith("note:") && o !== "practice");
    expect(slow.length).toBeGreaterThan(0);
    expect(order.indexOf(slow[0] ?? "")).toBeGreaterThan(note);
    expect(order.filter((o) => o.startsWith("note:"))).toEqual(["note:sent"]);
  });

  it("says to log in to ESPN, not 'not yours', when there is no ESPN login and the league is readable", async () => {
    const seen: (NoteKind | null)[] = [];
    const r = new LeagueReader({
      href: () => TEAM_PAGE,
      cookies: () => "",
      fetch: () => ok(LEAGUE),
      send: () => Promise.resolve(WAIVERS_SENT),
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      onNote: (n) => seen.push(n),
    });
    await r.check();
    expect(seen).toEqual(["espn"]);
  });
});

describe("an old problem note", () => {
  it("is taken away when a later read has nothing to say, but 'sent' is left", async () => {
    const panel = pagePanel();
    const n = new LeagueNotes({
      panel: { setNote: (v, h) => panel.setNote(v, h) },
      ask: () => Promise.resolve({ first: true }),
    });
    await n.reported("1249989", 2026, "signin");
    expect(shown(panel)).toContain("Sign in to Handcuff");
    await n.reported("1249989", 2026, null);
    expect(shown(panel)).toBe("");
    await n.reported("1249989", 2026, "sent");
    await n.reported("1249989", 2026, null);
    expect(shown(panel)).toContain("Handcuff has this league");
  });
});

describe("hearing about a sign-in without holding the worker awake", () => {
  function fake() {
    const ports: {
      say: (m: unknown) => void;
      drop: () => void;
      closed: boolean;
    }[] = [];
    let signedIn = 0;
    const watch = new SignInWatch({
      connect: () => {
        let onMessage: (m: unknown) => void = () => undefined;
        let onDisconnect: () => void = () => undefined;
        const entry = {
          say: (m: unknown) => onMessage(m),
          drop: () => onDisconnect(),
          closed: false,
        };
        ports.push(entry);
        const port: WatchPort = {
          onMessage: (cb) => (onMessage = cb),
          onDisconnect: (cb) => (onDisconnect = cb),
          disconnect: () => (entry.closed = true),
        };
        return port;
      },
      onSignedIn: () => (signedIn += 1),
    });
    return { watch, ports, count: () => signedIn };
  }

  it("the first count is only learnt; a different count on a later connection means a sign-in", () => {
    const t = fake();
    t.watch.open();
    t.ports[0]?.say({ kind: SIGNED_IN, count: 4 });
    expect(t.count()).toBe(0);
    t.watch.close();
    expect(t.ports[0]?.closed).toBe(true);
    t.watch.open(); // the worker was stopped meanwhile and someone signed in
    t.ports[1]?.say({ kind: SIGNED_IN, count: 5 });
    expect(t.count()).toBe(1);
    t.ports[1]?.say({ kind: SIGNED_IN, count: 5 }); // the same count again: nothing
    expect(t.count()).toBe(1);
  });

  it("opens one port at a time, again after the worker drops it, and ignores other messages", () => {
    const t = fake();
    t.watch.open();
    t.watch.open();
    expect(t.ports).toHaveLength(1);
    t.ports[0]?.say("signed-in");
    t.ports[0]?.say({ kind: SIGNED_IN, count: "x" });
    t.ports[0]?.say(null);
    expect(t.count()).toBe(0);
    t.ports[0]?.drop();
    t.watch.open();
    expect(t.ports).toHaveLength(2);
  });
});

describe("signing out", () => {
  it("forgets which leagues showed 'sent'", async () => {
    const data: Record<string, unknown> = {};
    const store = {
      get: (keys: string[]) => Promise.resolve(Object.fromEntries(keys.map((k) => [k, data[k]]))),
      set: (items: Record<string, unknown>) => {
        Object.assign(data, items);
        return Promise.resolve();
      },
    };
    expect(await firstTime(store, "9", 2026)).toBe(true);
    expect(await firstTime(store, "9", 2026)).toBe(false);
    await forgetSeen(store);
    expect(await firstTime(store, "9", 2026)).toBe(true);
  });
});
