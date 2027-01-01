/** Starting a practice draft: a league that can't be read, two leagues chosen one after the
 * other, which refusals offer what, and the picks that would be lost. */
import { browserStore } from "../src/site/browser-store";
import { noteExtension } from "../src/site/signed-in-note";
import { OPEN_ON_COMPUTER } from "../src/ui/GetExtension";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { loadKept, saveKept, type KeptStore } from "../src/practice/kept-settings";
import {
  DEFAULT_SETTINGS,
  type Client,
  type PracticeFetch,
  type PracticeState,
} from "../src/practice/load";
import { settingsFromSetup } from "../src/practice/fit";
import { kindOfSettings, type PastDraft } from "../src/practice/past-list";
import { namedAbove, placeOf, SetupForm } from "../src/practice/Setup";
import type { SpotOffer } from "../src/practice/Spot";
import { SpotBoard } from "../src/practice/SpotBoard";
import { forgetAccountProbe } from "../src/site/account-probe";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";
import { spotGroup, spotNames, spotValue, tapSpot } from "./spot-buttons";

const DRAFT = { draftId: "d" } as PracticeState;

interface Sent {
  readonly path: string;
  readonly method: string;
  readonly body: Record<string, unknown> | null;
}
type Reply = { status: number; body?: unknown };

/** A server whose answers can be held back; `sent` is what it was asked. */
function server(reply: (sent: Sent) => Reply | Promise<Reply>) {
  const sent: Sent[] = [];
  const fetch: PracticeFetch = async (url, init) => {
    const one = {
      path: new URL(url).pathname.replace("/api/v1/practice", ""),
      method: init.method ?? "GET",
      body: init.body === undefined ? null : (JSON.parse(init.body) as Record<string, unknown>),
    };
    sent.push(one);
    const got = await reply(one);
    return { status: got.status, json: () => Promise.resolve(got.body ?? {}) };
  };
  const api: Client = { fetch, baseUrl: "https://otc.example", token: "k" };
  return { api, sent, posts: () => sent.filter((s) => s.method === "POST") };
}

/** One answer, given when `go` is called. */
function held(): { wait: Promise<Reply>; go: (reply: Reply) => Promise<void> } {
  let give: (reply: Reply) => void = () => undefined;
  const wait = new Promise<Reply>((resolve) => (give = resolve));
  return {
    wait,
    go: (reply) =>
      act(async () => {
        give(reply);
        await new Promise((r) => setTimeout(r, 0));
      }),
  };
}

class Tab implements KeptStore {
  readonly data = new Map<string, string>();
  getItem = (key: string): string | null => this.data.get(key) ?? null;
  setItem = (key: string, value: string): void => void this.data.set(key, value);
  removeItem = (key: string): void => void this.data.delete(key);
}

const inSleeper = (id: string): LeagueSetup => ({
  ...DEFAULT_SETUP,
  source: { kind: "sleeper", id },
});
const inEspn = (id: string): LeagueSetup => ({ ...DEFAULT_SETUP, source: { kind: "espn", id } });
const league = (...names: readonly string[]): Reply => ({
  status: 200,
  body: { teams: names.map((name) => ({ teamId: `id ${name}`, name })), defenders: 0 },
});

type FormProps = Parameters<typeof SetupForm>[0];
const form = (props: Partial<FormProps> & Pick<FormProps, "api">) => (
  <SetupForm setup={DEFAULT_SETUP} onStarted={() => undefined} tab={null} {...props} />
);
const startButton = () =>
  screen.getByRole<HTMLButtonElement>("button", { name: /^Start the practice/ });
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const choose = (name: string) => fireEvent.click(screen.getByRole("radio", { name }));
const teamBox = () => screen.findByLabelText<HTMLSelectElement>("Which team is yours?");

beforeEach(() => {
  forgetAccountProbe();
  vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});

describe("a Sleeper league to practice in", () => {
  it("says it is being read, then asks for the team before Start can be pressed", async () => {
    const teams = held();
    const { api, posts } = server((s) =>
      s.method === "POST" ? { status: 200, body: DRAFT } : teams.wait,
    );
    render(form({ api, setup: inSleeper("1") }));
    expect(screen.getByText("Reading the league…")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(startButton().getAttribute("data-waiting")).toBe("true");
    await teams.go(league("Ann", "Bo"));
    expect(screen.queryByText("Reading the league…")).toBeNull();
    const box = await teamBox();
    expect([...box.options].map((o) => o.textContent)).toEqual(["Choose your team", "Ann", "Bo"]);
    expect(box.value).toBe("");
    expect(startButton().getAttribute("data-waiting")).toBe("true");
    fireEvent.change(box, { target: { value: "id Bo" } });
    expect(box.value).toBe("id Bo");
    fireEvent.change(box, { target: { value: "" } });
    expect(box.value).toBe("");
    expect(startButton().getAttribute("data-waiting")).toBe("true");
    fireEvent.change(box, { target: { value: "id Bo" } });
    fireEvent.click(startButton());
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0]?.body).toMatchObject({ sleeperLeague: "1", team: "id Bo" });
  });

  it("says why it can't be read, and reads it again when asked", async () => {
    let tries = 0;
    const { api, sent } = server(() =>
      tries++ === 0
        ? { status: 422, body: { detail: "Sleeper is not answering." } }
        : league("Ann"),
    );
    render(form({ api, setup: inSleeper("1") }));
    expect((await screen.findByRole("alert")).textContent).toContain("Sleeper is not answering.");
    expect(screen.queryByText("Reading the league…")).toBeNull();
    expect(screen.queryByLabelText("Which team is yours?")).toBeNull();
    expect(startButton().getAttribute("data-waiting")).toBe("true");
    press("Try again");
    await teamBox();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(sent.map((s) => s.path)).toEqual(["/leagues/1", "/leagues/1"]);
  });

  it("forgets the first league's team when another league is chosen", async () => {
    const second = held();
    const { api } = server((s) => (s.path === "/leagues/1" ? league("Ann") : second.wait));
    const { rerender } = render(form({ api, setup: inSleeper("1") }));
    fireEvent.change(await teamBox(), { target: { value: "id Ann" } });
    expect(startButton().getAttribute("data-waiting")).toBe("false");
    rerender(form({ api, setup: inSleeper("2") }));
    await screen.findByText("Reading the league…");
    expect(screen.queryByLabelText("Which team is yours?")).toBeNull();
    expect(startButton().getAttribute("data-waiting")).toBe("true");
    await second.go(league("Ann", "Cy"));
    expect((await teamBox()).value).toBe("");
    expect(startButton().getAttribute("data-waiting")).toBe("true");
  });

  it("takes no notice of a slow answer about the league left behind", async () => {
    const first = held();
    const { api } = server((s) => (s.path === "/leagues/1" ? first.wait : league("Cy")));
    const { rerender } = render(form({ api, setup: inSleeper("1") }));
    await screen.findByText("Reading the league…");
    rerender(form({ api, setup: inSleeper("2") }));
    await teamBox();
    await first.go(league("Ann"));
    expect([...(await teamBox()).options].map((o) => o.textContent)).toEqual([
      "Choose your team",
      "Cy",
    ]);
  });

  it("can be left for its settings, and marks which of the two is chosen", async () => {
    const { api, posts } = server((s) =>
      s.method === "POST" ? { status: 200, body: DRAFT } : league("Ann"),
    );
    render(form({ api, setup: { ...inSleeper("1"), teams: 10 } }));
    await teamBox();
    const on = (name: string) => screen.getByRole<HTMLInputElement>("radio", { name });
    expect(on("This league's managers").checked).toBe(true);
    expect(on("Your league's settings").checked).toBe(false);
    expect(on("This league's managers").closest("label")?.className).toContain("otp-on");
    expect(on("Your league's settings").closest("label")?.className).not.toContain("otp-on");
    choose("Your league's settings");
    expect(on("Your league's settings").checked).toBe(true);
    fireEvent.click(startButton());
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0]?.body).toMatchObject({ teams: 10 });
    expect(posts()[0]?.body).not.toHaveProperty("sleeperLeague");
  });

  it("is not offered as a choice when no league is chosen", () => {
    render(form({ api: server(() => ({ status: 200 })).api }));
    expect(screen.queryByRole("radiogroup", { name: "Practice with" })).toBeNull();
    expect(screen.getByRole("radiogroup", { name: "Who makes the picks" })).toBeTruthy();
  });

  it("named by the address, has the choice too, and wins over an ESPN league there", async () => {
    const { api, sent } = server(() => league("Ann"));
    render(form({ api, league: "123456789", espn: "22" }));
    await teamBox();
    expect(screen.getByRole("radiogroup", { name: "Practice with" })).toBeTruthy();
    expect(sent.map((s) => s.path)).toEqual(["/leagues/123456789"]);
  });

  it("named by the address, gives way to another league of the same site in the bar", async () => {
    const { api, sent } = server(() => league("Ann"));
    const { rerender } = render(form({ api, setup: inSleeper("5"), league: "123456789" }));
    await teamBox();
    rerender(form({ api, setup: { ...inSleeper("5"), teams: 8 }, league: "123456789" }));
    await teamBox();
    expect(sent.map((s) => s.path)).toEqual(["/leagues/123456789"]);
    rerender(form({ api, setup: inSleeper("6"), league: "123456789" }));
    await waitFor(() => expect(sent.at(-1)?.path).toBe("/leagues/6"));
  });
});

describe("where the practice happens", () => {
  it("is ESPN's only for a number, and the settings for a typed league", () => {
    expect(placeOf(inEspn("12"), null, null, true)).toEqual({
      kind: "espn",
      wanted: { id: "12", fromLink: false },
    });
    expect(placeOf(inEspn("12ab"), null, null, true)).toEqual({ kind: "settings" });
    expect(placeOf(inEspn("12"), null, null, false)).toEqual({ kind: "settings" });
    expect(placeOf(DEFAULT_SETUP, null, null, true)).toEqual({ kind: "settings" });
  });
});

describe("an ESPN league to practice in", () => {
  const one = (id: string, name: string, yourTeam: string | null = null) => ({
    leagueId: id,
    name,
    season: 2026,
    teams: 10,
    draftType: "snake",
    yourTeam,
  });

  it("names the person's team when it is known", async () => {
    const { api } = server(() => ({
      status: 200,
      body: [one("11", "Work", "Tacos"), one("22", "Family")],
    }));
    const { rerender } = render(form({ api, setup: inEspn("11") }));
    await screen.findByRole("heading", { name: "Work" });
    screen.getByText("You draft as Tacos, 10 teams");
    rerender(form({ api, setup: inEspn("22") }));
    await screen.findByRole("heading", { name: "Family" });
    screen.getByText("10 teams");
  });

  it("offers the extension only to someone who has sent no league at all", async () => {
    const some = server(() => ({ status: 200, body: [one("11", "Work")] }));
    render(form({ api: some.api, setup: inEspn("99") }));
    await screen.findByText(/Until then you practice with its settings/);
    expect(screen.queryByRole("link", { name: "Get the extension" })).toBeNull();
    cleanup();
    render(form({ api: server(() => ({ status: 200, body: [] })).api, setup: inEspn("99") }));
    expect(await screen.findByRole("link", { name: "Get the extension" })).toBeTruthy();
  });

  it("tells someone who has had the extension what is left to do", async () => {
    noteExtension(browserStore(), true);
    render(form({ api: server(() => ({ status: 200, body: [] })).api, setup: inEspn("99") }));
    expect(await screen.findByText(OPEN_ON_COMPUTER, { exact: false })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Get the extension" })).toBeNull();
    noteExtension(browserStore(), false);
  });

  it("looks again for another league, and ignores the answer about the one left behind", async () => {
    const answers = [held(), held()];
    let n = 0;
    const { api } = server(() => answers[n++]!.wait);
    const { rerender } = render(form({ api, setup: inEspn("11") }));
    await screen.findByText("Looking for your ESPN leagues…");
    rerender(form({ api, setup: inEspn("22") }));
    await answers[0]!.go({ status: 200, body: [one("11", "Work")] });
    expect(screen.getByText("Looking for your ESPN leagues…")).toBeTruthy();
    expect(startButton().getAttribute("data-waiting")).toBe("true");
    await answers[1]!.go({ status: 200, body: [one("22", "Family")] });
    await screen.findByRole("heading", { name: "Family" });
    expect(startButton().getAttribute("data-waiting")).toBe("false");
    rerender(form({ api: { ...api }, setup: inEspn("22") }));
  });

  it("is looked for again with a new key after a refusal", async () => {
    const again = held();
    let n = 0;
    const { api } = server(() =>
      n++ === 0 ? { status: 422, body: { detail: "Not now" } } : again.wait,
    );
    const { rerender } = render(form({ api, setup: inEspn("11") }));
    expect((await screen.findByRole("alert")).textContent).toBe("Not now");
    expect(startButton().getAttribute("data-waiting")).toBe("false");
    rerender(form({ api: { ...api, token: "new" }, setup: inEspn("11") }));
    await screen.findByText("Looking for your ESPN leagues…");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(startButton().getAttribute("data-waiting")).toBe("true");
    await again.go({ status: 200, body: [one("11", "Work")] });
    await screen.findByRole("heading", { name: "Work" });
  });

  it("missing from the address's own link, isn't replaced by its settings by hand either", async () => {
    const { api } = server(() => ({ status: 200, body: [one("11", "Work")] }));
    render(form({ api, espn: "99" }));
    await screen.findByText(/Open this league on ESPN/);
    choose("I enter every pick");
    expect(screen.queryByText(/Set your draft spot/)).toBeNull();
    expect(startButton().getAttribute("data-waiting")).toBe("true");
  });
});

describe("a start the server turns down", () => {
  const refuse = (status: number) => server(() => ({ status, body: { detail: "No room." } }));

  it("offers to end by-hand drafts only for a 409", async () => {
    for (const [status, offered] of [
      [409, true],
      [429, false],
      [422, false],
    ] as const) {
      render(form({ api: refuse(status).api }));
      fireEvent.click(startButton());
      await screen.findByText("No room.");
      expect(screen.queryByRole("group", { name: "End your by-hand drafts" }) !== null).toBe(
        offered,
      );
      cleanup();
    }
  });

  it("keeps the choices for a sign-in only when the server asks for one", async () => {
    for (const [status, kept] of [
      [401, true],
      [403, true],
      [429, false],
    ] as const) {
      const tab = new Tab();
      render(form({ api: refuse(status).api, tab }));
      fireEvent.click(startButton());
      await screen.findByRole("alert");
      expect(loadKept(tab) !== null).toBe(kept);
      cleanup();
    }
  });

  it("clears the old refusal while it tries again, and lets one start out at a time", async () => {
    const second = held();
    let n = 0;
    const { api, posts } = server(() =>
      n++ === 0 ? { status: 429, body: { detail: "Wait." } } : second.wait,
    );
    const { container } = render(form({ api }));
    fireEvent.click(startButton());
    await screen.findByText("Wait.");
    fireEvent.click(startButton());
    await screen.findByRole("button", { name: "The other teams are drafting…" });
    expect(screen.queryByText("Wait.")).toBeNull();
    fireEvent.submit(container.querySelector("form")!);
    expect(posts()).toHaveLength(2);
    await second.go({ status: 409, body: { detail: "Still full." } });
    expect(startButton().getAttribute("data-waiting")).toBe("false");
  });

  it("drops the refusal of an old key when a new one is in", async () => {
    const { api } = refuse(409);
    const { rerender } = render(form({ api }));
    fireEvent.click(startButton());
    await screen.findByRole("group", { name: "End your by-hand drafts" });
    rerender(form({ api: { ...api, token: "new" } }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(screen.queryByRole("group", { name: "End your by-hand drafts" })).toBeNull();
  });

  it("says why by-hand drafts could not be ended, and starts nothing", async () => {
    const ending = held();
    const { api, posts } = server((s) =>
      s.method === "DELETE" ? ending.wait : { status: 409, body: { detail: "By hand is open." } },
    );
    render(form({ api }));
    fireEvent.click(startButton());
    await screen.findByRole("group", { name: "End your by-hand drafts" });
    const yes = screen.getByRole<HTMLButtonElement>("button", { name: "Yes, end them and start" });
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    fireEvent.click(yes);
    await waitFor(() => expect(yes.disabled).toBe(true));
    await ending.go({ status: 429, body: { detail: "Too many requests." } });
    await screen.findByText("Too many requests.");
    expect(yes.disabled).toBe(false);
    expect(posts()).toHaveLength(1);
  });
});

describe("a start nobody asked for", () => {
  it("never reloads the page or leaves with a form's own submit", () => {
    const { container } = render(form({ api: server(() => ({ status: 200 })).api }));
    const submit = new Event("submit", { bubbles: true, cancelable: true });
    container.querySelector("form")!.dispatchEvent(submit);
    expect(submit.defaultPrevented).toBe(true);
  });

  it("asks before one kept pick is dropped, and again after 'Keep them'", async () => {
    const { api, posts } = server(() => ({ status: 200, body: DRAFT }));
    render(form({ api, setup: { ...DEFAULT_SETUP, slot: 3 }, keptPicks: 1 }));
    choose("I enter every pick");
    fireEvent.click(startButton());
    expect(
      (await screen.findByRole("group", { name: "Replace the kept picks" })).textContent,
    ).toContain("Your 1 kept pick of an unfinished draft");
    press("Keep them");
    expect(screen.queryByRole("group", { name: "Replace the kept picks" })).toBeNull();
    fireEvent.click(startButton());
    await screen.findByRole("group", { name: "Replace the kept picks" });
    expect(posts()).toEqual([]);
    press("Yes, start a new draft");
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0]?.body).toMatchObject({ mode: "byHand", slot: 3 });
    await waitFor(() =>
      expect(screen.queryByRole("group", { name: "Replace the kept picks" })).toBeNull(),
    );
  });

  it("asks nothing when the computer teams pick, whatever was kept", async () => {
    const { api, posts } = server(() => ({ status: 200, body: DRAFT }));
    render(form({ api, keptPicks: 4 }));
    fireEvent.click(startButton());
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(posts()[0]?.body).not.toHaveProperty("mode");
  });

  it("waits for the draft spot only by hand, and only when it isn't known", () => {
    const { api } = server(() => ({ status: 200 }));
    const line = () => screen.queryByRole("button", { name: "Choose your draft spot" });
    render(form({ api, setup: { ...DEFAULT_SETUP, slot: 0 } }));
    expect(line()).toBeNull();
    choose("I enter every pick");
    expect(line()).not.toBeNull();
    choose("Computer teams pick");
    expect(line()).toBeNull();
  });

  it("says nothing about the settings when practice uses them as they are", () => {
    render(form({ api: server(() => ({ status: 200 })).api }));
    expect(document.body.textContent).not.toContain("Practice uses");
  });

  it("uses this tab's own storage for the choices unless told otherwise", () => {
    saveKept(sessionStorage, {
      settings: { ...DEFAULT_SETTINGS, slot: 2 },
      byHand: true,
      spot: null,
    });
    try {
      const { api } = server(() => ({ status: 200 }));
      render(<SetupForm api={api} setup={DEFAULT_SETUP} onStarted={() => undefined} />);
      expect(
        screen.getByRole<HTMLInputElement>("radio", { name: "I enter every pick" }).checked,
      ).toBe(true);
    } finally {
      sessionStorage.clear();
    }
  });
});

describe("the person's own team and draft spot", () => {
  const spot = () => (spotGroup() === null ? undefined : { value: spotValue() });

  it("chooses the one team that goes by their Sleeper name, however it is written", async () => {
    for (const [user, names, team] of [
      ["Ann", ["Bo", " ANN "], "id  ANN "],
      ["ann", ["Bo", "Ann", "ANN"], ""],
      ["cy", ["Bo", "Ann"], ""],
      ["  ", ["Bo", "  "], ""],
      [null, ["Bo", ""], ""],
    ] as const) {
      const { api } = server(() => league(...names));
      render(form({ api, setup: inSleeper("1"), user }));
      expect((await teamBox()).value).toBe(team);
      expect(startButton().getAttribute("data-waiting")).toBe(String(team === ""));
      cleanup();
    }
  });

  it("names the league only when the address did", async () => {
    const { api } = server(() => league("Ann"));
    render(form({ api, league: "123456789" }));
    await screen.findByText("From your link.");
    cleanup();
    render(form({ api, setup: inSleeper("123456789") }));
    await teamBox();
    expect(screen.queryByText("From your link.")).toBeNull();
  });

  it("comes back with the spot chosen before signing in, and Random when it is too high", () => {
    const { api } = server(() => ({ status: 200 }));
    const back = (chosen: number | null) => {
      cleanup();
      const tab = new Tab();
      saveKept(tab, { settings: DEFAULT_SETTINGS, byHand: false, spot: chosen });
      render(form({ api, tab, setup: { ...DEFAULT_SETUP, teams: 10, slot: 4 } }));
      return spot()?.value;
    };
    expect(back(7)).toBe("7");
    expect(back(0)).toBe("0");
    expect(back(null)).toBe("4");
    expect(back(12)).toBe("0");
  });

  it("starts over with another league, and tells the drawn board each change", () => {
    const onSpot = vi.fn();
    const { api } = server(() => ({ status: 200, body: [] }));
    const typed = (extra: Partial<LeagueSetup>) =>
      form({ api, onSpot, setup: { ...DEFAULT_SETUP, teams: 10, slot: 4, ...extra } });
    const { rerender } = render(typed({}));
    tapSpot(9);
    rerender(typed({ teams: 12 }));
    expect(spot()?.value).toBe("9");
    rerender(typed({ slot: 5 }));
    expect(spot()?.value).toBe("5");
    return waitFor(() =>
      expect(onSpot).toHaveBeenLastCalledWith(
        expect.objectContaining({ teams: 10, linear: false, value: 5 }),
      ),
    ).then(() => {
      choose("I enter every pick");
      return waitFor(() => expect(spot()?.value).toBe("5"));
    });
  });

  it("shows the grade each spot got last time in a draft like this one", () => {
    const { api } = server(() => ({ status: 200 }));
    const setup = { ...DEFAULT_SETUP, teams: 10, slot: 4 };
    const kind = kindOfSettings(settingsFromSetup(setup));
    const past = [
      { slot: 4, grade: "A", kind },
      { slot: 2, grade: "C", kind },
      { slot: 3, grade: "D", kind: "other" },
    ] as unknown as readonly PastDraft[];
    render(form({ api, setup, past }));
    expect(spotNames().slice(0, 5)).toEqual([
      "Random spot",
      "Spot 1",
      "Spot 2, last time C",
      "Spot 3",
      "Spot 4, yours, last time A",
    ]);
  });
});

describe("the drawn board of the first rounds", () => {
  const drawn = (setup: Partial<LeagueSetup>, offer: SpotOffer | null = null) => {
    cleanup();
    const { container } = render(
      <SpotBoard setup={{ ...DEFAULT_SETUP, ...setup }} offer={offer} />,
    );
    return {
      container,
      words: container.querySelector("p")?.textContent,
      yours: [...container.querySelectorAll('[data-yours="true"]')].map((s) => s.textContent),
      cells: [...container.querySelectorAll<HTMLElement>(".otp-spot-grid span")],
    };
  };

  it("goes back and forth, or the same way every round in a linear draft", () => {
    expect(drawn({ teams: 10, slot: 3 })).toMatchObject({
      words: "Your picks: 3, 18, 23, 38, 43",
      yours: ["3", "18", "23", "38", "43"],
    });
    expect(drawn({ teams: 10, slot: 3, linear: true }).words).toBe("Your picks: 3, 13, 23, 33, 43");
    expect(drawn({ teams: 10, slot: 10 }).words).toBe("Your picks: 10, 11, 30, 31, 50");
  });

  it("asks for the spot where it can be set, and draws none for an auction", () => {
    expect(drawn({ teams: 10, slot: 0 }).words).toBe(
      "Set your draft spot in your league to see your picks.",
    );
    expect(drawn({ teams: 10, slot: 11 }).yours).toEqual([]);
    expect(drawn({ auction: true, slot: 3 }).container.textContent).toBe("");
  });

  it("follows the form's choice, and a click chooses only when there is one", () => {
    const choosing = vi.fn();
    const offer = { teams: 8, linear: false, value: 2, choose: choosing };
    const live = drawn({ teams: 12, slot: 5, auction: true }, offer);
    expect(live.words).toBe("Your picks: 2, 15, 18, 31, 34");
    fireEvent.click(live.cells[5 * 5 + 1]!); // the second pick of spot 6
    expect(choosing).toHaveBeenCalledWith(6);
    expect(drawn({ teams: 8, slot: 0 }, { ...offer, value: 0 }).words).toBe(
      "Choose a draft spot to see your picks.",
    );
    // A spot the league's own order names is drawn, and no other can be pressed.
    const fixed = drawn({ teams: 8, slot: 0 }, { ...offer, choose: null });
    expect(fixed.words).toBe("Your picks: 2, 15, 18, 31, 34");
    fireEvent.click(fixed.cells[0]!);
    expect(choosing).toHaveBeenCalledTimes(1);
  });
});

describe("the card under the league strip (#3155)", () => {
  const sleeper: LeagueSetup = {
    ...DEFAULT_SETUP,
    source: { kind: "sleeper", id: "42", name: "Sunday Crew" },
  };

  it("leaves its title unsaid only when the strip names that very league", () => {
    expect(namedAbove({ kind: "sleeper", id: "42" }, sleeper)).toBe(true);
    expect(namedAbove({ kind: "sleeper", id: "43" }, sleeper)).toBe(false);
    expect(namedAbove({ kind: "settings" }, DEFAULT_SETUP)).toBe(false);
  });
});
