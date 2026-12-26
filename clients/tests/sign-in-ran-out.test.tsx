/** One sign-in on every page when the session ends (#1550). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PracticeApp } from "../src/practice/PracticeApp";
import { Said } from "../src/site/LeagueBar";
import { forgetAccountProbe, probeAccount } from "../src/site/account-probe";
import { keepReturn, returnTab, takeReturn } from "../src/site/return-tab";
import { noteSignedIn, ranOut, wasSignedIn } from "../src/site/signed-in-note";
import { SignInPage } from "../src/site/SignInGate";

const ENDED = "Your sign-in ended. Sign in again to carry on.";

function server(signedIn: boolean): void {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(new Response(JSON.stringify({ google: true, signedIn }), { status: 200 })),
  );
}

const page = (kind: "league" | "board" = "league") => (
  <SignInPage page={kind} wrongKey={false} onKey={() => undefined} />
);

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  history.replaceState(null, "", "/");
  forgetAccountProbe();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("the note of a sign-in", () => {
  it("remembers that one ran out until someone signs in, or signs out", () => {
    noteSignedIn(localStorage, true);
    noteSignedIn(localStorage, false);
    noteSignedIn(localStorage, false);
    expect([wasSignedIn(localStorage), ranOut(localStorage)]).toEqual([false, true]);
    noteSignedIn(localStorage, true);
    expect([wasSignedIn(localStorage), ranOut(localStorage)]).toEqual([true, false]);
  });

  it("notes nothing for a browser nobody signed in on", () => {
    noteSignedIn(localStorage, false);
    expect(localStorage.length).toBe(0);
  });
});

describe("the sign-in card", () => {
  it("still says it ended on the next page load", async () => {
    server(false);
    noteSignedIn(localStorage, true);
    render(page());
    await screen.findByText(ENDED);
    cleanup();
    forgetAccountProbe();
    render(page("board"));
    await screen.findByText(ENDED);
  });

  it("says it ended when the sign-in runs out while the page is open", async () => {
    server(true);
    await probeAccount();
    server(false);
    render(page());
    await screen.findByText(ENDED);
  });

  it("tells nobody who signed out themselves", async () => {
    server(false);
    render(page());
    await screen.findByText("Sign in to see your league");
    expect(screen.queryByText(ENDED)).toBeNull();
  });

  it("says picked trade players need picking again", async () => {
    server(false);
    noteSignedIn(localStorage, true);
    history.replaceState({ "ontheclock-league-tab": "trade" }, "");
    render(page());
    await screen.findByText(/Players picked for a trade need picking again\./);
  });
});

describe("the tab open when the sign-in ended", () => {
  it("is taken up once by the next load of the page", () => {
    history.replaceState({ "ontheclock-league-tab": "trade" }, "");
    keepReturn(window);
    history.replaceState(null, "");
    expect(returnTab(window)).toBe("trade");
    takeReturn(window);
    expect(history.state).toEqual({ "ontheclock-league-tab": "trade" });
    history.replaceState(null, "");
    takeReturn(window);
    expect(history.state).toBeNull();
  });

  it("gives way to a link's own tab", () => {
    history.replaceState({ "ontheclock-league-tab": "trade" }, "");
    keepReturn(window);
    history.replaceState(null, "", "/#waivers");
    takeReturn(window);
    expect(history.state).toBeNull();
  });
});

describe("Practice when the sign-in has run out", () => {
  it("says so over the form, whose own button is the one sign-in", async () => {
    server(false);
    noteSignedIn(localStorage, true);
    const store = new Map<string, string>();
    render(
      <PracticeApp
        serverUrl="https://x.test"
        storage={{
          getItem: (key) => store.get(key) ?? null,
          setItem: (key, value) => void store.set(key, value),
        }}
        fetch={() => Promise.resolve({ status: 401, json: () => Promise.resolve({}) })}
        createClient={() => ({
          start: () => undefined,
          stop: () => undefined,
          retry: () => undefined,
        })}
      />,
    );
    await screen.findByText(ENDED);
    await screen.findByRole("button", { name: "Sign in and start" });
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
  });
});

describe("the league bar on Practice, signed out", () => {
  it("names the button that signs in, and adds no second one", async () => {
    server(false);
    history.replaceState(null, "", "/app/practice/");
    render(<Said message="Sign in to read your league." />);
    await screen.findByText("Press Sign in and start to read your league.");
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
  });
});
