// @vitest-environment happy-dom
/**
 * A newcomer's two dead ends: an ESPN player in a browser the extension isn't for (#1705),
 * and a team or league name typed as a Sleeper username (#1706).
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GetExtensionApp } from "../src/getext/GetExtensionApp";
import { needsChrome } from "../src/getext/load";
import { EspnSteps } from "../src/league/EspnSteps";
import { LeagueChooser, type ChooserProps } from "../src/league/LeagueChooser";
import { NO_SLEEPER_USER, type LeagueFetch } from "../src/league/load";
import { StartPage } from "../src/league/StartPage";
import { usernameProblem } from "../src/core/username";
import type { TextStore } from "../src/dashboard/remembered";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function memory(): TextStore {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
  };
}

const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)";
const WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)";
const WEBKIT = "AppleWebKit/605.1.15 (KHTML, like Gecko)";
const BLINK = "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0";
const SAFARI = `${MAC} ${WEBKIT} Version/18.1 Safari/605.1.15`;
const CHROME = `${MAC} ${BLINK} Safari/537.36`;

describe("needsChrome", () => {
  it.each([
    ["Safari on a Mac", SAFARI, false, true],
    ["Safari on Windows", `${WIN} ${WEBKIT} Version/5.1.7 Safari/534.57.2`, false, true],
    ["Firefox on a Mac", `${MAC} Gecko/20100101 Firefox/133.0`, false, true],
    ["Firefox on Windows", `${WIN} Gecko/20100101 Firefox/133.0`, false, true],
    ["Chrome", CHROME, false, false],
    ["Chromium", `${WIN} ${WEBKIT} Version/4.0 Chromium/131.0 Safari/537.36`, false, false],
    ["Edge", `${WIN} ${BLINK} Safari/537.36 Edg/131.0.0.0`, false, false],
    ["an iPhone", `iPhone ${WEBKIT} Version/18.1 Mobile/15E148 Safari/604.1`, true, false],
    ["an iPad asking as a Mac", SAFARI, true, false],
  ])("%s", (_, agent, phone, expected) => {
    expect(needsChrome(agent, phone)).toBe(expected);
  });
});

const noInfo = () => Promise.resolve({ ok: false, json: () => Promise.resolve(null) });

describe("the extension page", () => {
  it("says it needs Chrome, copies the link, and drops the amber from the download", async () => {
    const copy = vi.fn(() => Promise.resolve());
    render(
      <GetExtensionApp origin="https://x.test" phone={false} chrome fetch={noInfo} copy={copy} />,
    );
    expect(screen.getByText("This needs Chrome.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy the link" }));
    await screen.findByText("Link copied. Open it in Chrome.");
    expect(copy).toHaveBeenCalledWith("https://x.test/app/extension/");
    const download = screen.getByRole("link", { name: "Download the extension" });
    expect(download.getAttribute("data-kind")).toBeNull();
  });

  it.each([
    ["Chrome", false],
    ["a phone", true],
  ])("says nothing of it in %s", (_, phone) => {
    render(<GetExtensionApp origin="https://x.test" phone={phone} fetch={noInfo} />);
    expect(screen.queryByText("This needs Chrome.")).toBeNull();
  });
});

describe("the ESPN steps", () => {
  const show = (more: { chrome?: boolean; phone?: boolean }) =>
    render(<EspnSteps onLook={() => undefined} phone={false} {...more} />);

  it("says it needs Chrome above the steps, and the extension button is not amber", () => {
    show({ chrome: true });
    expect(screen.getByRole("group", { name: "You need Chrome" })).toBeTruthy();
    const get = screen.getByRole("link", { name: "Get the extension" });
    expect(get.getAttribute("data-kind")).toBeNull();
  });

  it("says nothing of it in Chrome or on a phone", () => {
    show({});
    expect(screen.queryByText("This needs Chrome.")).toBeNull();
    cleanup();
    show({ chrome: true, phone: true });
    expect(screen.queryByText("This needs Chrome.")).toBeNull();
  });

  it("goes by the browser when nobody says", () => {
    vi.stubGlobal("navigator", { userAgent: SAFARI });
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    render(<EspnSteps onLook={() => undefined} />);
    expect(screen.getByText("This needs Chrome.")).toBeTruthy();
  });
});

const json = (status: number, body: unknown): ReturnType<LeagueFetch> =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

function props(more: Partial<ChooserProps>, status = 404): ChooserProps {
  return {
    serverUrl: "",
    storage: memory(),
    fetch: (url) => (url.includes("/users/") ? json(status, {}) : json(200, [])),
    token: "",
    onKey: () => undefined,
    platform: "sleeper",
    onPlatform: () => undefined,
    choice: null,
    onSleeper: () => undefined,
    onEspn: () => undefined,
    onYahoo: () => undefined,
    start: true,
    ...more,
  };
}

describe("the line under the start page", () => {
  const foot = () => document.querySelector(".otl-start-none");

  it("tells a new ESPN player what works without the extension", async () => {
    render(<StartPage {...props({ platform: "espn" })} />);
    await screen.findByText("Not now?");
    const links = [...document.querySelectorAll(".otl-start-none a")];
    expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["Practice draft", "/app/practice/"],
      ["Player tiers", "/app/board/"],
      ["Cheat sheet", "/app/cheatsheet/"],
      ["walk through a sample league", "/app/sample/"],
    ]);
    expect(document.querySelectorAll(".otl-start-none")).toHaveLength(1);
  });

  it("keeps the old line for Sleeper", () => {
    render(<StartPage {...props({})} />);
    expect(foot()?.textContent).toBe(
      "No league yet? Try a practice draft or walk through a sample league",
    );
  });
});

describe("what was typed as a username", () => {
  const spaces = "Sleeper usernames have no spaces. Is that your team or league name?";

  it.each([
    ["", "Enter your Sleeper username.", undefined],
    ["   ", "Enter your Sleeper username.", undefined],
    ["casey plays", spaces, true],
    ["Sunday Crew", spaces, true],
    ["casey-plays", "Usernames have only letters, numbers and _.", true],
    ["casey@example.com", "That's an email, not a username.", undefined],
  ])("%j", (typed, message, where) => {
    expect(usernameProblem(typed)?.message).toBe(message);
    expect(usernameProblem(typed)?.where).toBe(where);
  });

  it("finds nothing wrong with a space at the end", () => {
    expect(usernameProblem("casey_plays ")).toBeNull();
  });

  const find = (typed: string) => {
    fireEvent.input(screen.getByLabelText("Your Sleeper username"), { target: { value: typed } });
    fireEvent.click(screen.getByRole("button", { name: "Find my leagues" }));
  };

  it.each([["Sunday Crew"], ["nobody_here_1"]])(
    "offers to say where the username is after %j, closed until tapped",
    async (typed) => {
      render(<LeagueChooser {...props({})} />);
      expect(screen.queryByText("Where do I find it?")).toBeNull();
      find(typed);
      await screen.findByText("Where do I find it?");
      expect(document.querySelector<HTMLDetailsElement>(".otl-where")?.open).toBe(false);
      expect(screen.getByRole("alert").textContent).toBe(
        typed === "Sunday Crew" ? spaces : NO_SLEEPER_USER,
      );
      expect(screen.getByLabelText<HTMLInputElement>("Your Sleeper username").value).toBe(typed);
    },
  );

  it("offers nothing for an empty box, an email, or a server fault", async () => {
    render(<LeagueChooser {...props({}, 500)} />);
    find("");
    find("casey@example.com");
    expect(screen.queryByText("Where do I find it?")).toBeNull();
    find("casey_plays");
    await waitFor(() => expect(screen.queryByText("Looking for your leagues…")).toBeNull());
    expect(screen.queryByText("Where do I find it?")).toBeNull();
  });

  it("still takes @name", async () => {
    const urls: string[] = [];
    const fetch: LeagueFetch = (url) => (urls.push(url), json(200, []));
    render(<LeagueChooser {...props({ fetch })} />);
    find("@casey_plays");
    await waitFor(() => expect(urls.some((u) => u.includes("/users/casey_plays/"))).toBe(true));
  });
});
