/** Sign in with Google on every page that asks for an access key (issue 951). */
import { signInHref } from "../src/dashboard/app";
import type { JSX } from "preact";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { AccountApp } from "../src/account/AccountApp";
import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import { savePlatform, type LeagueFetch } from "../src/league/load";
import { TABS } from "../src/league/tabs";
import {
  forgetAccountProbe,
  googleStartHref,
  linkTag,
  PROBE_TIMEOUT_MS,
  probeAccount,
} from "../src/site/account-probe";
import { KeyForm } from "../src/site/KeyForm";
import { KeepersApp } from "../src/keepers/KeepersApp";
import { ScoutingApp } from "../src/scouting/ScoutingApp";
import { LeagueBar } from "../src/site/LeagueBar";
import { loadSetup } from "../src/site/league-setup";
import { startOn } from "./more-tabs";
import { loadLeagueForm } from "../src/site/league-form-later";

// What "Change" opens is a script of its own: here before the page is drawn.
beforeAll(async () => void (await loadLeagueForm()));

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

type Me = () => Promise<Response>;
const json = (body: unknown, status = 200): Promise<Response> =>
  Promise.resolve(new Response(JSON.stringify(body), { status }));
const me =
  (google: boolean, signedIn = false): Me =>
  () =>
    json({ google, signedIn, email: null });

function serverSays(answer: Me) {
  const urls: string[] = [];
  vi.stubGlobal("fetch", (url: string) => {
    urls.push(url);
    return answer();
  });
  return urls;
}

beforeEach(() => {
  forgetAccountProbe();
  history.replaceState(null, "", "/app/board/");
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});

describe("the key form with Google sign-in on", () => {
  it("offers the button first, coming back to this page, with the key folded under it", async () => {
    serverSays(me(true));
    render(<KeyForm wrongKey={false} onKey={() => undefined} />);
    const link = await screen.findByRole("link", { name: "Sign in with Google" });
    expect(link.getAttribute("href")).toBe("/auth/google/start?next=%2Fapp%2Fboard%2F");
    expect(screen.getByText("Use an access key instead")).toBeTruthy();
    expect(screen.getByText(/Sign in with the Google account you were invited with/)).toBeTruthy();
  });

  it("passes the path only: no query and no hash", async () => {
    history.replaceState(null, "", "/app/league/?draft=1#lineup");
    serverSays(me(true));
    render(<KeyForm wrongKey={false} onKey={() => undefined} />);
    const link = await screen.findByRole("link", { name: "Sign in with Google" });
    expect(link.getAttribute("href")).toBe("/auth/google/start?next=%2Fapp%2Fleague%2F");
  });

  it("asks the server once per page load, however many forms show", async () => {
    const urls = serverSays(me(true));
    render(
      <>
        <KeyForm wrongKey={false} onKey={() => undefined} />
        <KeyForm wrongKey={false} onKey={() => undefined} />
      </>,
    );
    await screen.findAllByRole("link", { name: "Sign in with Google" });
    expect(urls).toEqual(["/auth/me"]);
  });

  it("still takes a key, folded under the button", async () => {
    serverSays(me(true));
    const onKey = vi.fn();
    render(<KeyForm wrongKey={false} onKey={onKey} />);
    await screen.findByRole("link", { name: "Sign in with Google" });
    fireEvent.input(screen.getByLabelText("Access key"), { target: { value: " otc_abc " } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    expect(onKey).toHaveBeenCalledWith("otc_abc");
  });

  it("after a wrong key keeps the message, opens the key field and keeps the button above", async () => {
    serverSays(me(true));
    const { container } = render(<KeyForm wrongKey onKey={() => undefined} />);
    const link = await screen.findByRole("link", { name: "Sign in with Google" });
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("That key didn't work");
    expect(container.querySelector("details")?.hasAttribute("open")).toBe(true);
    expect(link.compareDocumentPosition(alert) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("the key form with Google sign-in off, or no clear answer", () => {
  async function stillTheKeyForm(): Promise<void> {
    const onKey = vi.fn();
    render(<KeyForm wrongKey={false} onKey={onKey} />);
    expect(screen.getByText(/Enter your access key/)).toBeTruthy();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
    fireEvent.input(screen.getByLabelText("Access key"), { target: { value: "otc_x" } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    expect(onKey).toHaveBeenCalledWith("otc_x");
  }

  it("shows today's form when the server doesn't offer Google", async () => {
    serverSays(me(false));
    await stillTheKeyForm();
  });

  it("shows today's form when the server answers an error", async () => {
    serverSays(() => json({}, 500));
    await stillTheKeyForm();
  });

  it("shows today's form when the answer is nonsense", async () => {
    serverSays(() => Promise.resolve(new Response("<html>", { status: 200 })));
    await stillTheKeyForm();
    cleanup();
    forgetAccountProbe();
    serverSays(() => json("google"));
    await stillTheKeyForm();
  });

  it("shows today's form when the request fails", async () => {
    serverSays(() => Promise.reject(new Error("offline")));
    await stillTheKeyForm();
  });

  it("shows the key form at once and gives up on a server that never answers", async () => {
    vi.useFakeTimers();
    let aborted = false;
    vi.stubGlobal("fetch", (_url: string, init: RequestInit) => {
      init.signal?.addEventListener("abort", () => (aborted = true));
      return new Promise<Response>(() => undefined);
    });
    render(<KeyForm wrongKey={false} onKey={() => undefined} />);
    expect(screen.getByLabelText("Access key")).toBeTruthy();
    await vi.advanceTimersByTimeAsync(PROBE_TIMEOUT_MS + 10);
    expect(aborted).toBe(true);
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
    expect(screen.getByLabelText("Access key")).toBeTruthy();
  });

  it("waits 6 seconds, no more and no less", async () => {
    expect(PROBE_TIMEOUT_MS).toBe(6000);
    vi.useFakeTimers();
    let aborted = false;
    vi.stubGlobal("fetch", (_url: string, init: RequestInit) => {
      init.signal?.addEventListener("abort", () => (aborted = true));
      return new Promise<Response>(() => undefined);
    });
    void probeAccount();
    await vi.advanceTimersByTimeAsync(5900);
    expect(aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(200);
    expect(aborted).toBe(true);
  });

  it("asks again after a failure, so a brief outage doesn't hide the button for good", async () => {
    serverSays(() => json({}, 503));
    expect(await probeAccount()).toBeNull();
    serverSays(me(true));
    expect(await probeAccount()).toEqual({
      google: true,
      signedIn: false,
      signup: "invite",
      frontResults: false,
    });
  });
});

describe("googleStartHref", () => {
  it.each([
    ["/app/board/", "%2Fapp%2Fboard%2F"],
    ["/app/league/?x=1", "%2Fapp%2F"],
    ["/elsewhere/", "%2Fapp%2F"],
    ["//evil.test/app/", "%2Fapp%2F"],
    ["/app/../x", "%2Fapp%2F"],
  ])("sends %s to %s", (path, next) => {
    expect(googleStartHref(path)).toBe(`/auth/google/start?next=${next}`);
  });
});

describe("the League page, set to ESPN, signed out", () => {
  const tabs = TABS.map((tab) => [tab.label, tab.id] as const);

  function signedOutLeague(tabId: string, status: number) {
    const store = new Store();
    savePlatform(store, "espn");
    const fetch: LeagueFetch = () =>
      Promise.resolve({ status, json: () => Promise.resolve({ detail: "x" }) });
    return render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => 0}
        tabHistory={startOn(tabId)}
      />,
    );
  }

  it("covers every tab the page has", () => {
    expect(tabs.length).toBeGreaterThanOrEqual(13);
  });

  it.each(tabs)("%s: shows the sign-in form, not 'No ESPN league yet'", async (_label, id) => {
    serverSays(me(true));
    signedOutLeague(id, 401);
    await screen.findByLabelText("Access key");
    await screen.findByRole("link", { name: "Sign in with Google" });
    expect(screen.queryByText(/No ESPN league yet/)).toBeNull();
  });

  it.each(tabs)("%s: with Google off, today's key form and no Google link", async (_l, id) => {
    serverSays(me(false));
    signedOutLeague(id, 401);
    await screen.findByLabelText("Access key");
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
  });

  it("says why when the server fails, instead of 'No ESPN league yet'", async () => {
    serverSays(me(true, true));
    signedOutLeague("lineup", 503);
    await screen.findByText(/went wrong on our side/);
    expect(screen.queryByText(/No ESPN league yet/)).toBeNull();
  });
});

describe("the League page with no league chosen", () => {
  function noLeague(token: string | null) {
    const store = new Store();
    if (token !== null) store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token }));
    const fetch: LeagueFetch = () =>
      Promise.resolve({ status: 401, json: () => Promise.resolve({}) });
    const view = render(
      <LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={() => 0} />,
    );
    return { store, view };
  }

  it("signed out with Google on: only the sign-in screen", async () => {
    serverSays(me(true));
    noLeague(null);
    await screen.findByRole("heading", { name: "Sign in to see your league" });
    await screen.findByRole("link", { name: "Sign in with Google" });
    expect(screen.queryByLabelText("Your Sleeper username")).toBeNull();
    expect(screen.getAllByRole("link", { name: "Sign in with Google" })).toHaveLength(1);
  });

  it("signed in: no sign-in form", async () => {
    serverSays(me(true, true));
    noLeague(null);
    await screen.findByLabelText("Your Sleeper username");
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
  });

  it("with Google off: no sign-in form until a search needs it", async () => {
    serverSays(me(false));
    noLeague(null);
    await screen.findByLabelText("Your Sleeper username");
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByLabelText("Access key")).toBeNull();
  });

  it("keeps the typed Sleeper username for the next visit", async () => {
    serverSays(me(true, true));
    const first = noLeague(null);
    fireEvent.input(await screen.findByLabelText("Your Sleeper username"), {
      target: { value: "me_1" },
    });
    first.view.unmount();
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={first.store}
        fetch={() => Promise.resolve({ status: 401, json: () => Promise.resolve({}) })}
        now={() => 0}
      />,
    );
    const field = await screen.findByLabelText<HTMLInputElement>("Your Sleeper username");
    expect(field.value).toBe("me_1");
  });
});

describe("the account page", () => {
  it("shows Google's button only when the server offers it", async () => {
    serverSays(me(true));
    render(
      <AccountApp
        serverUrl="https://x.test"
        storage={new Store()}
        fetch={() => Promise.resolve({ status: 401, json: () => Promise.resolve({}) })}
      />,
    );
    await screen.findByRole("link", { name: "Sign in with Google" });
    cleanup();
    forgetAccountProbe();
    serverSays(me(false));
    render(
      <AccountApp
        serverUrl="https://x.test"
        storage={new Store()}
        fetch={() => Promise.resolve({ status: 401, json: () => Promise.resolve({}) })}
      />,
    );
    await screen.findByLabelText("Access key");
    await waitFor(() =>
      expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull(),
    );
  });
});

describe("the league bar on the Keepers and Scouting pages", () => {
  const refuse = (() => Promise.resolve({ status: 401, json: () => Promise.resolve({}) })) as never;

  async function fillIn(path: string, page: JSX.Element): Promise<void> {
    history.replaceState(null, "", path);
    render(page);
    fireEvent.click(screen.getByRole("button", { name: "Change", exact: true } as never));
    fireEvent.input(screen.getByLabelText("Sleeper league link"), {
      target: { value: "1180208371531350016" },
    });
    fireEvent.input(screen.getAllByLabelText("Your Sleeper username")[0] as HTMLElement, {
      target: { value: "me_1" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Fill in from Sleeper" }));
    await screen.findByText(/Sign in to read your league/);
  }

  /** Both reads have answered: the note's one button is on the page. */
  const oneLink = (): Promise<HTMLElement> =>
    waitFor(() => {
      const links = screen.getAllByRole("link", { name: "Sign in with Google" });
      expect(links).toHaveLength(1);
      return links[0] as HTMLElement;
    });

  it("shows only the sign-in screen on Scouting, coming back to the page", async () => {
    serverSays(me(true));
    history.replaceState(null, "", "/app/scouting/");
    render(<ScoutingApp serverUrl="https://x.test" storage={new Store()} fetch={refuse} />);
    const link = await oneLink();
    expect(link.getAttribute("href")).toBe(googleStartHref("/app/scouting/"));
    expect(screen.queryByRole("button", { name: "Change" })).toBeNull();
  });

  it("offers it on Keepers too, and only when the server has it on", async () => {
    serverSays(me(false));
    await fillIn(
      "/app/keepers/",
      <KeepersApp serverUrl="https://x.test" storage={new Store()} fetch={refuse} />,
    );
    await waitFor(() =>
      expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull(),
    );
    cleanup();
    forgetAccountProbe();
    serverSays(me(true));
    await fillIn(
      "/app/keepers/",
      <KeepersApp serverUrl="https://x.test" storage={new Store()} fetch={refuse} />,
    );
    const link = await oneLink();
    expect(link.getAttribute("href")).toBe(googleStartHref("/app/keepers/"));
  });
});

describe("the ESPN list in the league bar after a key is put in", () => {
  it("drops the key note and the Google button once the leagues load", async () => {
    serverSays(me(true));
    history.replaceState(null, "", "/app/scouting/");
    let wantsKey = true;
    const answer = (() =>
      Promise.resolve(
        wantsKey
          ? { status: 401, json: () => Promise.resolve({}) }
          : {
              status: 200,
              json: () =>
                Promise.resolve([
                  {
                    leagueId: "111",
                    season: 2027,
                    readAt: "2027-08-01T00:00:00Z",
                    teams: 12,
                    slots: { QB: 1 },
                  },
                ]),
            },
      )) as never;
    const bar = (token: string): JSX.Element => (
      <LeagueBar
        setup={loadSetup(new Store())}
        onChange={() => undefined}
        storage={new Store()}
        serverUrl="https://x.test"
        token={token}
        fetch={answer}
      />
    );
    const view = render(bar(""));
    fireEvent.click(screen.getByRole("button", { name: "Change" }));
    await screen.findByRole("link", { name: "Sign in with Google" });
    wantsKey = false;
    view.rerender(bar("k"));
    await screen.findByRole("button", { name: /Use ESPN league 111/ });
    expect(screen.queryByText(/Sign in to read your league/)).toBeNull();
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
  });
});

describe("a link's tag (issue #1160)", () => {
  it.each([
    ["/app/", "?from=reddit", "reddit"],
    ["/app/practice/", "?from=Reddit-2&x=1", "reddit-2"],
    ["/app/", "", null],
    ["/app/", "?from=", null],
    ["/app/", `?from=${"a".repeat(25)}`, null],
    ["/app/", "?from=two+words", null],
    ["/app/", "?from=%3Cscript%3E", null],
    ["/app/", "?from=direct", null],
    ["/app/", "?from=extension", null],
    ["/app/", "?from=other", null],
    ["/app/", "?from=a&from=b", null],
    // The site's own `from`s: the report page's page name, and the panel's draft link.
    ["/app/problem/", "?from=lineup", null],
    ["/app/practice/", "?from=123&slot=4", null],
  ])("%s%s is %s", (path, search, tag) => {
    expect(linkTag(path, search)).toBe(tag);
  });

  it("goes on every page's sign-in link, and nothing is stored", () => {
    localStorage.clear(); // earlier tests sign in and out
    sessionStorage.clear();
    window.history.replaceState(null, "", "/app/?from=Reddit");
    try {
      expect(googleStartHref("/app/practice/")).toBe(
        "/auth/google/start?next=%2Fapp%2Fpractice%2F&from=reddit",
      );
      expect(signInHref("42")).toBe("/auth/google/start?next=%2Fapp%2F%3Fdraft%3D42&from=reddit");
      expect([localStorage.length, sessionStorage.length, document.cookie]).toEqual([0, 0, ""]);
    } finally {
      window.history.replaceState(null, "", "/");
    }
  });
});
