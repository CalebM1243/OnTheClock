/** Practice, signed out (issue #1130): the button says that a sign-in comes first. The league's
 * settings are "Your league"'s, saved in the browser, so they are there after it. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { forgetAccountProbe } from "../src/site/account-probe";
import { DEFAULT_SETUP } from "../src/site/league-setup";
import { type PracticeFetch } from "../src/practice/load";
import { SetupForm } from "../src/practice/Setup";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});
beforeEach(forgetAccountProbe);

const me = (body: unknown) =>
  vi.stubGlobal(
    "fetch",
    vi.fn(() => Promise.resolve({ ok: true, json: () => Promise.resolve(body) })),
  );
const refusing: PracticeFetch = () =>
  Promise.resolve({ status: 401, json: () => Promise.resolve({}) });

const form = (token = "") =>
  render(
    <SetupForm
      api={{ fetch: refusing, baseUrl: "https://otc.example", token }}
      setup={DEFAULT_SETUP}
      onStarted={() => undefined}
    />,
  );

describe("the practice form, signed out", () => {
  it("says 'Sign in and start', and a press asks for the sign-in", async () => {
    me({ google: true, signedIn: false });
    form();
    fireEvent.click(await screen.findByRole("button", { name: "Sign in and start" }));
    await screen.findByText("Sign in to start your practice draft.");
  });

  it.each([
    ["signed in", { google: true, signedIn: true }, ""],
    ["with a key", { google: true, signedIn: false }, "k"],
    ["with Google off", { google: false, signedIn: false }, ""],
  ])("keeps the usual button %s", async (_who, answer, token) => {
    me(answer);
    form(token);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "Start the practice draft" })).toBeTruthy();
  });
});
