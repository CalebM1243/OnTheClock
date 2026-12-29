/** "Share past drafts": the consent step, what leaves the page, and the server calls. */
// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Digest } from "../src/core/espn";
import {
  callShare,
  readShare,
  SHARE_MESSAGE,
  shareMessage,
  withoutNames,
  type ShareAnswer,
  type ShareFetch,
  type ShareRequest,
} from "../src/extension/espn-share";
import { CONSENT_TITLE, PANEL_ID, SharePanel } from "../src/extension/espn-share-panel";
import type { ReadJson } from "../src/extension/espn-scouting";

const ANN = "{11111111-1111-4111-8111-111111111111}";
const BOB = "{22222222-2222-4222-8222-222222222222}";
const digest: Digest = (text) =>
  Promise.resolve(`h${text.length}${text.slice(-6)}`.padEnd(40, "0"));
const PAGE = { leagueId: "1111", season: 2026 };
const URL_ = "https://fantasy.espn.com/football/league?leagueId=1111&seasonId=2026";

function league(drafted: boolean) {
  return {
    id: 1111,
    seasonId: 2026,
    status: { previousSeasons: [] },
    settings: { name: "Secret League", size: 2, draftSettings: { type: "SNAKE" } },
    draftDetail: {
      drafted,
      picks: drafted ? [{ overallPickNumber: 1, playerId: 10, teamId: 1, memberId: ANN }] : [],
    },
    teams: [
      { id: 1, name: "Gridiron Gang", abbrev: "GG", primaryOwner: ANN, owners: [ANN] },
      { id: 2, location: "Taco", nickname: "Tuesday", primaryOwner: BOB, owners: [BOB] },
    ],
  };
}

const reading =
  (current: unknown): ReadJson =>
  (url) =>
    Promise.resolve(url.includes("/players?") ? [] : current);

describe("readShare", () => {
  it("reads the finished drafts and sends no name or account id", async () => {
    const made = await readShare(PAGE, ANN, reading(league(true)), digest);
    if (!("snapshot" in made)) throw new Error(made.problem);
    expect(made.snapshot.season).toBe(2026);
    expect(made.snapshot.seasons.map((s) => s.season)).toEqual(["2026"]);
    const text = JSON.stringify(made.snapshot);
    for (const secret of ["Secret League", "Gridiron", "GG", "Taco", "Tuesday", ANN, BOB]) {
      expect(text).not.toContain(secret);
    }
    expect(text).toContain("ownerKey");
  });

  it("refuses a league the person has no team in", async () => {
    const other = "{33333333-3333-4333-8333-333333333333}";
    for (const swid of [other, null]) {
      const made = await readShare(PAGE, swid, reading(league(true)), digest);
      expect(made).toEqual({ problem: "You can only share a league you have a team in." });
    }
  });

  it("says why when ESPN can't be read or nothing is drafted", async () => {
    const none = await readShare(PAGE, ANN, reading(null), digest);
    expect("problem" in none && none.problem).toContain("Couldn't read this league");
    const early = await readShare(PAGE, ANN, reading(league(false)), digest);
    expect("problem" in early && early.problem).toContain("no finished draft");
  });

  it("strips names even from an odd league", () => {
    expect(withoutNames({ season: "2026", league: {} })).toEqual({
      season: "2026",
      league: { settings: {} },
    });
  });
});

describe("shareMessage", () => {
  const base = { kind: SHARE_MESSAGE, leagueId: "1111" };
  it("takes only our three actions on a real league id", () => {
    expect(shareMessage({ ...base, action: "status" })).not.toBeNull();
    expect(shareMessage({ ...base, action: "delete" })).not.toBeNull();
    expect(shareMessage({ ...base, action: "share", snapshot: {} })).not.toBeNull();
    expect(shareMessage({ ...base, action: "share" })).toBeNull();
    expect(shareMessage({ ...base, action: "list" })).toBeNull();
    expect(shareMessage({ ...base, action: "status", leagueId: "../admin" })).toBeNull();
    expect(shareMessage({ kind: "other", action: "status", leagueId: "1" })).toBeNull();
    expect(shareMessage(null)).toBeNull();
  });
});

describe("callShare", () => {
  const server = { ok: true, url: "https://x.test", token: "t" } as const;
  const status: ShareRequest = { kind: SHARE_MESSAGE, action: "status", leagueId: "1111" };
  const answers = (code: number, body: unknown): ShareFetch =>
    vi.fn(() => Promise.resolve({ status: code, json: () => Promise.resolve(body) }));

  it("uses one route with the method the action needs", async () => {
    const fetch = vi.fn<ShareFetch>(() =>
      Promise.resolve({ status: 204, json: () => Promise.reject(new Error("no body")) }),
    );
    for (const action of ["status", "delete"] as const) {
      await callShare(server, { ...status, action }, fetch);
    }
    await callShare(
      server,
      { ...status, action: "share", snapshot: { season: 2026, seasons: [] } },
      fetch,
    );
    expect(fetch.mock.calls.map(([url, init]) => [url, init.method])).toEqual(
      ["GET", "DELETE", "POST"].map((m) => ["https://x.test/api/v1/espn/leagues/1111/share", m]),
    );
    expect(fetch.mock.calls[2]?.[1].body).toBe('{"season":2026,"seasons":[]}');
  });

  it("passes on the server's answer or its reason", async () => {
    const shared = { shared: true, seasons: ["2026"], notes: [] };
    expect(await callShare(server, status, answers(200, shared))).toEqual({ ok: true, ...shared });
    expect(await callShare(server, status, answers(503, { detail: "No keys." }))).toEqual({
      ok: false,
      problem: "No keys.",
    });
    const signedOut = await callShare(server, status, answers(401, {}));
    expect(!signedOut.ok && signedOut.problem).toContain("Sign in");
    const broken = await callShare(server, status, answers(500, null));
    expect(!broken.ok && broken.problem).toBe(
      "Something went wrong on our side. Try again in a minute. (500)",
    );
    const down = await callShare(server, status, () => Promise.reject(new Error("offline")));
    expect(!down.ok && down.problem).toContain("We can't connect");
    const unset = await callShare({ ok: false, problem: "No server." }, status, answers(200, {}));
    expect(unset).toEqual({ ok: false, problem: "No server." });
  });
});

describe("the panel", () => {
  afterEach(() => document.getElementById(PANEL_ID)?.remove());

  function panel(
    answers: Partial<Record<ShareRequest["action"], ShareAnswer>>,
    { href = URL_, trusted = (_event: Event): boolean => true } = {},
  ) {
    let person = true;
    const sent: ShareRequest[] = [];
    const reads: string[] = [];
    let here = href;
    const made = new SharePanel({
      document,
      href: () => here,
      cookies: () => `SWID=${ANN}`,
      read: (url, headers) => {
        reads.push(url);
        return reading(league(true))(url, headers);
      },
      send: (request) => {
        sent.push(request);
        const answer = answers[request.action];
        return answer === undefined ? Promise.reject(new Error("gone")) : Promise.resolve(answer);
      },
      setInterval: () => 0,
      digest,
      trusted: (event) => trusted(event) && (event.type !== "keydown" || person),
      today: () => new Date("2026-12-22T00:00:00Z"),
    });
    made.start();
    const root = () => made.content;
    const text = () => root()?.textContent ?? "";
    const press = (label: string) => {
      const button = [...(root()?.querySelectorAll("button") ?? [])].find(
        (b) => b.textContent === label,
      );
      if (button === undefined) throw new Error(`no button ${label}: ${text()}`);
      button.click();
    };
    const move = (next: string) => {
      here = next;
      made.check();
    };
    const focused = (): Element | null =>
      (root()?.getRootNode() as ShadowRoot | undefined)?.activeElement ?? null;
    const keydown = (key: string, trusted = true) => {
      const outer = root()?.parentElement;
      const event = new KeyboardEvent("keydown", { key, bubbles: true, composed: true });
      person = trusted;
      outer?.dispatchEvent(event);
      person = true;
      return event;
    };
    return { sent, reads, text, press, move, focused, keydown };
  }

  const notShared = { ok: true, shared: false, seasons: [], notes: [] } as const;
  const shared: ShareAnswer = { ok: true, shared: true, seasons: ["2026"], notes: [] };
  const until = (check: () => boolean) => vi.waitFor(() => expect(check()).toBe(true));

  it("reads and sends nothing until asked, and nothing is shared without consent", async () => {
    const ui = panel({ status: notShared });
    expect(ui.sent).toEqual([]);
    expect(ui.reads).toEqual([]);
    ui.press("Share past drafts");
    await until(() => ui.text().includes(CONSENT_TITLE));
    expect(ui.text()).toContain("Handcuff shows them back to you in your league's pages.");
    expect(ui.text()).toContain("Not sent");
    ui.press("Cancel");
    expect(ui.sent.map((r) => r.action)).toEqual(["status"]);
    expect(ui.reads).toEqual([]);
  });

  it("ignores clicks a page script makes: nothing is sent", async () => {
    let person = true;
    const ui = panel({ status: notShared, share: shared }, { trusted: () => person });
    ui.press("Share past drafts");
    await until(() => ui.text().includes(CONSENT_TITLE));
    person = false;
    ui.press("Share");
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(ui.sent.map((r) => r.action)).toEqual(["status"]);
    expect(ui.reads).toEqual([]);
  });

  it("keeps its box out of the page's reach, and by default trusts only real clicks", () => {
    const made = new SharePanel({
      document,
      href: () => URL_,
      cookies: () => "",
      read: () => Promise.resolve(null),
      send: () => Promise.reject(new Error("must not be called")),
      setInterval: () => 0,
      today: () => new Date("2026-12-22T00:00:00Z"),
    });
    made.start();
    expect(document.getElementById(PANEL_ID)?.shadowRoot).toBeNull();
    made.content?.querySelector("button")?.click(); // a script's click
    expect(made.content?.textContent).toBe("Share past drafts");
  });

  it("shares after consent, says how many seasons were saved, and deletes", async () => {
    const ui = panel({ status: notShared, share: shared, delete: notShared });
    ui.press("Share past drafts");
    await until(() => ui.text().includes(CONSENT_TITLE));
    ui.press("Share");
    await until(() => ui.text().includes("Saved 1 season: 2026."));
    expect(ui.sent[1]?.snapshot?.seasons).toHaveLength(1);
    // The server shows drafts back only when they were shared under words that say so.
    expect(ui.sent[1]?.snapshot?.wording).toBe(2);
    ui.press("Delete them");
    await until(() => ui.text().includes("Your copy of this league's drafts is deleted."));
    expect(ui.sent.map((r) => r.action)).toEqual(["status", "share", "delete"]);
  });

  it("shows why nothing was saved", async () => {
    const ui = panel({ status: { ok: false, problem: "Set the two keys." } });
    ui.press("Share past drafts");
    await until(() => ui.text().includes("Set the two keys."));
    ui.press("Close");
    const empty = panel({
      status: notShared,
      share: { ...notShared, notes: ["2026: it can't be read"] },
    });
    document.querySelectorAll(`#${PANEL_ID}`)[0]?.remove();
    empty.press("Share past drafts");
    await until(() => empty.text().includes(CONSENT_TITLE));
    empty.press("Share");
    await until(() => empty.text().includes("Nothing was saved"));
  });

  it("says when the extension doesn't answer", async () => {
    const ui = panel({});
    ui.press("Share past drafts");
    await until(() => ui.text().includes("reload this page"));
  });

  it("goes away off a league page and sends nothing for a league the page left", async () => {
    const ui = panel({ status: notShared, share: shared });
    ui.press("Share past drafts");
    await until(() => ui.text().includes(CONSENT_TITLE));
    ui.press("Share");
    ui.move(URL_.replace("1111", "2222"));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(ui.sent.map((r) => r.action)).toEqual(["status"]);
    expect(ui.text()).toBe("Share past drafts");
    ui.move("https://fantasy.espn.com/football/");
    expect(document.getElementById(PANEL_ID)).toBeNull();
  });
});

describe("the panel and keyboard focus", () => {
  afterEach(() => {
    document.getElementById(PANEL_ID)?.remove();
    document.getElementById("their-search")?.remove();
  });
  // Same fake as above, reduced: only what these tests need.
  function ui(answers: Partial<Record<ShareRequest["action"], ShareAnswer>>) {
    let here = URL_;
    const made = new SharePanel({
      document,
      href: () => here,
      cookies: () => `SWID=${ANN}`,
      read: reading(league(true)),
      send: (request) => {
        const answer = answers[request.action];
        return answer === undefined ? Promise.reject(new Error("gone")) : Promise.resolve(answer);
      },
      setInterval: () => 0,
      digest,
      trusted: () => true,
      today: () => new Date("2026-12-22T00:00:00Z"),
    });
    made.start();
    const root = () => made.content as HTMLElement;
    const text = () => root().textContent ?? "";
    const button = (label: string) =>
      [...root().querySelectorAll("button")].find((b) => b.textContent === label) as HTMLElement;
    const focused = () => (root().getRootNode() as ShadowRoot).activeElement;
    const press = (label: string) => {
      button(label).focus();
      button(label).click();
    };
    const heading = () => root().querySelector("h2");
    const esc = () => {
      const event = new KeyboardEvent("keydown", {
        key: "Escape",
        bubbles: true,
        cancelable: true,
      });
      root().querySelector(".box")?.dispatchEvent(event);
      return event;
    };
    return {
      made,
      root,
      text,
      button,
      focused,
      press,
      heading,
      esc,
      move: (u: string) => {
        here = u;
        made.check();
      },
    };
  }
  const notShared = { ok: true, shared: false, seasons: [], notes: [] } as const;
  const shared: ShareAnswer = { ok: true, shared: true, seasons: ["2026"], notes: [] };
  const until = (check: () => boolean) => vi.waitFor(() => expect(check()).toBe(true));

  it("puts focus on each new heading through open, consent, shared, delete and deleted", async () => {
    const p = ui({ status: notShared, share: shared, delete: notShared });
    p.press("Share past drafts");
    await until(() => p.text().includes(CONSENT_TITLE));
    expect(p.focused()).toBe(p.heading());
    expect(p.heading()?.getAttribute("tabindex")).toBe("-1");
    p.press("Share");
    await until(() => p.text().includes("This league is shared"));
    expect(p.focused()?.textContent).toBe("This league is shared");
    p.press("Delete them");
    await until(() => p.text().includes("Your copy of this league's drafts is deleted."));
    expect(p.focused()?.textContent).toBe("Deleted");
  });

  it("names the box by its heading and describes it by its lines, without trapping focus", async () => {
    const p = ui({ status: notShared });
    p.press("Share past drafts");
    await until(() => p.text().includes(CONSENT_TITLE));
    const box = p.root().querySelector(".box") as HTMLElement;
    expect(box.getAttribute("aria-labelledby")).toBe(p.heading()?.id);
    const ids = (box.getAttribute("aria-describedby") ?? "").split(" ");
    expect(ids).toHaveLength(6);
    for (const id of ids) expect(box.querySelector(`#${id}`)).not.toBeNull();
    expect(box.getAttribute("aria-modal")).toBeNull();
  });

  it("returns focus to the button on Cancel, Close and Escape", async () => {
    const p = ui({ status: notShared });
    for (const how of ["Cancel", "Escape"]) {
      p.press("Share past drafts");
      await until(() => p.text().includes(CONSENT_TITLE));
      if (how === "Escape") {
        const event = p.esc();
        expect(event.defaultPrevented).toBe(true);
      } else p.press(how);
      expect(p.text()).toBe("Share past drafts");
      expect(p.focused()).toBe(p.button("Share past drafts"));
    }
  });

  it("returns focus to the button on Close", async () => {
    const p = ui({ status: { ok: false, problem: "Set the two keys." } });
    p.press("Share past drafts");
    await until(() => p.text().includes("Set the two keys."));
    expect(p.focused()).toBe(p.heading());
    p.press("Close");
    expect(p.focused()).toBe(p.button("Share past drafts"));
  });

  it("does not let Escape close the box while sharing or deleting", async () => {
    const later: { finish: ((a: ShareAnswer) => void) | null } = { finish: null };
    // A share that never answers keeps the box on "Sharing…".
    const hang = new SharePanel({
      document,
      href: () => URL_,
      cookies: () => `SWID=${ANN}`,
      read: reading(league(true)),
      send: (request) =>
        request.action === "status"
          ? Promise.resolve(notShared)
          : new Promise<ShareAnswer>((resolve) => (later.finish = resolve)),
      setInterval: () => 0,
      digest,
      trusted: () => true,
      today: () => new Date("2026-12-22T00:00:00Z"),
    });
    hang.start();
    const root = () => hang.content as HTMLElement;
    const click = (label: string) =>
      [...root().querySelectorAll("button")].find((b) => b.textContent === label)?.click();
    click("Share past drafts");
    await until(() => (root().textContent ?? "").includes(CONSENT_TITLE));
    click("Share");
    await until(() => (root().textContent ?? "").includes("Sharing…"));
    const event = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    root().querySelector(".box")?.dispatchEvent(event);
    expect(root().textContent).toContain("Sharing…");
    expect(event.defaultPrevented).toBe(false);
    await until(() => later.finish !== null);
    later.finish?.(shared);
    await until(() => (root().textContent ?? "").includes("This league is shared"));
  });

  it("ignores an Escape a page script made up", async () => {
    const trusted = vi.fn((event: Event) => event.type !== "keydown");
    const made = new SharePanel({
      document,
      href: () => URL_,
      cookies: () => "",
      read: reading(league(true)),
      send: () => Promise.resolve(notShared),
      setInterval: () => 0,
      digest,
      trusted,
      today: () => new Date("2026-12-22T00:00:00Z"),
    });
    made.start();
    const root = made.content as HTMLElement;
    root.querySelector("button")?.click();
    await until(() => (root.textContent ?? "").includes(CONSENT_TITLE));
    const event = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    root.querySelector(".box")?.dispatchEvent(event);
    expect(root.textContent).toContain(CONSENT_TITLE);
    expect(event.defaultPrevented).toBe(false);
  });

  it("moves no focus when the league changes with focus outside the box", async () => {
    const theirs = document.createElement("input");
    theirs.id = "their-search";
    document.body.append(theirs);
    const p = ui({ status: notShared });
    p.press("Share past drafts");
    await until(() => p.text().includes(CONSENT_TITLE));
    theirs.focus();
    p.move(URL_.replace("1111", "2222"));
    expect(p.text()).toBe("Share past drafts");
    expect(document.activeElement).toBe(theirs);
  });

  it("does not take focus from the person's own field when an answer arrives late", async () => {
    const theirs = document.createElement("input");
    theirs.id = "their-search";
    document.body.append(theirs);
    let answer: (a: ShareAnswer) => void = () => undefined;
    const made = new SharePanel({
      document,
      href: () => URL_,
      cookies: () => "",
      read: reading(league(true)),
      send: () => new Promise<ShareAnswer>((resolve) => (answer = resolve)),
      setInterval: () => 0,
      digest,
      trusted: () => true,
      today: () => new Date("2026-12-22T00:00:00Z"),
    });
    made.start();
    const root = made.content as HTMLElement;
    root.querySelector("button")?.click();
    theirs.focus();
    answer(notShared);
    await until(() => (root.textContent ?? "").includes(CONSENT_TITLE));
    expect(document.activeElement).toBe(theirs);
  });
});
