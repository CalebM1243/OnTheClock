/** The Draft page as it opens (#1498): no sign-in until the server has said who is here. */
import { act, cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App, type Account, type AppProps } from "../src/dashboard/app";
import type { TextStore } from "../src/dashboard/remembered";
import { SIGNED_IN_NOTE } from "../src/site/signed-in-note";

class Store implements TextStore {
  constructor(readonly data = new Map<string, string>()) {}
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const SIGNED_OUT: Account = { google: true, signedIn: false, email: null };

/** Runs one step and lets the page take what came of it. */
async function settle(step: () => void): Promise<void> {
  await act(async () => {
    step();
    await Promise.resolve();
  });
}

function open(extra: Partial<AppProps> = {}) {
  let answer: (account: Account) => void = () => undefined;
  let fail: () => void = () => undefined;
  const loadAccount = () =>
    new Promise<Account>((resolve, reject) => {
      answer = resolve;
      fail = () => reject(new Error("offline"));
    });
  render(
    <App
      serverUrl="https://draft.example"
      storage={new Store()}
      loadAccount={loadAccount}
      {...extra}
    />,
  );
  return {
    answer: (account: Account) => settle(() => answer(account)),
    fail: () => settle(fail),
  };
}

const key = () => screen.queryByLabelText("Access key", { exact: false });
const google = () => screen.queryByRole("link", { name: "Sign in with Google" });
const place = () => document.querySelector(".otd-who-wait");

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("while the server is asked who is here", () => {
  it("shows neither sign-in nor key field, and keeps their place on the form", async () => {
    const page = open();
    expect(key()).toBeNull();
    expect(google()).toBeNull();
    expect(place()).not.toBeNull();
    await page.answer(SIGNED_OUT);
    expect(google()).not.toBeNull();
    expect(place()).toBeNull();
  });

  it("keeps no place for someone who was signed in last time", () => {
    open({ storage: new Store(new Map([[SIGNED_IN_NOTE, "1"]])) });
    expect(key()).toBeNull();
    expect(place()).toBeNull();
  });

  it("leaves a key kept here where it was", () => {
    const kept = JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} });
    open({ storage: new Store(new Map([["ontheclock.dashboard.v1", kept]])) });
    expect(key()).not.toBeNull();
  });

  it("asks for a key once the check has failed", async () => {
    const page = open();
    await page.fail();
    await waitFor(() => expect(key()).not.toBeNull());
  });

  it("asks for a key when no answer comes", async () => {
    vi.useFakeTimers();
    open();
    expect(key()).toBeNull();
    await settle(() => {
      vi.advanceTimersByTime(4_000);
    });
    expect(key()).not.toBeNull();
  });
});
