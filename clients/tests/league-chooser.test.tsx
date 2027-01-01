import { addLeague, backable, openTab, startOn } from "./more-tabs";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { pageLinks } from "../src/league/deep-link";
import { LeagueApp } from "../src/league/LeagueApp";
import {
  loadChoice,
  loadUserLeagues,
  saveChoice,
  type LeagueFetch,
  SLEEPER_DOWN,
} from "../src/league/load";
import { browserTabHistory } from "../src/league/tab-history";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const ONE = "1180208371531350016";
const TWO = "1180208371531350017";
const LISTED = [
  { leagueId: ONE, name: "Office League", teams: 12, guillotine: false },
  { leagueId: TWO, name: "Chopped 🏈", teams: 18, guillotine: true },
];

class Store implements TextStore {
  readonly data = new Map<string, string>();
  constructor() {
    this.data.set("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  }
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const answer = (status: number, body: unknown = status < 400 ? {} : { detail: "no" }) => ({
  status,
  json: () => Promise.resolve(body),
});

/** A server with a user list and plain "nothing to show" for every other page. */
function server(listing: () => ReturnType<typeof answer> = () => answer(200, LISTED)) {
  const urls: string[] = [];
  const fetch: LeagueFetch = (url, init) => {
    urls.push(url);
    if (init.headers.Authorization !== `Bearer ${TOKEN}`) return Promise.resolve(answer(401));
    if (url.includes("/users/")) return Promise.resolve(listing());
    return Promise.resolve(answer(404));
  };
  return { urls, fetch };
}

let history = backable();

function view(store: Store, fetch: LeagueFetch, extra: Record<string, unknown> = {}) {
  history = backable();
  return render(
    <LeagueApp
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      now={() => 0}
      tabHistory={history}
      {...extra}
    />,
  );
}

/** A first search that finds two leagues or more opens "Your leagues": Back from it, and the
 * same search lists them to pick from. */
async function pickList() {
  await screen.findByRole("heading", { level: 1, name: "Your leagues" });
  await act(() => history.back("this-week"));
  fireEvent.click(await screen.findByRole("button", { name: "Find my leagues" }));
  return screen.findByRole("list", { name: "Your Sleeper leagues" });
}

async function findLeagues(user = "me") {
  fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: user } });
  fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
  return pickList();
}

describe("the paste box", () => {
  async function paste(text: string) {
    const { fetch } = server();
    view(new Store(), fetch);
    await findLeagues();
    fireEvent.input(screen.getByLabelText("Sleeper league link or number"), {
      target: { value: text },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this league" }));
  }

  it("says ESPN works through the extension, with the link", async () => {
    await paste("https://fantasy.espn.com/football/league?leagueId=1");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("ESPN works through our Chrome extension");
    expect(within(alert).getByRole("link", { name: "Get the extension" })).toBeTruthy();
  });

  it("says Yahoo isn't supported, and keeps the old words for anything else", async () => {
    await paste("https://football.fantasysports.yahoo.com/f1/1");
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Handcuff works with Sleeper and ESPN, not Yahoo.",
    );
    fireEvent.input(screen.getByLabelText("Sleeper league link or number"), {
      target: { value: "hmm" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this league" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Paste a Sleeper league link or its number.",
    );
  });
});

describe("a list the server cut at 50 leagues", () => {
  const many = (count: number) =>
    Array.from({ length: count }, (_, n) => ({
      leagueId: `11802083715313${String(50000 + n)}`,
      name: `League ${n + 1}`,
      teams: 12,
      guillotine: false,
    }));
  const LINE = "These are your first 50 leagues. For another one, use its league link below.";

  it("says so under the list, above the league link box", async () => {
    const { fetch } = server(() => answer(200, many(50)));
    view(new Store(), fetch);
    const list = await findLeagues();
    expect(within(list).getAllByRole("button")).toHaveLength(50);
    const line = screen.getByText(LINE);
    const box = screen.getByText("Use a league link instead");
    expect(list.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(line.compareDocumentPosition(box) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("says nothing for 49 leagues", async () => {
    const { fetch } = server(() => answer(200, many(49)));
    view(new Store(), fetch);
    const list = await findLeagues();
    expect(within(list).getAllByRole("button")).toHaveLength(49);
    expect(screen.queryByText(LINE)).toBeNull();
  });
});

describe("loadUserLeagues", () => {
  it("reads the list, asking with the key and an encoded username", async () => {
    const { urls, fetch } = server();
    const got = await loadUserLeagues(fetch, "https://x.test", TOKEN, " me_1 ");
    expect(got).toEqual({ kind: "ok", leagues: LISTED });
    expect(urls).toEqual(["https://x.test/api/v1/sleeper/users/me_1/leagues"]);
  });

  it.each([
    [404, "No Sleeper user by that name"],
    [503, SLEEPER_DOWN],
    [502, SLEEPER_DOWN],
    [429, "Too many tries"],
  ])("says what a %s means", async (status, text) => {
    const got = await loadUserLeagues(
      () => Promise.resolve(answer(status)),
      "https://x.test",
      TOKEN,
      "me",
    );
    expect(got.kind === "problem" && got.message).toContain(text);
  });

  it("asks for a key on 401, and refuses an odd list", async () => {
    const needs = await loadUserLeagues(
      () => Promise.resolve(answer(401)),
      "https://x.test",
      "",
      "me",
    );
    expect(needs.kind).toBe("needs-key");
    const odd = await loadUserLeagues(
      () => Promise.resolve(answer(200, [{ leagueId: "../x", name: "n" }])),
      "https://x.test",
      TOKEN,
      "me",
    );
    expect(odd.kind).toBe("problem");
  });
});

describe("a remembered league's name", () => {
  it("is optional: a choice saved before names still loads", () => {
    const store = new Store();
    store.setItem("ontheclock.league.v1", JSON.stringify({ leagueId: ONE, username: "me" }));
    expect(loadChoice(store)).toEqual({ leagueId: ONE, username: "me" });
  });

  it("is kept, cut to 100 characters, and dropped when not text", () => {
    const store = new Store();
    saveChoice(store, { leagueId: ONE, username: "me", name: "x".repeat(300) });
    expect(loadChoice(store)?.name).toBe("x".repeat(100));
    store.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: ONE, username: "me", name: 5 }),
    );
    expect(loadChoice(store)).toEqual({ leagueId: ONE, username: "me" });
  });
});

describe("choosing a league on the League page", () => {
  it("takes a username written with an @, and says an email is not one", async () => {
    const { fetch, urls } = server(() => answer(200, []));
    view(new Store(), fetch);
    const name = screen.getByLabelText("Your Sleeper username");
    const find = screen.getByRole("button", { name: "Find my leagues" });
    fireEvent.input(name, { target: { value: "me@example.com" } });
    fireEvent.click(find);
    expect((await screen.findByRole("alert")).textContent).toBe("That's an email, not a username.");
    expect(urls.some((url) => url.includes("/users/"))).toBe(false);
    fireEvent.input(name, { target: { value: "  @Me_User " } });
    fireEvent.click(find);
    await screen.findByText(/Me_User has no leagues/);
  });

  it("lists your leagues from your username and remembers the one you pick", async () => {
    const store = new Store();
    const { fetch } = server();
    view(store, fetch);
    const list = await findLeagues();
    expect(list.textContent).toContain("Office League");
    expect(list.textContent).toContain("12 teams");
    expect(list.textContent).toContain("18 teams · guillotine");
    fireEvent.click(screen.getByRole("button", { name: /Chopped/ }));
    expect(loadChoice(store)).toEqual({ leagueId: TWO, username: "me", name: "Chopped 🏈" });
    // The name is on top of every tab now.
    expect(screen.getByText("Chopped 🏈")).toBeTruthy();
    expect(screen.getByText("Sleeper · me")).toBeTruthy();
    await openTab("Rivalries");
    expect(screen.getByText("Chopped 🏈")).toBeTruthy();
  });

  it("says when the username has no leagues or does not exist", async () => {
    const store = new Store();
    const quiet = server(() => answer(200, []));
    view(store, quiet.fetch, { now: () => new Date("2027-10-15T12:00:00").getTime() });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    expect(
      await screen.findByText(/me has no leagues for this season yet. Try a practice draft/),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Go to Practice" }).getAttribute("href")).toBe(
      "/app/practice/",
    );
    expect(screen.queryByRole("link", { name: /early Board/ })).toBeNull();
    cleanup();
    const nobody = server(() => answer(404));
    view(new Store(), nobody.fetch);
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "zz" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    expect((await screen.findByRole("alert")).textContent).toContain("No Sleeper user");
  });

  it("says in spring that a league appears once it is renewed, with the early tiers", async () => {
    const quiet = server(() => answer(200, []));
    const { container } = view(new Store(), quiet.fetch, {
      now: () => new Date("2027-05-15T12:00:00").getTime(),
    });
    const name = screen.getByLabelText("Your Sleeper username");
    const find = screen.getByRole("button", { name: "Find my leagues" });
    // Markup is never a username: nothing is asked, and nothing of it is drawn.
    fireEvent.input(name, { target: { value: "<img src=x>" } });
    fireEvent.click(find);
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Sleeper usernames have no spaces.",
    );
    expect(container.querySelector("img")).toBeNull();
    expect(quiet.urls.some((url) => url.includes("/users/"))).toBe(false);
    fireEvent.input(name, { target: { value: "Me_User" } });
    fireEvent.click(find);
    await screen.findByText(
      /Me_User has no leagues for this season yet. A league shows up here once its commissioner renews it on Sleeper./,
    );
    screen.getByRole("link", { name: "Go to Practice" });
    expect(screen.getByRole("link", { name: /early Board/ }).getAttribute("href")).toBe(
      "/app/board/",
    );
  });

  it("still lets you paste a link when the list cannot be read", async () => {
    const store = new Store();
    const { fetch } = server(() => answer(503));
    view(store, fetch);
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Paste your league's link");
    fireEvent.input(screen.getByLabelText("Sleeper league link or number"), {
      target: { value: `https://sleeper.com/leagues/${ONE}/team` },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this league" }));
    expect(loadChoice(store)).toEqual({ leagueId: ONE, username: "me" });
  });

  it("switches league from the bar, and the other league's tabs read the new one", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: ONE, username: "me", name: "Office League" });
    const { urls, fetch } = server();
    view(store, fetch, { tabHistory: startOn("waivers") });
    await waitFor(() => expect(urls.some((u) => u.includes(`/leagues/${ONE}/waivers`))).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    await screen.findByRole("list", { name: "Your leagues" });
    fireEvent.click(screen.getByRole("button", { name: /Chopped/ }));
    await waitFor(() => expect(urls.some((u) => u.includes(`/leagues/${TWO}/waivers`))).toBe(true));
    // The chooser closed, and focus follows the page that reads the new league (#1204):
    // its loading line, then its heading, or its error. Never the page body.
    expect(screen.queryByLabelText("Your Sleeper username")).toBeNull();
    await waitFor(() =>
      expect(
        document.activeElement?.matches("[data-loading], [data-page-heading], [role='alert']"),
      ).toBe(true),
    );
  });

  it("the phone's league button says which league it is, then what it does", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: ONE, username: "me", name: "Office League" });
    view(store, server().fetch);
    await screen.findByRole("button", { name: "Office League. Choose another league" });
  });

  it("fills in the name of a league saved without one", async () => {
    const store = new Store();
    saveChoice(store, { leagueId: ONE, username: "me" });
    view(store, server().fetch);
    expect(screen.getByText("Your Sleeper league")).toBeTruthy();
    expect(await screen.findByText("Office League")).toBeTruthy();
    expect(loadChoice(store)?.name).toBe("Office League");
  });

  it("shows names as text, whatever they hold, and keeps long ones inside the page", async () => {
    const nasty = "<img src=x onerror=alert(1)>" + "w".repeat(70);
    const store = new Store();
    const { fetch } = server(() => answer(200, [{ ...LISTED[0], name: nasty }, LISTED[1]]));
    const { container } = view(store, fetch);
    await findLeagues();
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByRole("button", { name: new RegExp("<img src=x") }).textContent).toContain(
      nasty,
    );
    fireEvent.click(screen.getByRole("button", { name: new RegExp("<img src=x") }));
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getAllByText(nasty).length).toBeGreaterThan(0);
  });

  it("asks for the key inside a tab that needs it, not on another tab", async () => {
    const store = new Store();
    store.data.delete("ontheclock.dashboard.v1");
    saveChoice(store, { leagueId: ONE, username: "me", name: "Office League" });
    const { fetch } = server();
    view(store, fetch);
    await openTab("Rivalries");
    const field = await screen.findByLabelText("Access key");
    expect(screen.queryByText(/on the Waivers tab/)).toBeNull();
    fireEvent.input(field, { target: { value: TOKEN } });
    fireEvent.submit(field.closest("form")!);
    await waitFor(() => expect(screen.queryByLabelText("Access key")).toBeNull());
    expect(JSON.parse(store.getItem("ontheclock.dashboard.v1") ?? "{}")).toMatchObject({
      token: TOKEN,
    });
  });
});

/** A page with a history stack like a browser's. */
function fakePage() {
  const entries: { state: unknown }[] = [{ state: null }];
  let at = 0;
  const popstate = new Set<(event: { state: unknown }) => void>();
  const hashchange = new Set<() => void>();
  const location = {
    hash: "",
    href: "https://s/app/league/",
    pathname: "/app/league/",
    search: "",
  };
  const page = {
    location,
    history: {
      get state() {
        return entries[at]?.state ?? null;
      },
      pushState(state: unknown, _unused?: string) {
        entries.splice(at + 1, entries.length, { state });
        at += 1;
      },
      replaceState(state: unknown, _unused: string, url?: string | null) {
        entries[at] = { state };
        if (typeof url === "string")
          location.hash = url.includes("#") ? url.slice(url.indexOf("#")) : "";
      },
    },
    addEventListener(type: string, f: (event: { state: unknown }) => void) {
      if (type === "popstate") popstate.add(f);
      else hashchange.add(f as () => void);
    },
    removeEventListener(type: string, f: (event: { state: unknown }) => void) {
      if (type === "popstate") popstate.delete(f);
      else hashchange.delete(f as () => void);
    },
  };
  const back = (): void => {
    at -= 1;
    for (const f of popstate) f({ state: entries[at]?.state ?? null });
  };
  return { page, back, location, entries, hashchange, depth: () => entries.length };
}

describe("review fixes", () => {
  const named = (): Store => {
    const store = new Store();
    saveChoice(store, { leagueId: ONE, username: "me", name: "Office League" });
    return store;
  };
  const deferred = <T,>() => {
    let resolve!: (value: T) => void;
    const promise = new Promise<T>((r) => (resolve = r));
    return { promise, resolve };
  };

  it("Switch league shows your leagues at once, the one in use marked", async () => {
    const { urls, fetch } = server();
    view(named(), fetch);
    fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    const list = await screen.findByRole("list", { name: "Your leagues" });
    expect(urls.filter((u) => u.includes("/users/me/leagues")).length).toBeGreaterThan(0);
    const marked = (label: RegExp): string | null =>
      within(list).getByRole("button", { name: label }).getAttribute("aria-pressed");
    expect(marked(/Office League/)).toBe("true");
    expect(marked(/Chopped/)).toBe("false");
  });

  it("an alert for the same league keeps its name; for another, names the new one", async () => {
    const fake = fakePage();
    fake.location.hash = `#waivers/sleeper/${ONE}/me`;
    const store = named();
    const { urls, fetch } = server();
    view(store, fetch, {
      tabHistory: browserTabHistory(fake.page),
      links: pageLinks(fake.page, undefined),
    });
    expect(loadChoice(store)?.name).toBe("Office League");
    expect(screen.getByText("Office League")).toBeTruthy();
    // The same league again reads it again (the panel is shown anew).
    const before = urls.filter((u) => u.includes(`/leagues/${ONE}/waivers`)).length;
    fake.location.hash = `#waivers/sleeper/${ONE}/me`;
    for (const f of fake.hashchange) f();
    await waitFor(() =>
      expect(urls.filter((u) => u.includes(`/leagues/${ONE}/waivers`)).length).toBeGreaterThan(
        before,
      ),
    );
    // Another league: the bar never names the old one above the new league's advice.
    fake.location.hash = `#waivers/sleeper/${TWO}/me`;
    for (const f of fake.hashchange) f();
    await waitFor(() => expect(screen.queryByText("Office League")).toBeNull());
    expect(await screen.findByText("Chopped 🏈")).toBeTruthy();
    // (The draft gate reads the league's state first, so the advice follows a moment later.)
    await waitFor(() => expect(urls.some((u) => u.includes(`/leagues/${TWO}/waivers`))).toBe(true));
  });

  it("goes on with the search once a key is typed into the chooser", async () => {
    const store = new Store();
    store.data.delete("ontheclock.dashboard.v1");
    const { fetch } = server();
    view(store, fetch);
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    const field = await screen.findByLabelText("Access key");
    fireEvent.input(field, { target: { value: TOKEN } });
    fireEvent.submit(field.closest("form")!);
    expect(await pickList()).toBeTruthy();
  });

  it("offers a signed-out search its league on the front page, without an account", async () => {
    const store = new Store();
    store.data.delete("ontheclock.dashboard.v1");
    view(store, server().fetch);
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me_1" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    await screen.findByLabelText("Access key");
    const link = screen.getByRole("link", { name: "See your league without one" });
    expect(link.getAttribute("href")).toBe("/app/#peek=me_1");
  });

  it("makes no such offer to someone with a key that was refused", async () => {
    const store = new Store();
    store.data.set("ontheclock.dashboard.v1", JSON.stringify({ token: "otc_some_other_key" }));
    view(store, server().fetch);
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me_1" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    await screen.findByLabelText("Access key");
    expect(screen.queryByRole("link", { name: "See your league without one" })).toBeNull();
  });

  it("shows the list of the username last searched, not a slower earlier answer", async () => {
    const slow = deferred<ReturnType<typeof answer>>();
    let calls = 0;
    const fetch: LeagueFetch = (url) => {
      if (!url.includes("/users/")) return Promise.resolve(answer(404));
      calls += 1;
      if (url.includes("/users/first/")) return slow.promise;
      return Promise.resolve(answer(200, [{ ...LISTED[1], name: "Second user's league" }]));
    };
    view(new Store(), fetch);
    const user = screen.getByLabelText("Your Sleeper username");
    fireEvent.input(user, { target: { value: "first" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    fireEvent.input(user, { target: { value: "second" } });
    fireEvent.submit(user.closest("form")!); // Enter works while the button is busy
    await screen.findByText("Second user's league");
    slow.resolve(answer(200, [{ ...LISTED[0], name: "First user's league" }]));
    await waitFor(() => expect(calls).toBe(2));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByText("First user's league")).toBeNull();
    expect(screen.getByText("Second user's league")).toBeTruthy();
  });

  it("a late name for a league no longer in use is not saved over the new one", async () => {
    const late = deferred<ReturnType<typeof answer>>();
    const store = new Store();
    saveChoice(store, { leagueId: ONE, username: "me" });
    let reads = 0;
    const fetch: LeagueFetch = (url) => {
      if (!url.includes("/users/")) return Promise.resolve(answer(404));
      reads += 1;
      return reads === 1 ? late.promise : Promise.resolve(answer(200, []));
    };
    view(store, fetch);
    // Switch to another league by pasting its link while the name is still being read.
    await addLeague();
    fireEvent.input(screen.getByLabelText("Sleeper league link or number"), {
      target: { value: TWO },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this league" }));
    expect(loadChoice(store)).toEqual({ leagueId: TWO, username: "me" });
    late.resolve(answer(200, LISTED));
    await new Promise((r) => setTimeout(r, 30));
    expect(loadChoice(store)?.leagueId).toBe(TWO);
    expect(loadChoice(store)?.name).not.toBe("Office League");
  });
});

describe("the open tab and the browser's Back button", () => {
  const remembered = (): Store => {
    const store = new Store();
    saveChoice(store, { leagueId: ONE, username: "me", name: "Office League" });
    return store;
  };
  const pressed = (name: string): boolean =>
    screen.getByRole("button", { name }).getAttribute("aria-pressed") === "true";

  it("adds a history entry per tab, Back goes back a tab, a reload stays on the tab", async () => {
    const fake = fakePage();
    const { fetch } = server();
    const tabHistory = browserTabHistory(fake.page);
    const first = view(remembered(), fetch, { tabHistory });
    expect(pressed("This week")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Waivers" }));
    fireEvent.click(screen.getByRole("button", { name: "Waivers" })); // same tab: no entry
    expect(fake.depth()).toBe(2);
    await openTab("Rivalries"); // the More list is one entry, the page under it another
    expect(fake.depth()).toBe(4);
    expect(pressed("More")).toBe(true);
    fake.back();
    return waitFor(() => screen.getByRole("heading", { name: "More" })).then(() => {
      fake.back();
      return waitFor(() => expect(pressed("Waivers")).toBe(true)).then(() => {
        first.unmount();
        // A reload: a new page in the same browser tab, same history.
        view(remembered(), fetch, { tabHistory: browserTabHistory(fake.page) });
        expect(pressed("Waivers")).toBe(true);
        fake.back();
        return waitFor(() => expect(pressed("This week")).toBe(true));
      });
    });
  });

  it("opens the first tab on a fresh visit, whatever tab was open elsewhere", () => {
    const fake = fakePage();
    view(remembered(), server().fetch, { tabHistory: browserTabHistory(fake.page) });
    expect(pressed("This week")).toBe(true);
  });

  it("opens an alert's tab and league, and takes them out of the address bar", async () => {
    const fake = fakePage();
    fake.location.hash = `#lineup/sleeper/${TWO}/other_user`;
    const store = new Store();
    const { fetch } = server();
    view(store, fetch, {
      tabHistory: browserTabHistory(fake.page),
      links: pageLinks(fake.page, undefined),
    });
    await waitFor(() => expect(pressed("Lineup")).toBe(true));
    expect(loadChoice(store)).toMatchObject({ leagueId: TWO, username: "other_user" });
    expect(fake.location.hash).toBe(""); // taken out of the address
    // ...yet the tab survives a reload.
    cleanup();
    view(store, fetch, { tabHistory: browserTabHistory(fake.page) });
    expect(pressed("Lineup")).toBe(true);
  });

  it("does nothing special where there is no history", () => {
    view(remembered(), server().fetch);
    fireEvent.click(screen.getByRole("button", { name: "Lineup" }));
    expect(pressed("Lineup")).toBe(true);
    vi.restoreAllMocks();
  });
});

describe("browserTabHistory", () => {
  it("holds only its own state, and ignores anything else", () => {
    const fake = fakePage();
    const history = browserTabHistory(fake.page);
    expect(history.current()).toBeNull();
    history.replace("lineup");
    expect(history.current()).toBe("lineup");
    fake.page.history.pushState({ other: 1 }, "");
    expect(history.current()).toBeNull();
    const seen: (string | null)[] = [];
    const stop = history.listen((tab) => seen.push(tab));
    fake.back();
    stop();
    fake.page.history.pushState({}, "");
    fake.back();
    expect(seen).toEqual(["lineup"]);
  });
});

describe("last season, before a new one is renewed (#1489)", () => {
  const OLD = { ...LISTED[0]!, name: "Old League", season: "2026", lastSeason: true };
  const march = () => Date.parse("2027-03-10T12:00:00Z");

  function search(rows: unknown[]) {
    const { fetch, urls } = server(() => answer(200, rows));
    view(new Store(), fetch, { now: march });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    return urls;
  }

  it("asks for it, lists it when nothing is renewed, and waits to be picked", async () => {
    const urls = search([OLD]);
    const list = await screen.findByRole("list", { name: "Last season's Sleeper leagues" });
    expect(screen.getByText("Not renewed for 2027 yet. Here is last season.")).toBeTruthy();
    expect(within(list).getByRole("button", { name: /Old League/ })).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Your Sleeper leagues" })).toBeNull();
    expect(urls.some((url) => url.endsWith("/users/me/leagues?last=true"))).toBe(true);
  });

  it("puts a renewed league first, with last season's under its own heading", async () => {
    const renewed = { ...LISTED[1]!, season: "2027" };
    // With a finished one beside it: one alone would open by itself, and two being played
    // would open "Your leagues".
    const over = { ...renewed, leagueId: "1180208371531350018", name: "Over", status: "complete" };
    search([renewed, over, OLD]);
    const now = await screen.findByRole("list", { name: "Your Sleeper leagues" });
    const last = screen.getByRole("list", { name: "Last season's Sleeper leagues" });
    expect(screen.getByRole("heading", { name: "Last season" })).toBeTruthy();
    expect(now.compareDocumentPosition(last) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("opens the only league of this season, whatever was left of last season", async () => {
    const store = new Store();
    const { fetch } = server(() => answer(200, [{ ...LISTED[0]!, season: "2027" }, OLD]));
    view(store, fetch, { now: march });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    await waitFor(() => expect(loadChoice(store)?.leagueId).toBe(LISTED[0]!.leagueId));
  });

  it.each([
    ["2027-03-10", "123456", "seasonId=2026"],
    ["2027-03-10", null, "pick last season"],
    ["2027-01-10", "123456", null],
    ["2027-10-10", "123456", null],
  ])("on %s with league %s, ESPN's way to last season is %s", async (day, league, found) => {
    const store = new Store();
    if (league !== null) store.data.set("ontheclock.league.espn.v1", league);
    const { fetch } = server();
    const empty: LeagueFetch = (url, init) =>
      url.endsWith("/espn/leagues") ? Promise.resolve(answer(200, [])) : fetch(url, init);
    view(store, empty, { now: () => Date.parse(`${day}T12:00:00Z`) });
    fireEvent.click(screen.getByRole("button", { name: /^ESPN/ }));
    // A league used before is opened at once: the list is then under "Switch league".
    if (league !== null) fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
    await screen.findByRole("button", { name: /Look again/ });
    const link = screen.queryByRole("link", { name: "Open last season's league on ESPN" });
    if (found?.startsWith("seasonId")) expect(link?.getAttribute("href")).toContain(found);
    else expect(link).toBeNull();
    expect(screen.queryByText(/pick last season/) !== null).toBe(found === "pick last season");
  });
});

describe("a new person once the season is over (#1709)", () => {
  const done = { ...LISTED[0]!, status: "complete", season: "2026", lastSeason: false };
  const OVER = "The 2026 season is over.";
  const at = (day: string) => () => Date.parse(`${day}T18:00:00Z`);

  it.each([
    ["all finished", "2027-01-13", [done], true],
    [
      "one finished, one still playing",
      "2027-01-13",
      [done, { ...LISTED[1]!, status: "in_season" }],
      false,
    ],
    ["last season's, after Sleeper moved on", "2027-03-10", [{ ...done, lastSeason: true }], false],
  ])("says so above the list only when every league is: %s", async (_name, day, rows, said) => {
    const { fetch } = server(() => answer(200, rows));
    view(new Store(), fetch, { now: at(day) });
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: "me" } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
    await screen.findAllByRole("button", { name: /Office League/ });
    expect(screen.queryByText(OVER) !== null).toBe(said);
  });

  it.each([
    ["2027-01-13", true, true],
    ["2027-03-10", true, false],
    ["2027-08-20", false, false],
    ["2027-10-10", false, false],
  ])("on %s: what works now %s, no hurry on ESPN %s", async (day, between, noHurry) => {
    const { fetch } = server();
    const empty: LeagueFetch = (url, init) =>
      url.endsWith("/espn/leagues") ? Promise.resolve(answer(200, [])) : fetch(url, init);
    view(new Store(), empty, { now: at(day) });
    expect(screen.queryByText("Right now") !== null).toBe(between);
    fireEvent.click(screen.getByRole("button", { name: /^ESPN/ }));
    await screen.findByRole("button", { name: /Look again/ });
    expect(screen.queryByText(/so there is no hurry/) !== null).toBe(noHurry);
  });
});
