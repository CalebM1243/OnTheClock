import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { forgetAccountProbe } from "../src/site/account-probe";
import { type GatedPage, SignInPage, useSignedOut } from "../src/site/SignInGate";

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
  it("puts the League page's own box above the sample league (#3217)", async () => {
    server(true, "open");
    const look = <p>The box</p>;
    render(<SignInPage page="league" wrongKey={false} onKey={() => undefined} look={look} />);
    const sample = await screen.findByRole("link", { name: "See a sample league first" });
    const box = screen.getByText("The box");
    expect(box.compareDocumentPosition(sample)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it.each(PAGES)("says what signing in gets you on %s", async (page, heading, sentence) => {
    server(true, "open");
    const { container } = gate(page);
    expect(await screen.findByRole("heading", { name: heading })).toBeTruthy();
    if (sentence !== "") expect(screen.getByText(sentence)).toBeTruthy();
    await screen.findByRole("link", { name: "Sign in with Google" });
    // The key field is folded away, and nothing says who may join when anyone may.
    expect(container.querySelector("details.otd-key")?.hasAttribute("open")).toBe(false);
    expect(screen.queryByText(/invite/i)).toBeNull();
    expect(screen.queryByRole("tab")).toBeNull();
  });

  it.each([
    ["invite", "Handcuff is invite only for now."],
    ["full", "Handcuff is full for new people right now."],
  ])("says who may join when sign-up is %s", async (signup, words) => {
    server(true, signup);
    gate("league");
    await screen.findByText(words);
  });

  it("is the key field alone on a server without Google sign-in", async () => {
    server(false);
    gate("league");
    await screen.findByLabelText("Access key");
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
  });

  it("shows the title and a loading shape, not the card, until the server has said", () => {
    forgetAccountProbe();
    vi.stubGlobal("fetch", () => new Promise(() => undefined));
    const { container } = gate("league");
    expect(screen.getByRole("heading", { name: "League" })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("Loading");
    expect(container.querySelector(".ots-skel")).toBeTruthy();
    expect(container.querySelector(".ots-gate, .otd-setup, a.otd-google")).toBeNull();
  });

  it("doesn't hold back a page whose league is saved while the server hasn't said", async () => {
    const Page = (props: { readonly known: boolean }) => (
      <p>{useSignedOut("", false, props.known) ? "gate" : "page"}</p>
    );
    forgetAccountProbe();
    vi.stubGlobal("fetch", () => new Promise(() => undefined));
    render(<Page known={false} />);
    render(<Page known />);
    expect(screen.getAllByText(/gate|page/).map((p) => p.textContent)).toEqual(["gate", "page"]);
    cleanup();
    server(true);
    render(<Page known />);
    await screen.findByText("gate");
  });
});
