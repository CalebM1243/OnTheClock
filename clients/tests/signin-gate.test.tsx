import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { forgetAccountProbe } from "../src/site/account-probe";
import { type GatedPage, SignInPage } from "../src/site/SignInGate";

function server(google: boolean, signup?: string): void {
  forgetAccountProbe();
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      new Response(JSON.stringify({ google, signedIn: false, signup }), { status: 200 }),
    ),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});

const PAGES: readonly (readonly [GatedPage, string, string])[] = [
  ["league", "Sign in to see your league", "Works with Sleeper and ESPN leagues."],
  ["board", "Sign in to see your tiers", "Every player ranked for your league's scoring."],
  ["scouting", "Sign in to scout your league", "How each manager in your league drafts."],
  ["rewind", "Sign in to replay a draft", "See how your draft would have gone with Handcuff."],
  ["dynasty", "Sign in to see dynasty values", ""],
  [
    "account",
    "Sign in to see your account",
    "What Handcuff keeps about you, and how to delete it.",
  ],
];

const gate = (page: GatedPage) =>
  render(<SignInPage page={page} wrongKey={false} onKey={() => undefined} />);

describe("the sign-in screen (#1304)", () => {
  it.each(PAGES)("says what signing in gets you on %s", async (page, heading, sentence) => {
    server(true, "open");
    const { container } = gate(page);
    expect(screen.getByRole("heading", { name: heading })).toBeTruthy();
    if (sentence !== "") expect(screen.getByText(sentence)).toBeTruthy();
    await screen.findByRole("link", { name: "Sign in with Google" });
    // The key field is folded away, and nothing says who may join when anyone may.
    expect(container.querySelector("details.otd-key")?.hasAttribute("open")).toBe(false);
    expect(screen.queryByText(/invite/i)).toBeNull();
    expect(screen.queryByRole("tab")).toBeNull();
  });

  it.each(["invite", "full"])("says it is invite only when sign-up is %s", async (signup) => {
    server(true, signup);
    gate("league");
    await screen.findByText("Handcuff is invite only for now.");
  });

  it("is the key field alone on a server without Google sign-in", async () => {
    server(false);
    gate("league");
    await screen.findByLabelText("Access key");
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
  });
});
