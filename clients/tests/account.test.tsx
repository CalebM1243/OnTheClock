/** The account page (`/app/account/`): what is kept, and deleting it. */
import { startHref } from "../src/site/account-probe";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { usedText } from "../src/account/SignedIn";
import { AccountApp } from "../src/account/AccountApp";
import {
  ACCOUNT_PATH,
  ALERTS_PATH,
  splitKept,
  confirms,
  dayText,
  deleteAccount,
  deleteImport,
  IMPORTS_PATH,
  loadAccount,
  loadData,
  loadImports,
  DATA_FILE,
  DATA_PATH,
  signOutOne,
  signOutOthers,
  SIGN_OUT_OTHERS_PATH,
  looksLikeAccountData,
  type AccountFetch,
} from "../src/account/load";
import type { AccountDataOut, DeletedOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { forgetAccountProbe } from "../src/site/account-probe";
import { NEEDS_HTTPS } from "../src/stats/load";

/** The server's `GET /auth/me`: whether it offers Google. */
function stubGoogle(google: boolean, signedIn = false): void {
  forgetAccountProbe();
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      new Response(JSON.stringify({ google, signedIn, email: null }), { status: 200 }),
    ),
  );
}

beforeEach(() => stubGoogle(true));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});

const KEY = "ontheclock.dashboard.v1";
const TOKEN = "otc_account-token-0123456789";
const BASE = "https://x.test";

const DATA: AccountDataOut = {
  name: "jake",
  signIn: "google",
  email: "jake@example.com",
  createdAt: "2026-12-01T10:00:00Z",
  lastSeenAt: "2026-12-14T22:00:00Z",
  sessions: [
    {
      id: 7,
      current: true,
      lastUsedAt: "2026-12-14T22:00:00Z",
      kind: "web",
      createdAt: "2026-12-14T22:00:00Z",
      expiresAt: "2027-01-13T22:00:00Z",
    },
    {
      id: 9,
      current: false,
      lastUsedAt: "2026-12-12T08:00:00Z",
      kind: "extension",
      createdAt: "2026-12-10T22:00:00Z",
      expiresAt: "2027-01-09T22:00:00Z",
    },
  ],
  kept: [{ what: "ESPN leagues read for waiver advice", count: 2 }],
};

const DELETED: DeletedOut = {
  sessionsEnded: 2,
  inviteRemoved: true,
  removed: [{ what: "ESPN leagues read for waiver advice", count: 2 }],
};

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

type Call = Parameters<AccountFetch>[1] & { url: string };

/** A server that knows `TOKEN`'s account; `onDelete` answers the delete. */
function server(
  onDelete: (body: unknown) => { status: number; body: unknown } = () => ({
    status: 200,
    body: DELETED,
  }),
) {
  const calls: Call[] = [];
  let deleted = false;
  const fetch: AccountFetch = (url, init) => {
    calls.push({ url, ...init });
    if (init.headers.Authorization !== `Bearer ${TOKEN}` || deleted)
      return Promise.resolve(answer(401, { detail: "Missing or wrong API key." }));
    if (init.method === "DELETE") {
      const result = onDelete(JSON.parse(init.body ?? "null"));
      deleted = result.status === 200;
      return Promise.resolve(answer(result.status, result.body));
    }
    if (url.includes(IMPORTS_PATH)) return Promise.resolve(answer(200, []));
    if (url.includes(ALERTS_PATH))
      return Promise.resolve(answer(200, { available: true, devices: 1 }));
    return Promise.resolve(answer(200, DATA));
  };
  return { calls, fetch };
}

describe("loading the account", () => {
  it("sends the key, the cookie (same origin only) and reads what is kept", async () => {
    const { calls, fetch } = server();
    const loaded = await loadAccount(fetch, BASE, TOKEN);
    expect(loaded).toEqual({ kind: "ok", data: DATA });
    expect(calls[0]?.url).toBe(`${BASE}${ACCOUNT_PATH}`);
    expect(calls[0]?.method).toBe("GET");
    expect(calls[0]?.credentials).toBe("same-origin");
    expect(calls[0]?.headers.Authorization).toBe(`Bearer ${TOKEN}`);
  });

  it("sends no key header without a key (a signed-in browser's cookie is enough)", async () => {
    const { calls, fetch } = server();
    expect(await loadAccount(fetch, BASE, "")).toEqual({ kind: "needs-key", wrongKey: false });
    expect(calls[0]?.headers.Authorization).toBeUndefined();
  });

  it("says a key was wrong", async () => {
    const { fetch } = server();
    expect(await loadAccount(fetch, BASE, "otc_wrong")).toEqual({
      kind: "needs-key",
      wrongKey: true,
    });
  });

  it("never sends the key over plain http to another computer", async () => {
    const { calls, fetch } = server();
    const loaded = await loadAccount(fetch, "http://ontheclock.example", TOKEN);
    expect(calls[0]?.headers.Authorization).toBeUndefined();
    expect(loaded).toEqual({ kind: "problem", message: NEEDS_HTTPS });
  });

  it.each([
    [409, { kind: "no-account" }],
    [429, { kind: "problem", message: "Too many tries. Wait a minute, then try again." }],
    [
      500,
      {
        kind: "problem",
        message: "Something went wrong on our side. Try again in a minute. (500)",
      },
    ],
  ])("reads a %i", async (status, expected) => {
    const loaded = await loadAccount(() => Promise.resolve(answer(status, null)), BASE, TOKEN);
    expect(loaded).toEqual(expected);
  });

  it("refuses an answer that isn't an account", async () => {
    for (const body of ["<html>", { ...DATA, signIn: "magic" }, { ...DATA, kept: [{}] }, null]) {
      const loaded = await loadAccount(() => Promise.resolve(answer(200, body)), BASE, TOKEN);
      expect(loaded.kind).toBe("problem");
    }
    expect(looksLikeAccountData(DATA)).toBe(true);
  });

  it("never throws: a failed network or an unreadable body", async () => {
    expect((await loadAccount(() => Promise.reject(new Error("down")), BASE, "")).kind).toBe(
      "problem",
    );
    const broken = () => Promise.resolve({ status: 500, json: () => Promise.reject(new Error()) });
    expect(await loadAccount(broken, BASE, "")).toEqual({
      kind: "problem",
      message: "Something went wrong on our side. Try again in a minute. (500)",
    });
  });

  it("gives up after its timeout", async () => {
    vi.useFakeTimers();
    try {
      const fetch: AccountFetch = (_url, init) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(new Error("aborted")));
        });
      const pending = loadAccount(fetch, BASE, "", 50);
      await vi.advanceTimersByTimeAsync(60);
      expect((await pending).kind).toBe("problem");
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("deleting the account", () => {
  it("sends DELETE with the typed name as JSON", async () => {
    const { calls, fetch } = server();
    const result = await deleteAccount(fetch, BASE, TOKEN, "jake");
    expect(result).toEqual({ kind: "deleted", result: DELETED });
    const call = calls[0];
    expect(call?.method).toBe("DELETE");
    expect(call?.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(call?.body ?? "")).toEqual({ confirm: "jake" });
    expect(call?.credentials).toBe("same-origin");
  });

  it("shows the server's own words for a refusal it explains", async () => {
    const { fetch } = server(() => ({
      status: 503,
      body: { detail: "Some of your data couldn't be deleted just now, so your account was kept." },
    }));
    const result = await deleteAccount(fetch, BASE, TOKEN, "jake");
    expect(result.kind === "problem" && result.message).toContain("your account was kept");
  });

  it("doesn't show a long or odd detail", async () => {
    for (const body of [{ detail: "x".repeat(301) }, { detail: 5 }, "<html>"]) {
      const result = await deleteAccount(
        () => Promise.resolve(answer(422, body)),
        BASE,
        TOKEN,
        "jake",
      );
      expect(result).toEqual({
        kind: "problem",
        message: "Something went wrong on our side. Try again in a minute. (422)",
      });
    }
  });

  it("reads a cross-site refusal as a reload", async () => {
    const result = await deleteAccount(() => Promise.resolve(answer(403)), BASE, TOKEN, "jake");
    expect(result.kind === "problem" && result.message).toContain("Reload");
  });
});

describe("the small helpers", () => {
  it("confirms the name as the server does: case and outer spaces don't matter", () => {
    expect(confirms(" Jake ", "jake")).toBe(true);
    expect(confirms("jak", "jake")).toBe(false);
    expect(confirms("", "jake")).toBe(false);
  });

  it("writes days the same on every machine", () => {
    expect(dayText("2026-12-01T23:59:00Z")).toBe("Dec 1, 2026");
    expect(dayText("nonsense")).toBe("unknown");
  });
});

describe("the page", () => {
  function withKey(): Store {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: TOKEN }));
    return store;
  }

  function remembered(store: Store): string {
    return (JSON.parse(store.getItem(KEY) || "{}") as { token?: string }).token ?? "";
  }

  it("asks a signed-out person to sign in with Google or a key, then shows the account", async () => {
    history.replaceState(null, "", "/app/account/");
    const store = new Store();
    const { fetch } = server();
    render(<AccountApp serverUrl={BASE} storage={store} fetch={fetch} />);
    const google = await screen.findByRole("link", { name: "Sign in with Google" });
    expect(google.getAttribute("href")).toBe(startHref("/app/account/"));
    expect(startHref("/app/account/")).toBe("/auth/google/start?next=%2Fapp%2Faccount%2F");
    fireEvent.input(screen.getByLabelText("Access key"), {
      target: { value: ` ${TOKEN} ` },
    });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await screen.findByText("jake@example.com");
    expect(remembered(store)).toBe(TOKEN);
    expect(screen.getByText("Google")).toBeTruthy();
    expect(screen.getByText("Dec 1, 2026")).toBeTruthy();
    expect(screen.getByText("This browser")).toBeTruthy();
    expect(screen.getByText("Chrome extension")).toBeTruthy();
    expect(screen.getByRole("link", { name: "connected apps page" }).getAttribute("href")).toBe(
      "/oauth/connections",
    );
    expect(screen.getByText("ESPN leagues read for waiver advice")).toBeTruthy();
  });

  it("shows no Google button where the server doesn't offer it (and the key form still works)", async () => {
    stubGoogle(false);
    render(<AccountApp serverUrl={BASE} storage={new Store()} fetch={server().fetch} />);
    await screen.findByLabelText("Access key");
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
  });

  it("deletes only once the name is typed, then forgets the key", async () => {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: TOKEN, draftId: null, slots: {} }));
    const seen: unknown[] = [];
    const { calls, fetch } = server((body) => {
      seen.push(body);
      return { status: 200, body: DELETED };
    });
    render(<AccountApp serverUrl={BASE} storage={store} fetch={fetch} />);
    const button = await screen.findByRole("button", { name: "Delete my account and data" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    const field = screen.getByLabelText(/Type your account name, jake, to confirm/);
    fireEvent.input(field, { target: { value: "jak" } });
    fireEvent.submit(button.closest("form") as HTMLFormElement);
    expect(calls.filter((call) => call.method === "DELETE")).toHaveLength(0);
    fireEvent.input(field, { target: { value: "Jake" } });
    expect((button as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(button);
    await screen.findByRole("heading", { name: "Your account is deleted" });
    expect(seen).toEqual([{ confirm: "Jake" }]);
    expect(screen.getByText("2 signed-in browsers and extensions were signed out.")).toBeTruthy();
    expect(screen.getByText("Your email is off the invite list.")).toBeTruthy();
    expect(remembered(store)).toBe("");
    // It doesn't go back to the server to load an account that is gone.
    expect(
      calls.filter((call) => call.method === "GET" && call.url.endsWith(ACCOUNT_PATH)),
    ).toHaveLength(1);
  });

  it("keeps the account on screen and says why when the delete fails", async () => {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: TOKEN, draftId: null, slots: {} }));
    const { fetch } = server(() => ({
      status: 503,
      body: { detail: "Some of your data couldn't be deleted just now, so your account was kept." },
    }));
    render(<AccountApp serverUrl={BASE} storage={store} fetch={fetch} />);
    fireEvent.input(await screen.findByLabelText(/to confirm/), { target: { value: "jake" } });
    fireEvent.click(screen.getByRole("button", { name: "Delete my account and data" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("your account was kept");
    expect(remembered(store)).toBe(TOKEN);
    expect(screen.getByRole("button", { name: "Delete my account and data" })).toBeTruthy();
  });

  it("explains that the shared key has no account", async () => {
    const fetch: AccountFetch = () => Promise.resolve(answer(409, { detail: "x" }));
    render(<AccountApp serverUrl={BASE} storage={withKey()} fetch={fetch} />);
    await screen.findByRole("heading", { name: "No account here" });
    expect(screen.queryByRole("button", { name: /Delete/ })).toBeNull();
  });

  it("offers to try again when the server can't be reached", async () => {
    let up = false;
    const fetch: AccountFetch = () =>
      up ? Promise.resolve(answer(200, DATA)) : Promise.reject(new Error("down"));
    render(<AccountApp serverUrl={BASE} storage={withKey()} fetch={fetch} />);
    await screen.findByRole("alert");
    up = true;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.getByText("jake@example.com")).toBeTruthy());
  });

  it("links the privacy policy and the terms", async () => {
    render(<AccountApp serverUrl={BASE} storage={withKey()} fetch={server().fetch} />);
    const links = await screen.findAllByRole("link", { name: "Privacy" });
    expect(links[0]?.getAttribute("href")).toBe("/app/privacy/");
    expect(screen.getByRole("link", { name: "Terms" }).getAttribute("href")).toBe("/app/terms/");
  });
});

describe("shared league drafts", () => {
  const LEAGUE = {
    league: "0123456789abcdef",
    platform: "espn",
    seasons: ["2026", "2025"],
    addedAt: "2026-12-22T10:00:00Z",
  };

  function sharing(onDelete = 204) {
    const calls: Call[] = [];
    const fetch: AccountFetch = (url, init) => {
      calls.push({ url, ...init });
      if (init.method === "DELETE") return Promise.resolve(answer(onDelete, { detail: "Busy." }));
      return Promise.resolve(answer(200, url.includes(IMPORTS_PATH) ? [LEAGUE] : DATA));
    };
    return { calls, fetch };
  }

  function show(fetch: AccountFetch) {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: TOKEN }));
    render(<AccountApp serverUrl={BASE} storage={store} fetch={fetch} />);
  }

  it("lists them and deletes one", async () => {
    const { calls, fetch } = sharing();
    show(fetch);
    await screen.findByText(/An ESPN league: 2026, 2025/);
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await screen.findByText(/None. To share/);
    const gone = calls.find((c) => c.method === "DELETE");
    expect(gone?.url).toBe(`${BASE}${IMPORTS_PATH}/${LEAGUE.league}`);
  });

  it("keeps the row and says why when it can't delete", async () => {
    show(sharing(503).fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Busy.");
    expect(screen.getByText(/An ESPN league/)).toBeTruthy();
  });

  it("reads only well-formed answers, and takes 404 on delete as already gone", async () => {
    const bad = await loadImports(() => Promise.resolve(answer(200, [{}])), BASE, TOKEN);
    expect(bad.kind).toBe("problem");
    const off = await loadImports(
      () => Promise.resolve(answer(503, { detail: "Off." })),
      BASE,
      TOKEN,
    );
    expect(off).toEqual({ kind: "problem", message: "Off." });
    const gone = await deleteImport(() => Promise.resolve(answer(404)), BASE, TOKEN, LEAGUE.league);
    expect(gone).toEqual({ kind: "deleted" });
  });
});

describe("the page's cards", () => {
  const keyed = (): Store => {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: TOKEN, draftId: null, slots: {} }));
    store.setItem("ontheclock.setup.v1", "{}");
    return store;
  };

  it("starts with Your account: email, how you sign in, since when, and Sign out", async () => {
    render(<AccountApp serverUrl={BASE} storage={keyed()} fetch={server().fetch} />);
    const first = (await screen.findByRole("heading", { name: "Your account" })).closest("section");
    expect(first?.textContent).toContain("jake@example.com");
    expect(first?.textContent).toContain("Google");
    expect(first?.textContent).toContain("Dec 1, 2026");
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    // It is the first card on the page.
    expect(document.querySelector(".ots-page section h2")?.textContent).toBe("Your account");
  });

  it("says what is on the devices: browsers, phone alerts and the extension", async () => {
    render(<AccountApp serverUrl={BASE} storage={keyed()} fetch={server().fetch} />);
    const card = (await screen.findByRole("heading", { name: "On your devices" })).closest(
      "section",
    );
    await waitFor(() => expect(card?.textContent).toContain("on for 1 phone"));
    expect(card?.textContent).toContain("Chrome extension");
    expect(screen.getByRole("link", { name: "Get the Chrome extension" })).toBeTruthy();
    expect(screen.getByRole("link", { name: /^Choose what you get/ }).getAttribute("href")).toBe(
      "#alerts",
    );
    expect(card?.querySelector('a[href="/app/guide/#add-to-phone"]')?.textContent).toBe(
      "Put it on your phone",
    );
    expect(card?.textContent).toContain("signing out in Safari also signs out");
  });

  it("signs out: the key and saved league are forgotten and the sign-in form comes back", async () => {
    const store = keyed();
    const { fetch } = server();
    const posts: string[] = [];
    vi.stubGlobal("fetch", (url: string, init?: { method?: string }) => {
      if (init?.method === "POST") posts.push(url);
      return Promise.resolve(
        new Response(JSON.stringify({ google: true, signedIn: false }), { status: 200 }),
      );
    });
    render(<AccountApp serverUrl={BASE} storage={store} fetch={fetch} />);
    const button = await screen.findByRole("button", { name: "Sign out" });
    button.focus();
    fireEvent.click(button);
    await screen.findByLabelText("Access key");
    // The button is gone, so the keyboard goes on from the sign-in page's heading.
    await waitFor(() => expect(document.activeElement?.tagName).toBe("H1"));
    expect(posts).toEqual(["/auth/signout"]);
    expect(store.getItem(KEY) ?? "").toBe("");
    expect(store.getItem("ontheclock.setup.v1") ?? "").toBe("");
    expect(screen.getByText("You're signed out.")).toBeTruthy();
  });

  it("doesn't say signed out when the server never heard it", async () => {
    const store = keyed();
    const { fetch } = server();
    vi.stubGlobal("fetch", (url: string) =>
      url === "/auth/signout"
        ? Promise.reject(new TypeError("offline"))
        : Promise.resolve(new Response(JSON.stringify({ google: true, signedIn: false }))),
    );
    render(<AccountApp serverUrl={BASE} storage={store} fetch={fetch} />);
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    expect((await screen.findByRole("alert")).textContent).toContain("still signed in");
    expect(screen.queryByText("You're signed out.")).toBeNull();
    expect(store.getItem(KEY) ?? "").toBe("");
  });

  it("leaves the same storage as the Draft page's sign-out (one shared function)", async () => {
    const { signOutHere } = await import("../src/site/sign-out");
    const a = keyed();
    const b = keyed();
    await signOutHere(
      a,
      () => Promise.resolve(),
      () => Promise.resolve(),
    );
    await signOutHere(
      b,
      () => Promise.reject(new Error("offline")),
      () => Promise.reject(new Error("x")),
    );
    expect([...a.data]).toEqual([...b.data]);
    expect(a.getItem(KEY) ?? "").toBe("");
  });

  it("splits what is kept into places with something, a failed count, and empty ones", () => {
    const split = splitKept([
      { what: "notes", count: 3 },
      { what: "leagues", count: 0 },
      { what: "broken", count: -1 },
    ]);
    expect(split.shown.map((k) => k.what)).toEqual(["notes", "broken"]);
    expect(split.empty.map((k) => k.what)).toEqual(["leagues"]);
  });

  it("keeps the details closed, shows only what is not 0, and the rest one tap further", async () => {
    const data: AccountDataOut = {
      ...DATA,
      kept: [
        { what: "Notes", count: 3 },
        { what: "Gone", count: 0 },
        { what: "Failed", count: -1 },
        { what: "Empty too", count: 0 },
      ],
    };
    const fetch: AccountFetch = (url, init) =>
      Promise.resolve(
        url.includes(IMPORTS_PATH)
          ? answer(200, [])
          : url.includes(ALERTS_PATH)
            ? answer(200, { available: false, devices: 0 })
            : init.method === "GET"
              ? answer(200, data)
              : answer(500),
      );
    render(<AccountApp serverUrl={BASE} storage={keyed()} fetch={fetch} />);
    await screen.findByText(
      "Besides your account, we keep 1 kind of thing about you. We couldn't check all of them just now.",
    );
    const outer = document.querySelector<HTMLDetailsElement>(".ota-fold");
    expect(outer?.open).toBe(false);
    const inner = outer?.querySelector<HTMLDetailsElement>("details");
    expect(inner?.open).toBe(false);
    expect(inner?.textContent).toContain(
      "2 more kinds of things we could keep, and don't have from you",
    );
    // Shown outside the inner fold: the count and the failed one.
    const shown = [...(outer?.querySelectorAll(":scope > dl dt") ?? [])].map((d) => d.textContent);
    expect(shown).toEqual(["Notes", "Failed"]);
    expect(outer?.textContent).toContain("couldn't be counted just now");
    await waitFor(() => expect(document.body.textContent).toContain("not available here"));
  });

  it("says plainly when nothing is kept", async () => {
    const fetch: AccountFetch = (url) =>
      Promise.resolve(
        url.includes(IMPORTS_PATH)
          ? answer(200, [])
          : url.includes(ALERTS_PATH)
            ? answer(200, { available: true, devices: 0 })
            : answer(200, { ...DATA, kept: [{ what: "Notes", count: 0 }] }),
      );
    render(<AccountApp serverUrl={BASE} storage={keyed()} fetch={fetch} />);
    await screen.findByText("We keep nothing about you beyond this account.");
    expect(screen.getByText("1 kind of thing we could keep, and don't have from you")).toBeTruthy();
  });

  it("tells an access-key account that signing out forgets the key on this device", async () => {
    const fetch: AccountFetch = (url) =>
      Promise.resolve(
        url.includes(IMPORTS_PATH)
          ? answer(200, [])
          : url.includes(ALERTS_PATH)
            ? answer(200, { available: true, devices: 0 })
            : answer(200, { ...DATA, signIn: "key", email: null }),
      );
    render(<AccountApp serverUrl={BASE} storage={keyed()} fetch={fetch} />);
    await screen.findByText("Signing out also forgets your access key on this device.");
    expect(screen.getByText("an access key")).toBeTruthy();
  });
});

describe("Sign out everywhere else", () => {
  const keyed = (): Store => {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: TOKEN, draftId: null, slots: {} }));
    return store;
  };
  const withOthers = (reply: { status: number; body: unknown }) => {
    const base = server();
    const posts: string[] = [];
    const fetch: AccountFetch = (url, init) => {
      if (init.method === "POST") {
        posts.push(url);
        return Promise.resolve(answer(reply.status, reply.body));
      }
      // A Google sign-in: the browser's cookie answers, with no key in the request.
      const signedIn = { Authorization: `Bearer ${TOKEN}`, ...init.headers };
      return base.fetch(url, { ...init, headers: signedIn });
    };
    stubGoogle(true, true);
    return { fetch, posts };
  };

  it("reads the server's counts", async () => {
    const { fetch, posts } = withOthers({
      status: 200,
      body: { sessionsEnded: 2, phonesRemoved: 1 },
    });
    expect(await signOutOthers(fetch, BASE, TOKEN)).toEqual({
      kind: "done",
      sessionsEnded: 2,
      phonesRemoved: 1,
    });
    expect(posts).toEqual([`${BASE}${SIGN_OUT_OTHERS_PATH}`]);
    expect(
      await signOutOthers(withOthers({ status: 200, body: {} }).fetch, BASE, TOKEN),
    ).toMatchObject({ kind: "problem" });
    expect(
      await signOutOthers(withOthers({ status: 401, body: {} }).fetch, BASE, TOKEN),
    ).toMatchObject({ kind: "needs-key" });
  });

  it("says what was done and that this browser stays signed in", async () => {
    const { fetch } = withOthers({ status: 200, body: { sessionsEnded: 1, phonesRemoved: 2 } });
    render(<AccountApp serverUrl={BASE} storage={new Store()} fetch={fetch} />);
    fireEvent.click(await screen.findByRole("button", { name: "Sign out everywhere else" }));
    const note = await screen.findByRole("status");
    expect(note.textContent).toBe(
      "Signed out 1 other browser or extension and stopped alerts on 2 phones. This browser stays signed in.",
    );
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    expect(screen.queryByText("Chrome extension")).toBeNull();
    expect(screen.getByText("This browser")).toBeTruthy();
  });

  it("lists each sign-in and ends one after asking once", async () => {
    const { fetch, posts } = withOthers({ status: 204, body: null });
    render(<AccountApp serverUrl={BASE} storage={new Store()} fetch={fetch} />);
    const name = "Chrome extension, since Dec 10, 2026";
    const out = await screen.findByRole("button", { name: `Sign out ${name}` });
    expect(screen.queryByRole("button", { name: /Sign out This browser/ })).toBeNull();
    fireEvent.click(out);
    expect(posts).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Keep" }));
    fireEvent.click(screen.getByRole("button", { name: `Sign out ${name}` }));
    fireEvent.click(screen.getByRole("button", { name: `Yes, sign out ${name}` }));
    const note = await screen.findByRole("status");
    expect(note.textContent).toContain("Alerts belong to phones");
    expect(posts).toEqual([`${BASE}/auth/signout-one`]);
    expect(screen.queryByText("Chrome extension")).toBeNull();
    expect(document.activeElement).toBe(note);
  });

  it("says what a sign-in's end got back", async () => {
    const end = (status: number, body: unknown) =>
      signOutOne(withOthers({ status, body }).fetch, BASE, TOKEN, 9);
    expect(await end(204, null)).toEqual({ kind: "done" });
    expect(await end(404, { detail: "That sign-in has already ended." })).toEqual({ kind: "gone" });
    expect(await end(401, {})).toMatchObject({ kind: "needs-key" });
    expect(await end(429, {})).toMatchObject({ kind: "problem" });
  });

  it("says the day it was last used", () => {
    const now = Date.parse("2026-12-15T12:00:00Z");
    expect(usedText("2026-12-15T01:00:00Z", now)).toBe("today");
    expect(usedText("2026-12-14T23:00:00Z", now)).toBe("yesterday");
    expect(usedText("2026-12-10T23:00:00Z", now)).toBe("Dec 10, 2026");
  });

  it("isn't offered to someone who came in with an access key", async () => {
    const { fetch } = withOthers({ status: 200, body: {} });
    render(<AccountApp serverUrl={BASE} storage={keyed()} fetch={fetch} />);
    await screen.findByRole("button", { name: "Sign out" });
    expect(screen.queryByRole("button", { name: "Sign out everywhere else" })).toBeNull();
  });

  it("shows the server's words when it fails, and keeps connected apps separate", async () => {
    const { fetch } = withOthers({ status: 503, body: { detail: "Try again in a moment." } });
    render(<AccountApp serverUrl={BASE} storage={new Store()} fetch={fetch} />);
    fireEvent.click(await screen.findByRole("button", { name: "Sign out everywhere else" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Try again in a moment.");
    expect(screen.getByRole("link", { name: "connected apps page" }).getAttribute("href")).toBe(
      "/oauth/connections",
    );
    expect(document.body.textContent).toContain("Access keys and connected apps are separate");
  });
});

describe("downloading your data", () => {
  const FILE = { account: { name: "jake" }, kept: [] };

  function downloads(dataAnswer: () => ReturnType<typeof answer>) {
    const { calls, fetch: rest } = server();
    const fetch: AccountFetch = (url, init) =>
      url.endsWith(DATA_PATH) ? Promise.resolve(dataAnswer()) : rest(url, init);
    return { calls, fetch };
  }

  async function press(fetch: AccountFetch, name = "Download my data") {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: TOKEN }));
    render(<AccountApp serverUrl={BASE} storage={store} fetch={fetch} />);
    fireEvent.click(await screen.findByRole("button", { name }));
  }

  afterEach(() => {
    vi.restoreAllMocks();
    Reflect.deleteProperty(navigator, "share");
    Reflect.deleteProperty(navigator, "canShare");
  });

  it("saves the answer as one readable file", async () => {
    const saved: string[] = [];
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      saved.push(this.download);
    });
    await press(downloads(() => answer(200, FILE)).fetch);
    await screen.findByText(`Saved as ${DATA_FILE}.`);
    expect(saved).toEqual([DATA_FILE]);
    const result = await loadData(downloads(() => answer(200, FILE)).fetch, BASE, TOKEN);
    expect(result.kind === "ok" && JSON.parse(result.text)).toEqual(FILE);
  });

  it("opens the share sheet on a second tap where there is one", async () => {
    const share = vi.fn(() => Promise.resolve());
    Object.defineProperty(navigator, "share", { value: share, configurable: true });
    Object.defineProperty(navigator, "canShare", { value: () => true, configurable: true });
    await press(downloads(() => answer(200, FILE)).fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Save the file" }));
    expect(share).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Your file is ready.")).toBeTruthy();
  });

  it.each([
    [429, {}, "Too many"],
    [200, { detail: "not a file" }, ""],
    [401, {}, "no longer signed in"],
  ])("says when it could not (%i)", async (status, body, words) => {
    await press(downloads(() => answer(status, body)).fetch);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(words);
    expect(screen.queryByRole("button", { name: "Save the file" })).toBeNull();
  });
});
