/** The Draft page takes a league's link or number too (issue #954). */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App, type ClientLike, type TextStore } from "../src/dashboard/app";
import {
  ALREADY_DRAFTED,
  LEAGUE_UNREAD,
  NOT_A_DRAFT,
  NO_DRAFT_YET,
  resolveAtOnce,
  resolveInput,
  type ReadLeague,
} from "../src/dashboard/league-draft";
import type { LeagueState } from "../src/league/draft-state";

afterEach(cleanup);

const LEAGUE = "1180208371531350016";
const DRAFT = "9001";

const read =
  (state: LeagueState | null, name: string | null = "Office"): ReadLeague =>
  () =>
    Promise.resolve(state === null ? null : { state, name, draftSlot: null });

describe("what the draft box takes", () => {
  it("follows a draft's link or number at once, with no league read", () => {
    expect(resolveAtOnce("https://sleeper.com/draft/nfl/9001", read(null))).toEqual({
      kind: "draft",
      draftId: DRAFT,
    });
    expect(resolveAtOnce("12345", undefined)).toEqual({ kind: "draft", draftId: "12345" });
    // Not a league number (too short): a draft, whether leagues can be read or not.
    expect(resolveAtOnce("12345", read(null))).toEqual({ kind: "draft", draftId: "12345" });
  });

  it("needs a look at Sleeper for a league's link or a long number", () => {
    expect(resolveAtOnce(`https://sleeper.com/leagues/${LEAGUE}/team`, read(null))).toBeNull();
    expect(resolveAtOnce(LEAGUE, read(null))).toBeNull();
  });

  it("refuses nonsense with the old message", () => {
    for (const text of ["", "two words", "https://example.com/leagues/1", "../.."]) {
      expect(resolveAtOnce(text, read(null))).toEqual({ kind: "problem", message: NOT_A_DRAFT });
    }
  });

  it("follows the league's draft from its link or its number", async () => {
    const found = read({ kind: "pre-draft", draftId: "777" });
    for (const text of [`https://sleeper.com/leagues/${LEAGUE}`, LEAGUE]) {
      expect(await resolveInput(text, "", found)).toEqual({ kind: "draft", draftId: "777" });
    }
    const drafting = read({ kind: "drafting", draftId: "778" });
    expect(await resolveInput(LEAGUE, "", drafting)).toEqual({ kind: "draft", draftId: "778" });
  });

  it("tries a long number as a draft when Sleeper knows no such league", async () => {
    expect(await resolveInput(LEAGUE, "", read(null))).toEqual({ kind: "draft", draftId: LEAGUE });
  });

  it("says plainly what is wrong with a league that can't be followed", async () => {
    const link = `https://sleeper.com/leagues/${LEAGUE}`;
    const message = async (state: LeagueState | null) =>
      (await resolveInput(link, "", read(state))) as { message: string };
    expect((await message({ kind: "pre-draft", draftId: null })).message).toBe(NO_DRAFT_YET);
    expect((await message({ kind: "drafted" })).message).toBe(ALREADY_DRAFTED);
    expect((await message({ kind: "over" })).message).toBe(ALREADY_DRAFTED);
    expect((await message(null)).message).toBe(LEAGUE_UNREAD);
  });
});

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function show(
  readLeague: ReadLeague,
  extra: { leagueId?: string | null; store?: Store; paste?: string } = {},
) {
  const created: { draftId: string }[] = [];
  const client: ClientLike = {
    start: () => undefined,
    retry: () => undefined,
    stop: () => undefined,
    online: () => undefined,
    offline: () => undefined,
  };
  render(
    <App
      serverUrl="https://draft.example"
      storage={extra.store ?? new Store()}
      createClient={(options) => {
        created.push({ draftId: options.draftId });
        return client;
      }}
      readLeague={readLeague}
      leagueId={extra.leagueId ?? null}
      pasteFromAddress={extra.paste ?? null}
    />,
  );
  return created;
}

const type = (label: string, value: string) =>
  fireEvent.input(screen.getByLabelText(label, { exact: false }), { target: { value } });

describe("what a wrong paste says", () => {
  it("names an ESPN link, a Yahoo link and a username, each with its next step", () => {
    const espn = resolveAtOnce("https://fantasy.espn.com/football/league?leagueId=1", read(null));
    expect(espn).toMatchObject({ kind: "problem", message: expect.stringContaining("ESPN") });
    expect(espn).toMatchObject({ link: { href: "/app/extension/" } });
    expect(resolveAtOnce("https://football.fantasysports.yahoo.com/f1/1", read(null))).toEqual({
      kind: "problem",
      message: "Handcuff works with Sleeper and ESPN, not Yahoo.",
    });
    expect(resolveAtOnce("me_user", read(null))).toEqual({
      kind: "problem",
      message: "To find your league by username, use the League page.",
      link: { href: "/app/league/", label: "Open the League page" },
    });
  });

  it("says to sign in, not that the link is bad, when the server answers 401", async () => {
    const link = `https://sleeper.com/leagues/${LEAGUE}`;
    const signedOut: ReadLeague = () => Promise.resolve({ problem: "signin", message: "" });
    expect(await resolveInput(link, "", signedOut)).toEqual({
      kind: "problem",
      message: "Sign in first, then follow the draft.",
    });
    const off: ReadLeague = () => Promise.resolve({ problem: "offline", message: "Server off." });
    expect(await resolveInput(link, "", off)).toEqual({ kind: "problem", message: "Server off." });
    const busy: ReadLeague = () => Promise.resolve({ problem: "busy", message: "Wait." });
    expect(await resolveInput(link, "", busy)).toEqual({ kind: "problem", message: "Wait." });
    // A bare number may be a draft: it is followed whatever stopped the league read.
    for (const read of [signedOut, off, busy]) {
      expect(await resolveInput(LEAGUE, "", read)).toEqual({ kind: "draft", draftId: LEAGUE });
    }
  });
});

describe("the draft page", () => {
  it("keeps a pasted league link through a signed-out try and sign-in, and says why", async () => {
    const signedOut: ReadLeague = () => Promise.resolve({ problem: "signin", message: "" });
    show(signedOut);
    type("Draft link or number", `https://sleeper.com/leagues/${LEAGUE}`);
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Sign in first, then follow the draft.",
    );
    const box = screen.getByLabelText<HTMLInputElement>("Draft link or number", { exact: false });
    expect(box.value).toBe(`https://sleeper.com/leagues/${LEAGUE}`);
  });

  it("puts a league number carried back from sign-in into the box, and follows nothing", () => {
    const created = show(read(null), { paste: LEAGUE });
    const box = screen.getByLabelText<HTMLInputElement>("Draft link or number", { exact: false });
    expect(box.value).toBe(LEAGUE);
    expect(created).toEqual([]);
  });

  it("puts nothing in the box for a carried value that is not a league number", () => {
    show(read(null), { paste: "<script>alert(1)</script>" });
    const box = screen.getByLabelText<HTMLInputElement>("Draft link or number", { exact: false });
    expect(box.value).toBe("");
  });

  it("links the ESPN words to the extension page", async () => {
    show(read(null));
    type("Draft link or number", "https://fantasy.espn.com/football/league?leagueId=1");
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("That's an ESPN league.");
    expect(
      within(alert).getByRole("link", { name: "Get the extension" }).getAttribute("href"),
    ).toBe("/app/extension/");
  });

  it("follows a pasted league link's draft", async () => {
    const created = show(read({ kind: "pre-draft", draftId: "777" }));
    type("Draft link or number", `https://sleeper.com/leagues/${LEAGUE}`);
    type("Access key", "dashboard-token-0123456789");
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    await waitFor(() => expect(created).toEqual([{ draftId: "777" }]));
  });

  it("shows why a league with no draft can't be followed", async () => {
    const created = show(read({ kind: "pre-draft", draftId: null }));
    type("Draft link or number", LEAGUE);
    type("Access key", "dashboard-token-0123456789");
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    expect((await screen.findByRole("alert")).textContent).toBe(NO_DRAFT_YET);
    expect(created).toEqual([]);
  });

  it("offers the chosen league's draft by name, when it hasn't finished drafting", async () => {
    const created = show(read({ kind: "drafting", draftId: "778" }, "Office <b>League</b>"), {
      leagueId: LEAGUE,
    });
    type("Access key", "dashboard-token-0123456789");
    const button = await screen.findByRole("button", {
      name: "Open the draft",
    });
    button.focus();
    fireEvent.click(button);
    await waitFor(() => expect(created).toEqual([{ draftId: "778" }]));
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Live draft"));
  });

  it("offers nothing for a league that has drafted, or when none is chosen", async () => {
    const asked = vi.fn(read({ kind: "drafted" }));
    show(asked, { leagueId: LEAGUE });
    type("Access key", "dashboard-token-0123456789");
    await waitFor(() => expect(asked).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: /^Follow .+'s draft$/ })).toBeNull();
    cleanup();
    const none = vi.fn(read({ kind: "pre-draft", draftId: "1" }));
    show(none, { leagueId: null });
    type("Access key", "dashboard-token-0123456789");
    expect(none).not.toHaveBeenCalled();
  });
});
