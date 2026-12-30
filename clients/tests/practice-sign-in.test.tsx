/** Practice, signed out (issue #1130): the chosen settings wait through sign-in. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { forgetAccountProbe } from "../src/site/account-probe";
import {
  clearKept,
  KEPT_KEY,
  loadKept,
  readKept,
  saveKept,
  tabStore,
  type KeptStore,
} from "../src/practice/kept-settings";
import { DEFAULT_SETTINGS, type PracticeFetch } from "../src/practice/load";
import { SetupForm } from "../src/practice/Setup";
import { DEFAULT_SETUP } from "../src/site/league-setup";
import { spotValue, tapSpot } from "./spot-buttons";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});
beforeEach(forgetAccountProbe);

class Tab implements KeptStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

const MINE = { ...DEFAULT_SETTINGS, teams: 10, slot: 7, scoring: "half" as const };

describe("what is kept through sign-in", () => {
  it("is put back as it was", () => {
    const tab = new Tab();
    saveKept(tab, { settings: MINE, byHand: false, spot: 3 });
    expect(loadKept(tab)).toEqual({ settings: MINE, byHand: false, spot: 3 });
    clearKept(tab);
    expect(loadKept(tab)).toBeNull();
  });

  it("falls back to the usual settings for anything odd or old, field by field", () => {
    const odd = readKept({
      settings: {
        teams: 99,
        lineup: "9qb",
        scoring: "half",
        bench: "six",
        flex: 7,
        kicker: "yes",
        tePremium: 3,
        slot: 40,
        draftType: "auction",
        budget: 123,
        sleeperLeague: "<script>",
      },
      byHand: "yes",
      spot: "3",
    });
    expect(odd).toEqual({
      settings: { ...DEFAULT_SETTINGS, scoring: "half", draftType: "auction" },
      byHand: false,
      spot: null,
    });
    for (const nothing of [null, 3, "x", [], {}, { settings: 4 }]) {
      expect(readKept(nothing)).toBeNull();
    }
  });

  it("gives a by-hand draft a spot, never a draw", () => {
    expect(readKept({ settings: { ...MINE, slot: null }, byHand: true })?.settings.slot).toBe(1);
  });

  it("never breaks the page: garbage, a full store and a blocked store", () => {
    const tab = new Tab();
    tab.setItem(KEPT_KEY, "{not json");
    expect(loadKept(tab)).toBeNull();
    const full: KeptStore = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("full");
      },
      removeItem: () => {
        throw new Error("blocked");
      },
    };
    expect(loadKept(full)).toBeNull();
    expect(() => saveKept(full, { settings: MINE, byHand: false, spot: 3 })).not.toThrow();
    expect(() => clearKept(full)).not.toThrow();
    expect(loadKept(null)).toBeNull();
    expect(() => saveKept(null, { settings: MINE, byHand: false, spot: 3 })).not.toThrow();
    vi.stubGlobal("sessionStorage", undefined);
    expect(tabStore()).toBeNull();
  });
});

const me = (body: unknown) =>
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve(body) })),
  );
const refusing: PracticeFetch = () =>
  Promise.resolve({ status: 401, json: () => Promise.resolve({}) });

const form = (props: Record<string, unknown> = {}) =>
  render(
    <SetupForm
      setup={DEFAULT_SETUP}
      api={{ fetch: refusing, baseUrl: "https://otc.example", token: "" }}
      onStarted={() => undefined}
      {...props}
    />,
  );

describe("the practice form, signed out", () => {
  it("says 'Sign in and start', and keeps the choices for the trip to Google", async () => {
    me({ google: true, signedIn: false });
    const tab = new Tab();
    const signIn = vi.fn();
    // The league's settings live in "Your league" and stay through the trip; the form keeps
    // who makes the picks.
    form({ tab, signIn, setup: { ...DEFAULT_SETUP, teams: 10, slot: 7, scoring: "half" } });
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(await screen.findByRole("button", { name: "Sign in and start" }));
    expect(signIn).toHaveBeenCalledWith("/auth/google/start?next=%2Fapp%2F");
    expect(loadKept(tab)).toMatchObject({
      settings: { teams: 10, slot: 7, scoring: "half" },
      byHand: true,
    });
  });

  it("fills the same choices in again after sign-in, and a draft never starts by itself", async () => {
    me({ google: true, signedIn: true });
    const tab = new Tab();
    saveKept(tab, { settings: MINE, byHand: true, spot: null });
    const started = vi.fn();
    const fetch = vi.fn<PracticeFetch>(() => Promise.reject(new Error("no request expected")));
    // The spot tapped before the trip was saved in "Your league", and is chosen on the way back.
    form({
      tab,
      setup: { ...DEFAULT_SETUP, slot: 6 },
      onStarted: started,
      api: { fetch, baseUrl: "https://otc.example", token: "" },
    });
    expect(
      screen.getByRole<HTMLInputElement>("radio", { name: "I enter every pick" }).checked,
    ).toBe(true);
    expect(spotValue()).toBe("6");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Start the practice draft" })).toBeTruthy(),
    );
    expect(fetch).not.toHaveBeenCalled();
    expect(started).not.toHaveBeenCalled();
  });

  it("brings the chosen draft spot back from sign-in", async () => {
    me({ google: true, signedIn: false });
    const tab = new Tab();
    form({ tab, signIn: vi.fn() });
    tapSpot(5);
    fireEvent.click(await screen.findByRole("button", { name: "Sign in and start" }));
    cleanup();
    form({ tab });
    expect(spotValue()).toBe("5");
  });

  it("keeps the choices when a start is refused for sign-in, and drops them once a draft starts", async () => {
    me({ google: false, signedIn: false });
    const tab = new Tab();
    form({ tab, setup: { ...DEFAULT_SETUP, teams: 14 } });
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await screen.findByText("Sign in to start your practice draft.");
    expect(loadKept(tab)?.settings.teams).toBe(14);
    cleanup();
    const ok: PracticeFetch = () =>
      Promise.resolve({ status: 200, json: () => Promise.resolve({ draftId: "d" }) });
    const started = vi.fn();
    form({
      tab,
      onStarted: started,
      api: { fetch: ok, baseUrl: "https://otc.example", token: "" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await waitFor(() => expect(started).toHaveBeenCalled());
    expect(loadKept(tab)).toBeNull();
  });

  it("works with blocked browser storage", async () => {
    me({ google: false, signedIn: false });
    form({ tab: null });
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await screen.findByText("Sign in to start your practice draft.");
  });

  it("keeps the usual button with a key, or when Google is off", async () => {
    me({ google: true, signedIn: false });
    form({ tab: new Tab(), api: { fetch: refusing, baseUrl: "https://otc.example", token: "k" } });
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "Start the practice draft" })).toBeTruthy();
  });
});

describe("signed out before the league is read (#1550)", () => {
  it("has a sign-in button that still presses", async () => {
    me({ google: true, signedIn: false });
    const signIn = vi.fn();
    form({ tab: new Tab(), signIn, espn: "123456" });
    const button = await screen.findByRole<HTMLButtonElement>("button", { name: "Sign in" });
    expect(button.disabled).toBe(false);
    fireEvent.click(button);
    expect(signIn).toHaveBeenCalled();
  });
});
