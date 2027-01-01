import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  FREE_TOOLS,
  Front,
  FRONT_CSS,
  FrontPage,
  signInWords,
} from "../src/dashboard/front/FrontPage";
import { BRAND_CSS } from "../src/site/Brand";
import { SIGNED_IN_HINT, isStranger, noteSignedIn } from "../src/dashboard/front/stranger";
import { signupOf, type AccountProbe } from "../src/site/account-probe";
import { SITE_ACCOUNT, SITE_ALL, SITE_FOOTER, SITE_PAGES } from "../src/ui/SiteNav";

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
  frontResults: false,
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
    // Back from a sign-in that began with a pasted league.
    expect(isStranger(new Store(), "?paste=1180208371531350016")).toBe(false);
  });

  it("is not someone with a key, a draft, a league or a sign-in seen here", () => {
    for (const key of [
      "ontheclock.dashboard.v1",
      "ontheclock.league.v1",
      "ontheclock.league.espn.v1",
      "ontheclock.league.yahoo.v1",
      SIGNED_IN_HINT,
    ]) {
      const store = new Store();
      store.setItem(key, "{}");
      expect(isStranger(store, ""), key).toBe(false);
    }
  });

  it("is still someone who only tried things without an account", () => {
    for (const key of [
      "ontheclock.league.sleeperUser",
      "ontheclock.league.platform.v1",
      "ontheclock.host.v1",
      "ontheclock.setup.v1",
      "ontheclock.keepers.sleeperUser.v1",
    ]) {
      const store = new Store();
      store.setItem(key, "x");
      expect(isStranger(store, ""), key).toBe(true);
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
    // A sign-in that ran out is not a stranger's browser: the page says it ended.
    noteSignedIn(store, false);
    expect(isStranger(store, "")).toBe(false);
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
    expect(new Set(words.map((w) => w.note)).size).toBe(3);
    expect(words[0]!.note).toContain("No invite needed");
    expect(words[1]!.note).toContain("invite only");
    expect(words[2]!.note).toContain("full");
  });

  it("show on the page, with the button leading to Google sign-in and back", () => {
    page(probe("open"));
    // The button shows at the top and again after the features.
    const buttons = screen.getAllByRole("link", { name: "Sign in with Google" });
    expect(buttons).toHaveLength(2);
    const button = buttons[0]!;
    expect(button.getAttribute("href")).toBe("/auth/google/start?next=%2Fapp%2Fleague%2F");
    cleanup();
    page(probe("invite"));
    expect(document.body.textContent).toMatch(/invite only/i);
    expect(screen.getAllByRole("link", { name: "Sign in with Google" })).toHaveLength(2);
    cleanup();
    page(probe("full"));
    expect(document.body.textContent).toMatch(/full for new people/i);
    expect(screen.getAllByRole("link", { name: "Sign in with Google" })).toHaveLength(2);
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
    expect(screen.getByText(/isn't made by Sleeper, ESPN or the NFL/)).toBeTruthy();
  });

  it("lists what it covers, drafts first as the specialty, and what it does not cover yet", () => {
    page(probe("open"));
    const list = screen.getByRole("region", { name: "Help all season, not just on draft night" });
    const titles = [...list.querySelectorAll("li strong")].map((e) => e.textContent);
    expect(titles).toEqual([
      "Live drafts",
      "Before the draft",
      "Waivers and trades",
      "The whole season",
      "Guillotine leagues and dynasty",
    ]);
    // Three things shown with a picture of the app's own page, each in both looks.
    const shown = [...list.querySelectorAll("li.otf-show h3")].map((e) => e.textContent);
    expect(shown).toEqual([
      "Your week at a glance",
      "Will you make the playoffs?",
      "Your lineup, player by player",
      "The week in one card",
      "Every NFL game",
      "Any player, one tap away",
    ]);
    const pictures = [...list.querySelectorAll("li.otf-show img")];
    expect(pictures.map((img) => img.getAttribute("src"))).toEqual(
      ["week", "chances", "lineup", "recap", "game", "player"].flatMap((id) => [
        `front-${id}-dark.jpg`,
        `front-${id}-light.jpg`,
      ]),
    );
    for (const img of pictures) {
      expect(img.getAttribute("loading")).toBe("lazy");
      expect(["366", "390"]).toContain(img.getAttribute("width"));
      expect(Number(img.getAttribute("height"))).toBeGreaterThan(100);
      expect((img.getAttribute("alt") ?? "").length).toBeGreaterThan(30);
    }
    expect(list.textContent).toContain("Yahoo leagues");
    expect(list.textContent).toContain("defensive players (IDP)");
    expect(list.textContent).toContain("you make every move yourself");
  });

  it("leads with the championship number, then playoffs, with the replay qualifier and a link to how it was tested", () => {
    page(probe("open", { frontResults: true }));
    const block = screen.getByRole("region", { name: "Results from past seasons" });
    expect(block.querySelector(".otf-huge")?.textContent).toBe("69%");
    expect(block.textContent).toContain("more championships");
    expect(block.textContent).toContain("Won the title 14.3% of the time, vs 8.5%");
    expect(block.textContent).toContain("More trips to the playoffs");
    expect(block.querySelector(".otf-big-yes")?.textContent).toBe("63%");
    expect(block.textContent).toContain("with Handcuff's picks");
    expect(block.textContent).toContain("53%");
    expect(block.textContent).toContain("with the manager's own");
    expect(block.textContent).toContain(
      "In replays of 1,200 real drafts, before any trades or pickups.",
    );
    expect(screen.getByRole("link", { name: "How we tested" }).getAttribute("href")).toBe(
      "stats/#how-we-tested",
    );
    // The long small print lives on the Stats page, not here.
    expect(block.textContent).not.toContain("no trades or waiver claims");
  });

  it("links the pages that need no account, and the results only where they are open", () => {
    page(probe("invite"));
    const tools = () => screen.getByRole("region", { name: "Free, no account needed" });
    const linked = () => [...tools().querySelectorAll("a")].map((a) => a.getAttribute("href"));
    const always = ["host/", "draft-order/", "team-names/", "guillotine/", "handcuffs/"];
    expect(linked()).toEqual(always);
    cleanup();
    page(probe("invite", { statsPublic: true }));
    expect(linked()).toEqual([...always, "strategies/", "stats/"]);
    // Each is a real page of the site, with its own words for a link to it.
    for (const tool of FREE_TOOLS) {
      const facts = readFileSync(`src/dashboard/${tool.href}page.json`, "utf8");
      expect(JSON.parse(facts)).toHaveProperty("description");
    }
  });

  it("shows no results block unless the server says so, and is still a full page", () => {
    page(probe("open"));
    expect(screen.queryByRole("region", { name: "Results from past seasons" })).toBeNull();
    expect(screen.queryByText(/more championships|trips to the playoffs/i)).toBeNull();
    expect(screen.queryByRole("link", { name: "How we tested" })).toBeNull();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/help you win/);
    expect(
      screen.getByRole("region", { name: "Help all season, not just on draft night" }),
    ).toBeTruthy();
    cleanup();
    page(null);
    expect(screen.queryByRole("region", { name: "Results from past seasons" })).toBeNull();
  });

  it("puts the lineup number on the Lineups card and describes guillotine leagues within the wording", () => {
    page(probe("open"));
    const cards = screen.getByRole("region", { name: "Help all season, not just on draft night" });
    expect(cards.textContent).toContain("About 3 more points a week than managers' own lineups.");
    expect(cards.textContent).toContain("On past Sleeper leagues, checking before every kickoff.");
    expect(cards.textContent).toContain("Guillotine leagues");
    expect(cards.textContent).toContain("Your chance of surviving the week");
    expect(cards.textContent).toContain(
      "Bid advice only in ESPN leagues that bid with waiver money (FAAB).",
    );
  });

  it("never says proven, guaranteed, a ranking, twice as many titles, or what users got", () => {
    page(probe("open"));
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/proven|guarantee|number one|#1|\bbest\b|you will win|twice as many/i);
    expect(text).not.toMatch(/our users|users (got|won|saw)|trained on/i);
  });

  it("links the extension, a practice draft after sign-in, guide, privacy, terms and contact", () => {
    page(probe("open"));
    expect(
      screen.getByRole("link", { name: /Get the Chrome extension/ }).getAttribute("href"),
    ).toBe("extension/");
    const practice = screen.getByRole("link", { name: /Try a practice draft/ });
    expect(practice.getAttribute("href")).toBe("/auth/google/start?next=%2Fapp%2Fpractice%2F");
    expect(practice.textContent).toContain("after you sign in");
    const foot = screen.getByRole("contentinfo", { name: "More Handcuff pages" });
    const links = [...foot.querySelectorAll("a")];
    expect(links.map((a) => a.textContent)).toEqual(SITE_FOOTER.map((item) => item.label));
    expect(links.at(-1)?.getAttribute("href")).toBe("/app/problem/?from=front");
  });

  it("shows the phone note on a phone only", () => {
    page(probe("open"), true);
    const note = screen.getByText(/on a computer once/);
    expect(note.textContent).toContain("needs the Chrome extension on a computer once");
    // The one way to the extension there: no large button for what a phone can't install.
    const ways = screen.getAllByRole("link", { name: /Chrome extension/ });
    expect(ways.map((a) => [a.getAttribute("href"), note.contains(a)])).toEqual([
      ["extension/", true],
    ]);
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

  it("says nothing about invites until the server has answered, and fills the same two lines after", () => {
    expect(signInWords(null)).toEqual({ note: "", underFree: "" });
    page(null);
    expect(document.body.textContent).not.toMatch(/invite/i);
    // The mark's colors are in the page's rules, not only in its attributes, so a page drawn
    // at build time (which keeps only the variables the rules read) paints it right.
    expect(FRONT_CSS).toContain(BRAND_CSS);
    for (const post of ["starter", "backup"])
      expect(FRONT_CSS).toContain(`{ fill: var(--ot-mark-${post}); }`);
    cleanup();
    page(probe("open"));
    expect(document.body.textContent).toContain("No invite needed.");
  });

  it("answers three worries: what it costs, a lost connection, and many leagues", () => {
    page(probe("open"));
    // Once, right under the first sign-in button, and no longer in the small print.
    const free = screen.getByText("Free. No ads, no betting offers, no card.");
    expect(free.previousElementSibling?.textContent).toBe("Sign in with Google");
    expect(document.querySelector(".otf-foot")?.textContent).not.toMatch(/free/i);
    const card = (title: string, selector = "li strong"): string =>
      screen.getByText(title, { selector }).closest("li")?.textContent ?? "";
    expect(card("Live drafts")).toContain("If the connection drops, it reconnects by itself");
    // Going on by hand is only for some drafts, so the guide explains it, not this page.
    expect(card("Live drafts")).not.toMatch(/by hand/);
    expect(card("Your lineup, player by player", "li h3")).toContain(
      "A phone alert before kickoff, only when something needs a change. One switch covers up to ten leagues.",
    );
  });

  it("says free once at the top whoever may sign up, and without Google sign-in", () => {
    for (const account of [
      probe("open"),
      probe("invite"),
      probe("full"),
      probe("invite", { google: false }),
    ]) {
      page(account);
      const intro = document.querySelector(".otf-intro")?.textContent ?? "";
      expect(intro.match(/free/gi)).toHaveLength(1);
      expect(intro).toContain("No ads, no betting offers, no card.");
      cleanup();
    }
    page(probe("invite"));
    expect(document.querySelector(".otf-intro")?.textContent).toContain(
      "Use the Google account you were invited with.",
    );
  });

  it("without Google, says it is invite only and its access key link opens the box and focuses the field", () => {
    page(probe("invite", { google: false }));
    expect(document.body.textContent).not.toContain("isn't offered");
    expect(document.body.textContent).toContain("Handcuff is invite only for now.");
    const box = screen.getByText("I have an access key").closest("details")!;
    box.open = false;
    box.scrollIntoView = vi.fn();
    fireEvent.click(screen.getAllByRole("link", { name: "Use an access key" })[0]!);
    expect(box.open).toBe(true);
    expect(box.scrollIntoView).toHaveBeenCalled();
    expect(document.activeElement).toBe(box.querySelector("input"));
  });

  it("shows the sign-in button at once, before the server has answered", () => {
    page(null);
    expect(screen.getAllByRole("link", { name: /Sign in with Google/ }).length).toBeGreaterThan(0);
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
    await screen.findAllByText(/full for new people/i);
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
    expect(screen.getAllByRole("link", { name: /Sign in with Google/ }).length).toBeGreaterThan(0);
  });
});

describe("the menu on the front page", () => {
  it("is at the top with the same links as every page's menu", () => {
    page(probe("open"));
    const menu = screen.getByRole("navigation", { name: "Handcuff pages" });
    const links = [...menu.querySelectorAll("a")].map((a) => [
      a.getAttribute("href"),
      a.textContent,
    ]);
    const theirs = [...SITE_PAGES, SITE_ALL, SITE_ACCOUNT].map((p) => [p.href, p.label]);
    expect(links).toEqual(theirs);
  });
});

describe("trying a draft without an account", () => {
  const account = {
    google: true,
    signedIn: false,
    signup: "invite" as const,
    frontResults: false,
  };

  it("comes first, sign-in second, when the server offers it", () => {
    page({ ...account, tryDraft: true });
    const [intro] = document.querySelectorAll(".otf-intro");
    // Below the box for a Sleeper name, which has a way in of its own for ESPN.
    const links = [...(intro?.querySelectorAll("a") ?? [])].filter((a) => !a.closest(".otf-peek"));
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "try/",
      "/auth/google/start?next=%2Fapp%2Fleague%2F",
    ]);
    expect(links[0]?.textContent).toBe("Try a draft nowNo account, about a minute");
    expect(links.map((a) => a.className)).toEqual(["otf-primary", "otd-google"]);
  });

  it("is not there otherwise", () => {
    page(account);
    expect(document.querySelector('a[href="try/"]')).toBeNull();
  });
});

describe("grading a finished draft", () => {
  it("is offered only where the server does it", () => {
    page(probe("open"));
    expect(screen.queryByRole("link", { name: /Grade a finished draft/ })).toBeNull();
    cleanup();
    page(probe("open", { gradeDraft: true }));
    const link = screen.getByRole("link", { name: /Grade a finished draft/ });
    expect(link.getAttribute("href")).toBe("grade/");
  });
});
