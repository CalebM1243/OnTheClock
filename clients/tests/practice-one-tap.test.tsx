/** Practice from a league is one card: who you are and Start, the rest folded under it. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { saveKept, type KeptStore } from "../src/practice/kept-settings";
import {
  DEFAULT_SETTINGS,
  type Client,
  type PracticeFetch,
  type PracticeState,
} from "../src/practice/load";
import { SetupForm } from "../src/practice/Setup";
import { forgetAccountProbe } from "../src/site/account-probe";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";

function server(bodies: Record<string, unknown>) {
  const posts: unknown[] = [];
  const fetch: PracticeFetch = (url, init) => {
    if (init.method === "POST") posts.push(JSON.parse(init.body ?? "{}"));
    const path = new URL(url).pathname;
    const body =
      init.method === "POST"
        ? ({ draftId: "d" } as PracticeState)
        : (Object.entries(bodies).find(([end]) => path.endsWith(end))?.[1] ?? {});
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };
  const api: Client = { fetch, baseUrl: "https://otc.example", token: "k" };
  return { api, posts };
}

const teams = (...names: readonly string[]) => ({
  teams: names.map((name) => ({ teamId: name, name })),
  defenders: 0,
});
const SLEEPER: LeagueSetup = {
  ...DEFAULT_SETUP,
  teams: 12,
  source: { kind: "sleeper", id: "100000001", name: "Sunday Crew" },
};
const ESPN: LeagueSetup = {
  ...DEFAULT_SETUP,
  teams: 10,
  source: { kind: "espn", id: "22", name: "Work" },
};

type FormProps = Parameters<typeof SetupForm>[0];
const form = (props: Partial<FormProps> & Pick<FormProps, "api">) => (
  <SetupForm setup={SLEEPER} user="casey_plays" onStarted={() => undefined} tab={null} {...props} />
);
const startButton = () =>
  screen.getByRole<HTMLButtonElement>("button", { name: /^Start the practice/ });
const fold = () =>
  screen.getByText("Change how you practice").closest<HTMLDetailsElement>("details")!;
const ready = () => waitFor(() => expect(startButton().getAttribute("data-waiting")).toBe("false"));
/** Everything a closed fold would hide. */
const inFold = (element: Element) => fold().contains(element);

beforeEach(() => {
  forgetAccountProbe();
  vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("a league to practice in", () => {
  it("opens on one card when the team is found: its name, who you are, Start", async () => {
    const { api, posts } = server({ "/leagues/100000001": teams("casey_plays", "Bo") });
    render(form({ api }));
    await ready();
    screen.getByRole("heading", { name: "Sunday Crew" });
    screen.getByText("You draft as casey_plays, 2 teams, PPR");
    expect(fold().open).toBe(false);
    expect(inFold(screen.getByLabelText("Which team is yours?"))).toBe(true);
    expect(inFold(screen.getByRole("radio", { name: "I enter every pick" }))).toBe(true);
    expect(inFold(startButton())).toBe(false);
    expect(inFold(screen.getByLabelText("Draft spot"))).toBe(false);
    screen.getByText(/like your leaguemates where we know their past drafts/);
    expect(screen.queryByText("From your link.")).toBeNull();
    fireEvent.click(startButton());
    await waitFor(() => expect(posts).toHaveLength(1));
  });

  it("asks which team on the card when it isn't known, and leaves the fold shut (#1592)", async () => {
    const { api, posts } = server({ "/leagues/100000001": teams("Ann", "Bo") });
    render(form({ api }));
    const box = await screen.findByLabelText<HTMLSelectElement>("Which team is yours?");
    expect(inFold(box)).toBe(false);
    expect(
      box.compareDocumentPosition(startButton()) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(fold().open).toBe(false);
    expect(startButton().disabled).toBe(false);
    expect(screen.queryByText("Choose your team first")).toBeNull();
    fireEvent.click(startButton());
    screen.getByText("Choose your team first");
    expect(document.activeElement).toBe(box);
    expect(posts).toHaveLength(0);
    fireEvent.change(box, { target: { value: "Bo" } });
    screen.getByText("You draft as Bo, 2 teams, PPR");
    expect(screen.queryByText("Choose your team first")).toBeNull();
    expect(inFold(screen.getByLabelText("Which team is yours?"))).toBe(false);
    fireEvent.click(startButton());
    await waitFor(() => expect(posts).toHaveLength(1));
  });

  it("opens the fold when signing in brought back a choice that is in it", async () => {
    const data = new Map<string, string>();
    const tab: KeptStore = {
      getItem: (k) => data.get(k) ?? null,
      setItem: (k, v) => void data.set(k, v),
      removeItem: (k) => void data.delete(k),
    };
    saveKept(tab, { settings: DEFAULT_SETTINGS, byHand: true, spot: null });
    const { api } = server({ "/leagues/100000001": teams("casey_plays", "Bo") });
    render(form({ api, tab }));
    await ready();
    expect(fold().open).toBe(true);
  });

  it("keeps what by hand means out of the fold, and drops the promise about leaguemates", async () => {
    const { api } = server({ "/leagues/100000001": teams("casey_plays", "Bo") });
    render(form({ api }));
    await ready();
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    expect(inFold(screen.getByText(/or in an auction each sale/))).toBe(false);
    expect(screen.queryByText(/like your leaguemates/)).toBeNull();
  });

  it("says an auction practices as one, outside the fold", async () => {
    const { api } = server({ "/leagues/100000001": teams("casey_plays", "Bo") });
    render(form({ api, setup: { ...SLEEPER, auction: true } }));
    await ready();
    screen.getByText("You draft as casey_plays, 2 teams, PPR, auction");
    expect(inFold(screen.getByText("An auction league practices as an auction."))).toBe(false);
    expect(screen.queryByLabelText("Draft spot")).toBeNull();
  });

  it("says when the address named a league that isn't the one in Your league", async () => {
    const { api } = server({ "/leagues/900000001": teams("casey_plays", "Bo") });
    render(form({ api, league: "900000001" }));
    await ready();
    screen.getByRole("heading", { name: "Your league" });
    screen.getByText("From your link.");
  });

  it("says nothing about a link when the address names the league in Your league", async () => {
    const { api } = server({ "/leagues/100000001": teams("casey_plays", "Bo") });
    render(form({ api, league: "100000001" }));
    await ready();
    screen.getByRole("heading", { name: "Sunday Crew" });
    expect(screen.queryByText("From your link.")).toBeNull();
  });

  it("names an ESPN league that was read, and your team in it", async () => {
    const { api } = server({
      "/espn-leagues": [
        {
          leagueId: "22",
          name: "Office",
          season: 2027,
          teams: 10,
          draftType: "snake",
          yourTeam: "Tacos",
          scoring: "half",
        },
      ],
    });
    render(form({ api, setup: ESPN }));
    await ready();
    screen.getByRole("heading", { name: "Office" });
    screen.getByText("You draft as Tacos, 10 teams, half PPR");
    expect(fold().open).toBe(false);
  });

  it("keeps the note about an ESPN league that isn't read out of the closed fold", async () => {
    const { api } = server({ "/espn-leagues": [] });
    render(form({ api, setup: ESPN }));
    await ready();
    screen.getByRole("heading", { name: "Work" });
    expect(inFold(screen.getByText(/Open this league on ESPN on your computer once/))).toBe(false);
    expect(fold().open).toBe(false);
    expect(screen.queryByText(/like your leaguemates/)).toBeNull();
  });

  it("has no card and no fold without a league", () => {
    const { api } = server({});
    const { container } = render(form({ api, setup: DEFAULT_SETUP }));
    expect(container.querySelector("details.otp-change, .otp-go")).toBeNull();
  });
});
