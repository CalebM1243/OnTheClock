/** The calculator's sign-in button inside another app (#1704): say to open a browser. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GuillotinePage } from "../src/guillotine/GuillotinePage";
import { forgetAccountProbe } from "../src/site/account-probe";

const INSTAGRAM =
  "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Instagram 350.1.0.0";
const OWN = "See your own league's odds";

function open(signedIn: boolean): void {
  vi.stubGlobal("navigator", { userAgent: INSTAGRAM, cookieEnabled: true });
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      new Response(JSON.stringify({ google: true, signedIn, signup: "open" }), { status: 200 }),
    ),
  );
  forgetAccountProbe();
  render(<GuillotinePage />);
}

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("the calculator inside another app", () => {
  it("shows the notice in place of the sign-in button", async () => {
    open(false);
    expect(await screen.findByText("Open this page in your browser to sign in")).toBeTruthy();
    expect(screen.queryByRole("link", { name: OWN })).toBeNull();
  });

  it("keeps the button for someone signed in already", async () => {
    open(true);
    expect((await screen.findByRole("link", { name: OWN })).getAttribute("href")).toBe(
      "../league/",
    );
  });
});
