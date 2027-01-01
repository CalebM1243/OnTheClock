/** The Draft page when it can't read what it needs (#1548): it says so, and doesn't ask
 * someone who was signed in for a key. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App, type Account, type AppProps } from "../src/dashboard/app";
import type { TextStore } from "../src/dashboard/remembered";
import { watchedFetch } from "../src/dashboard/watched-fetch";
import { SIGNED_IN_NOTE } from "../src/site/signed-in-note";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const LEAGUE = "1180000000000000002";
const SIGNED_IN: Account = { google: true, signedIn: true, email: "me@example.com" };
const SIGNED_OUT: Account = { google: true, signedIn: false, email: null };
class Store implements TextStore {
  constructor(readonly data = new Map<string, string>()) {}
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const signedInBefore = () => new Store(new Map([[SIGNED_IN_NOTE, "1"]]));

function open(props: Partial<AppProps>, storage = signedInBefore()) {
  return render(
    <App
      serverUrl="https://draft.example"
      storage={storage}
      leagueId={LEAGUE}
      loadAccount={() => Promise.resolve(SIGNED_IN)}
      {...props}
    />,
  );
}

const block = () => screen.queryByText("We couldn't load your draft", { exact: false });
const retry = () => fireEvent.click(screen.getByRole("button", { name: "Try again" }));
const offline = () => Promise.reject(new Error("offline"));

describe("the Draft page that can't read", () => {
  it("says so for the league's read, and reads again at 'Try again'", async () => {
    const readLeague = vi.fn((_id: string, _token: string, _user?: string, onFail?: () => void) => {
      onFail?.();
      return Promise.resolve(null);
    });
    open({ readLeague });
    await waitFor(() => expect(block()).not.toBeNull());
    const before = readLeague.mock.calls.length;
    retry();
    await waitFor(() => expect(readLeague.mock.calls.length).toBeGreaterThan(before));
  });

  it("says so for the sign-in check, with no key box", async () => {
    open({ loadAccount: offline });
    await waitFor(() => expect(block()).not.toBeNull());
    expect(screen.queryByLabelText("Access key", { exact: false })).toBeNull();
  });

  it("keeps the card's place, not the link box, until the sign-in check answers", async () => {
    let answer: (account: Account) => void = () => undefined;
    const loadAccount = () => new Promise<Account>((done) => (answer = done));
    open({ loadAccount });
    const box = () => screen.queryByLabelText("Draft link or number", { exact: false });
    const folded = () => box()?.closest("details") !== null;
    expect(box() === null || folded()).toBe(true);
    answer(SIGNED_OUT);
    await waitFor(() => expect(box() !== null && !folded()).toBe(true));
    cleanup();
    // Somebody new: the box is the page, and stays.
    open({ loadAccount: () => new Promise(() => undefined) }, new Store());
    expect(box() !== null && !folded()).toBe(true);
  });

  it("asks as before when nobody was here, or they are signed out", async () => {
    open({ loadAccount: offline }, new Store());
    await screen.findByLabelText("Access key", { exact: false });
    expect(block()).toBeNull();
    cleanup();
    open({ loadAccount: () => Promise.resolve(SIGNED_OUT) });
    await screen.findByRole("link", { name: "Sign in with Google" });
    expect(block()).toBeNull();
  });
});

describe("what counts as a failed read", () => {
  const said = async (answer: () => Promise<Response>): Promise<number> => {
    vi.stubGlobal("fetch", answer);
    let failures = 0;
    await watchedFetch(() => failures++)("/x").catch(() => undefined);
    vi.unstubAllGlobals();
    return failures;
  };
  const status = (code: number) => () => Promise.resolve(new Response("{}", { status: code }));

  it("is no answer, too many tries or a 5xx, not a missing league or no sign-in", async () => {
    expect(await said(() => Promise.reject(new Error("offline")))).toBe(1);
    expect(await said(status(500))).toBe(1);
    expect(await said(status(429))).toBe(1);
    expect(await said(status(404))).toBe(0);
    expect(await said(status(401))).toBe(0);
  });
});
