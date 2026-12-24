import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Front, FrontPage, signInWords } from "../src/dashboard/front/FrontPage";
import { SIGNED_IN_HINT, isStranger, noteSignedIn } from "../src/dashboard/front/stranger";
import { signupOf, type AccountProbe } from "../src/site/account-probe";

afterEach(cleanup);

class Store {
  readonly data = new Map<string, string>();
  fail = false;
  getItem(key: string): string | null {
    if (this.fail) throw new Error("storage is off");
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    if (this.fail) throw new Error("storage is full");
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

const probe = (
  signup: AccountProbe["signup"],
  extra: Partial<AccountProbe> = {},
): AccountProbe => ({
  google: true,
  signedIn: false,
  signup,
  ...extra,
});

function page(account: AccountProbe | null, phone = false, onKey = vi.fn()): void {
  render(<FrontPage account={account} phone={phone} picture="p.jpg" onKey={onKey} />);
}

describe("who is a stranger", () => {
  it("is anyone with nothing saved and no draft in the address", () => {
    expect(isStranger(new Store(), "")).toBe(true);
    expect(isStranger(new Store(), "?other=1")).toBe(true);
  });

  it("is not someone with a draft in the address, even a nonsense one", () => {
    expect(isStranger(new Store(), "?draft=123456789")).toBe(false);
    expect(isStranger(new Store(), "?draft=nonsense")).toBe(false);
    expect(isStranger(new Store(), "?draft=")).toBe(true);
  });

  it("is not someone with a key, a draft, a league or a sign-in seen here", () => {
    for (const key of [
      "ontheclock.dashboard.v1",
      "ontheclock.league.v1",
      "ontheclock.setup.v1",
      SIGNED_IN_HINT,
    ]) {
      const store = new Store();
      store.setItem(key, "{}");
      expect(isStranger(store, ""), key).toBe(false);
    }
  });

  it("counts a cleared value as nothing saved, and blocked storage as nothing saved", () => {
    const store = new Store();
    store.setItem("ontheclock.league.v1", "");
    expect(isStranger(store, "")).toBe(true);
    store.fail = true;
    expect(isStranger(store, "")).toBe(true);
  });

  it("remembers a sign-in and forgets it, and never throws", () => {
    const store = new Store();
    noteSignedIn(store, true);
    expect(isStranger(store, "")).toBe(false);
    noteSignedIn(store, false);
    expect(isStranger(store, "")).toBe(true);
    store.fail = true;
    expect(() => noteSignedIn(store, true)).not.toThrow();
  });
});

describe("the sign-up words", () => {
  it("read as invite only for anything the server does not say", () => {
    expect(signupOf(undefined)).toBe("invite");
    expect(signupOf("whatever")).toBe("invite");
    expect(signupOf("open")).toBe("open");
    expect(signupOf("full")).toBe("full");
  });

  it("differ for open, invite only and full", () => {
    const words = (["open", "invite", "full"] as const).map(signInWords);
    expect(new Set(words.map((w) => w.button)).size).toBe(3);
    expect(words[0]!.note).toContain("No invite needed");
    expect(words[1]!.note).toContain("Invite only");
    expect(words[2]!.note).toContain("full");
  });

  it("show on the page, with the button leading to Google sign-in and back", () => {
    page(probe("open"));
    const button = screen.getByRole("link", { name: "Sign in with Google" });
    expect(button.getAttribute("href")).toBe("/auth/google/start?next=%2Fapp%2F");
    cleanup();
    page(probe("invite"));
    expect(screen.getByRole("link", { name: /invite only/ })).toBeTruthy();
    cleanup();
    page(probe("full"));
    expect(screen.getByRole("link", { name: /full for new people/ })).toBeTruthy();
  });
});

describe("the front page", () => {
  it("says what it does, what it works with, and what it is not", () => {
    page(probe("open"));
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(
      "Built to help you win your league.",
    );
    expect(screen.getByText(/Live draft help is the specialty/)).toBeTruthy();
    expect(screen.getByText("Works with Sleeper and ESPN")).toBeTruthy();
    expect(screen.getByText(/never picks for you/)).toBeTruthy();
    expect(screen.getByText("It is free.")).toBeTruthy();
    expect(screen.getByText(/isn't made by Sleeper, ESPN or the NFL/)).toBeTruthy();
  });

  it("lists what it covers, drafts first as the specialty, and what it does not cover yet", () => {
    page(probe("open"));
    const list = screen.getByRole("region", { name: "An all-round helper: what it covers" });
    const titles = [...list.querySelectorAll("li strong")].map((e) => e.textContent);
    expect(titles).toEqual([
      "Live drafts",
      "Before the draft",
      "Lineups, every week",
      "Waivers and trades",
      "The whole season",
    ]);
    expect(list.textContent).toContain("our specialty");
    expect(list.textContent).toContain("Yahoo leagues");
    expect(list.textContent).toContain("defensive players (IDP)");
    expect(list.textContent).toContain("you make every move yourself");
  });

  it("shows one replay result with its small print beside it, and no guarantee or title claim", () => {
    page(probe("open"));
    const block = screen.getByRole("region", { name: "Results from past seasons" });
    expect(block.textContent).toContain("63% with Handcuff's picks, 53% with the manager's own");
    expect(block.textContent).toContain("Replays of 1,200 real Sleeper drafts");
    expect(block.textContent).toContain("against real Sleeper managers of any skill");
    expect(block.textContent).toContain("About 0.9 more points a week from your lineup.");
    expect(block.textContent).toContain("About half that with ESPN's lineup spots.");
    expect(block.textContent).toContain("no trades or waiver claims for either side");
    const text = document.body.textContent ?? "";
    // Never "proven", a guarantee, a ranking claim, a title number, or a user's own result.
    expect(text).not.toMatch(
      /proven|guarantee|number one|#1|champion|title|\bbest\b|you will win/i,
    );
    expect(text).not.toMatch(/our users|users (got|won|saw)/i);
  });

  it("links the extension, a practice draft after sign-in, guide, privacy, terms and contact", () => {
    page(probe("open"));
    expect(
      screen.getByRole("link", { name: /Get the Chrome extension/ }).getAttribute("href"),
    ).toBe("extension/");
    const practice = screen.getByRole("link", { name: /Try a practice draft/ });
    expect(practice.getAttribute("href")).toBe("/auth/google/start?next=%2Fapp%2Fpractice%2F");
    expect(practice.textContent).toContain("after you sign in");
    const nav = screen.getByRole("navigation", { name: "More about Handcuff" });
    const links = [...nav.querySelectorAll("a")].map((a) => [
      a.textContent,
      a.getAttribute("href"),
    ]);
    expect(links).toEqual([
      ["Guide", "guide/"],
      ["Privacy", "privacy/"],
      ["Terms", "terms/"],
      ["Contact", "privacy/#contact"],
    ]);
  });

  it("shows the phone note on a phone only", () => {
    page(probe("open"), true);
    expect(screen.getByText(/needs the Chrome extension on a computer once/)).toBeTruthy();
    expect(screen.getByText(/Sleeper draft works right here/)).toBeTruthy();
    cleanup();
    page(probe("open"), false);
    expect(screen.queryByText(/on a computer once/)).toBeNull();
  });

  it("keeps the access key folded away, and hands a key on", () => {
    const onKey = vi.fn();
    page(probe("open"), false, onKey);
    const details = screen.getByText("I have an access key").closest("details")!;
    expect(details.open).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Use this key", hidden: true }));
    expect(screen.getByRole("alert", { hidden: true }).textContent).toContain(
      "Paste your access key",
    );
    const field = screen.getByLabelText(/Access key/, { selector: "input" });
    fireEvent.input(field, { target: { value: "x".repeat(513) } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key", hidden: true }));
    expect(screen.getByRole("alert", { hidden: true }).textContent).toContain("too long");
    expect(onKey).not.toHaveBeenCalled();
    fireEvent.input(field, { target: { value: "  otc_abc  " } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key", hidden: true }));
    expect(onKey).toHaveBeenCalledWith("otc_abc");
  });

  it("opens the key box and drops the Google button where the server has no Google sign-in", () => {
    page(probe("invite", { google: false }));
    expect(screen.queryByRole("link", { name: /Sign in with Google/ })).toBeNull();
    expect(screen.getByText("I have an access key").closest("details")!.open).toBe(true);
    expect(screen.getByRole("link", { name: /Try a practice draft/ }).getAttribute("href")).toBe(
      "practice/",
    );
  });

  it("shows the sign-in button at once, before the server has answered", () => {
    page(null);
    expect(screen.getByRole("link", { name: /Sign in with Google/ })).toBeTruthy();
  });
});

describe("Front", () => {
  it("goes on to the draft page when the server says the browser is signed in", async () => {
    const onSignedIn = vi.fn();
    const ask = vi.fn(() => Promise.resolve(probe("open", { signedIn: true })));
    render(
      <Front picture="p.jpg" phone={false} probe={ask} onSignedIn={onSignedIn} onKey={vi.fn()} />,
    );
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledTimes(1));
  });

  it("stays on the front page for a stranger, with the server's wording", async () => {
    const onSignedIn = vi.fn();
    const ask = vi.fn(() => Promise.resolve(probe("full")));
    render(
      <Front picture="p.jpg" phone={false} probe={ask} onSignedIn={onSignedIn} onKey={vi.fn()} />,
    );
    await screen.findByRole("link", { name: /full for new people/ });
    expect(onSignedIn).not.toHaveBeenCalled();
  });

  it("stays on the front page when the server cannot say", async () => {
    const ask = vi.fn(() => Promise.resolve(null));
    const onSignedIn = vi.fn();
    render(
      <Front picture="p.jpg" phone={false} probe={ask} onSignedIn={onSignedIn} onKey={vi.fn()} />,
    );
    await waitFor(() => expect(ask).toHaveBeenCalled());
    expect(onSignedIn).not.toHaveBeenCalled();
    expect(screen.getByRole("link", { name: /Sign in with Google/ })).toBeTruthy();
  });
});
