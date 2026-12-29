/** The sample league offered to someone without an account (#2642). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EverythingApp } from "../src/everything/EverythingApp";
import { MORE } from "../src/league/more-meta";
import { parseDeepLink } from "../src/league/deep-link";
import { sampleAddress, SAMPLE_PAGES, SAMPLE_TABS } from "../src/sample/pages";
import { forgetAccountProbe } from "../src/site/account-probe";
import { RETURN_KEY } from "../src/site/return-tab";
import { SignInPage, type GatedPage } from "../src/site/SignInGate";

const OFFER = { name: "See a sample league first" };

function server(signedIn: boolean | null): void {
  forgetAccountProbe();
  vi.stubGlobal("fetch", () =>
    signedIn === null
      ? new Promise(() => undefined)
      : Promise.resolve(
          new Response(JSON.stringify({ google: true, signedIn, email: null, signup: "open" })),
        ),
  );
}

const store = (kept: Record<string, string> = {}) => ({
  getItem: (key: string) => kept[key] ?? null,
  setItem: (key: string, value: string) => void (kept[key] = value),
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
  history.replaceState(null, "", "/");
});

const gate = (page: GatedPage = "league") =>
  render(<SignInPage page={page} wrongKey={false} onKey={() => undefined} />);

const offer = async () => (await screen.findByRole("link", OFFER)).getAttribute("href");

describe("the sign-in card", () => {
  it.each([
    ["", "/app/sample/"],
    ["#waivers", "/app/sample/#waivers"],
    ["#league-history", "/app/sample/#league-history"],
    ["#moves", "/app/sample/"],
  ])("from /app/league/%s links to %s", async (hash, address) => {
    server(false);
    history.replaceState(null, "", `/app/league/${hash}`);
    gate();
    expect(await offer()).toBe(address);
  });

  it("links to the tab the person will be brought back to", async () => {
    server(false);
    sessionStorage.setItem(RETURN_KEY, "trade");
    gate();
    expect(await offer()).toBe("/app/sample/#trade");
  });

  it("offers nothing on another page", async () => {
    server(false);
    gate("board");
    await screen.findByRole("link", { name: "Sign in with Google" });
    expect(screen.queryByRole("link", OFFER)).toBeNull();
  });

  it("offers nothing to someone whose sign-in ran out", async () => {
    localStorage.setItem("ontheclock.signed-in", "1");
    server(true);
    const first = gate();
    await screen.findByRole("link", OFFER);
    first.unmount();
    server(false);
    gate();
    await screen.findByText(/sign-in (ran out|has ended)|Sign in again/i);
    expect(screen.queryByRole("link", OFFER)).toBeNull();
  });
});

describe("what the sample has", () => {
  it("names tabs its own address opens", () => {
    for (const tab of SAMPLE_TABS) expect(parseDeepLink(`#${tab}`)?.tab).toBe(tab);
    for (const page of SAMPLE_PAGES)
      expect(SAMPLE_TABS, page).toContain(MORE[page as keyof typeof MORE].id);
    expect(sampleAddress(null)).toBe("/app/sample/");
  });
});

describe("Everything", () => {
  const show = (kept?: Record<string, string>) =>
    render(<EverythingApp storage={store(kept)} now={new Date("2026-10-08T12:00")} />);
  const marks = () => screen.queryAllByText("No account needed").length;
  const LOOK = { name: "Look around on a sample league.", hidden: true };

  it("marks the pages that need no account, signed out", async () => {
    server(false);
    show();
    const look = await screen.findAllByRole("link", LOOK);
    expect(look[0]?.getAttribute("href")).toBe("/app/sample/");
    expect(marks()).toBeGreaterThan(0);
    const marked = screen.getAllByText("No account needed");
    for (const mark of marked)
      expect(mark.closest("a")?.getAttribute("href")).not.toContain("/app/league/");
  });

  it.each([
    ["signed in", true],
    ["before the server has said", null],
  ])("says none of it %s", async (_when, signedIn) => {
    server(signedIn);
    show();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(marks()).toBe(0);
    expect(screen.queryByRole("link", LOOK)).toBeNull();
  });

  it("says none of it with an access key", async () => {
    server(false);
    show({ "ontheclock.dashboard.v1": JSON.stringify({ token: "made-up-key-0123456789" }) });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(marks()).toBe(0);
  });
});
