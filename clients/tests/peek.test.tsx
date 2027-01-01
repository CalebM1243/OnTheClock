import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FrontPage } from "../src/dashboard/front/FrontPage";
import {
  isStranger,
  peekHash,
  peekHref,
  peekLeagueOf,
  peekOf,
} from "../src/dashboard/front/stranger";
import { Peek } from "../src/dashboard/front/Peek";
import { keptName, typedProblem } from "../src/dashboard/front/peek-name";
import { NOTHING_EARLY, takeEarly, type Early } from "../src/dashboard/front/early";
import { PeekCard } from "../src/dashboard/front/peek-card";
import * as words from "../src/dashboard/front/peek-words";
import { clearSavedLeague, FRONT_PEEK_KEY, SAVED_LEAGUE_KEYS } from "../src/site/saved-league";
import { LEAGUE, league, matchups, ME, world, type World } from "./peek-kit";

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

/** The box with a card that asks the made-up Sleeper. */
function box(made: World, store = new Store()): Store {
  render(
    <Peek
      store={store}
      load={() => Promise.resolve((props) => <PeekCard {...props} fetch={made.fetch} />)}
    >
      <p>the way in</p>
    </Peek>,
  );
  return store;
}

function ask(name: string): void {
  fireEvent.input(screen.getByLabelText(words.PEEK_LABEL), { target: { value: name } });
  fireEvent.click(screen.getByRole("button", { name: words.PEEK_BUTTON }));
}

describe("a week nobody has a point in", () => {
  it("shows the two teams and the faces, and no zeros", async () => {
    box(world({ [`/league/${LEAGUE}/matchups/6`]: matchups(6, [0, 0, 0, 0]) }));
    ask("me_myself");
    const week = await screen.findByRole("region", { name: "Week 6" });
    expect(week.textContent).toContain(words.NOW_WAITING);
    expect(week.textContent).not.toContain("0.0");
    expect(within(week).getAllByRole("listitem").length).toBeGreaterThan(0);
  });

  it("shows both scores once one side has points", async () => {
    box(world({ [`/league/${LEAGUE}/matchups/6`]: matchups(6, [0, 12, 0, 0]) }));
    ask("me_myself");
    const week = await screen.findByRole("region", { name: "Week 6" });
    expect(week.textContent).toContain("12.0");
    expect(week.textContent).not.toContain(words.NOW_WAITING);
  });
});

describe("what was typed", () => {
  it("takes a username, with or without @", () => {
    expect(typedProblem("me_myself")).toBeNull();
    expect(typedProblem(" @me_myself ")).toBeNull();
  });

  it("says what is wrong with anything else", () => {
    expect(typedProblem("")).toBe("Enter your Sleeper username.");
    expect(typedProblem("me@example.com")).toBe("That's an email, not a username.");
    expect(typedProblem("My Team Name")).toMatch(/no spaces/);
    expect(typedProblem("https://fantasy.espn.com/football/league?leagueId=1")).toBe(
      words.ESPN_TYPED,
    );
    expect(typedProblem("sleeper.com/leagues/123")).toBe(words.LINK_TYPED);
  });
});

describe("See your league", () => {
  it("asks nothing of Sleeper until somebody asks", () => {
    const made = world();
    box(made);
    expect(made.asked).toEqual([]);
    expect(screen.queryByText(words.BRIDGE_TITLE)).toBeNull();
  });

  it("draws the visitor's own league from Sleeper's numbers", async () => {
    const made = world();
    box(made);
    ask("@me_myself");
    expect(await screen.findByRole("heading", { name: "Your season so far" })).toBeTruthy();
    expect(screen.getByText("Test League")).toBeTruthy();
    expect(await screen.findByText("2nd of 4")).toBeTruthy();
    expect(screen.getAllByText("2-2-1").length).toBeTruthy();
    expect(screen.getByText("525.0 points, the most in the league.")).toBeTruthy();
    expect(
      screen.getByText(/Against every team, every week: 11-3-1, the best in the league\./),
    ).toBeTruthy();
    expect(screen.getByText("Your schedule cost you about 1.3 wins.")).toBeTruthy();
    expect(
      screen.getByText(/76 points left on your bench\. The league average is 40\./),
    ).toBeTruthy();
    expect(
      screen.getByText("Best week: week 3, 130.0 points. You had the league's top score twice."),
    ).toBeTruthy();
    // This week's game, and the starters without the empty spot.
    const now = screen.getByRole("region", { name: "Week 6" });
    expect(within(now).getByText("40.0")).toBeTruthy();
    expect(within(now).getByText("30.0")).toBeTruthy();
    expect(within(now).getByText("SFLX")).toBeTruthy();
    expect(within(now).getAllByRole("listitem")).toHaveLength(3);
    // The chart is a picture with its numbers in words.
    expect(
      screen.getByRole("img", { name: "Your score each week, 5 weeks. Won 2 of 5." }),
    ).toBeTruthy();
    // What Handcuff adds, then the page's own way in.
    expect(screen.getByRole("heading", { name: words.BRIDGE_TITLE })).toBeTruthy();
    expect(screen.getByText("the way in")).toBeTruthy();
  });

  it("shows who is still in for a guillotine league, not a record of 0-0", async () => {
    const made = world({
      [`/user/${ME}/leagues/nfl/2026`]: [league({ settings: { type: 3, last_scored_leg: 5 } })],
    });
    box(made);
    ask("me_myself");
    expect(await screen.findByText("Still in")).toBeTruthy();
    expect(screen.getByText("Teams left")).toBeTruthy();
    expect(screen.getByText("4 of 4")).toBeTruthy();
    expect(screen.queryByText("Record")).toBeNull();
    // Without matchups there is no opponent's line to explain.
    cleanup();
    const alone = world({
      [`/user/${ME}/leagues/nfl/2026`]: [league({ settings: { type: 3, last_scored_leg: 5 } })],
      ...Object.fromEntries(
        [1, 2, 3, 4, 5, 6].map((week) => [
          `/league/${LEAGUE}/matchups/${week}`,
          matchups(week).map((entry) => ({ ...entry, matchup_id: null })),
        ]),
      ),
    });
    box(alone);
    ask("me_myself");
    expect(await screen.findByText(words.SCORES_KEY)).toBeTruthy();
    expect(screen.getByRole("img", { name: "Your score each week, 5 weeks." })).toBeTruthy();
  });

  it("asks only Sleeper, and never our own server", async () => {
    const made = world();
    const ours = vi.fn();
    vi.stubGlobal("fetch", ours);
    box(made);
    ask("me_myself");
    await screen.findByText("2nd of 4");
    expect(ours).not.toHaveBeenCalled();
    expect(made.asked).toContain("/user/me_myself");
    vi.unstubAllGlobals();
  });

  it("loads pictures only from Sleeper's picture server, by checked ids", async () => {
    const made = world();
    box(made);
    ask("me_myself");
    await screen.findByText("2nd of 4");
    const sources = [...document.querySelectorAll("img")].map((img) => img.getAttribute("src"));
    expect(sources.length).toBeGreaterThan(0);
    for (const src of sources)
      expect(src).toMatch(
        /^https:\/\/sleepercdn\.com\/(avatars\/thumbs|content\/nfl\/players\/thumb)\/[A-Za-z0-9_]+(\.jpg)?$/,
      );
  });

  it("draws names typed by strangers as plain text", async () => {
    const made = world({
      [`/user/${ME}/leagues/nfl/2026`]: [league({ name: "<img src=x onerror=alert(1)>" })],
    });
    box(made);
    ask("me_myself");
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    expect(document.querySelector("img[src='x']")).toBeNull();
  });

  it("keeps the name for after sign-in once leagues were found, and not before", async () => {
    const made = world();
    const store = box(made);
    ask("nobody_here");
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      words.PROBLEM_WORDS["unknown-user"],
    );
    expect(store.data.has(FRONT_PEEK_KEY)).toBe(false);
    ask("me_myself");
    await screen.findByText("2nd of 4");
    expect(store.data.get(FRONT_PEEK_KEY)).toBe("me_myself");
    // It is not one of the keys that end a stranger's front page, and it is forgotten on sign-out.
    expect(SAVED_LEAGUE_KEYS).not.toContain(FRONT_PEEK_KEY);
    expect(isStranger(store, "")).toBe(true);
    // Sent from the League page, where the typed name was saved: still the front page...
    store.setItem("ontheclock.league.sleeperUser", "me_myself");
    expect(isStranger(store, "")).toBe(true);
    store.setItem("ontheclock.league.v1", "{}");
    expect(isStranger(store, "")).toBe(false);
    expect(isStranger(store, "", "#peek=me_myself")).toBe(true);
    expect(isStranger(store, "", "#peek=")).toBe(false);
    expect(peekHref(" a b/c ")).toBe("/app/#peek=a%20b%2Fc");
    // The name rides after the #, which a browser never sends to a server.
    expect(peekOf("#peek=a%20b%2Fc")).toBe("a b/c");
    expect(peekOf("#peek=%E0%A4%A")).toBe("");
    expect(peekOf("#week")).toBe("");
    expect(peekOf("")).toBe("");
    // ...but never for someone with a key or a sign-in seen here.
    store.setItem("ontheclock.dashboard.v1", "{}");
    expect(isStranger(store, "", "#peek=me_myself")).toBe(false);
    store.removeItem("ontheclock.dashboard.v1");
    clearSavedLeague(store, null);
    expect(store.data.has(FRONT_PEEK_KEY)).toBe(false);
  });

  it("puts a kept name back in the box, and ignores a kept value that is not a name", () => {
    const store = new Store();
    store.setItem(FRONT_PEEK_KEY, "me_myself");
    box(world(), store);
    expect(screen.getByLabelText(words.PEEK_LABEL)).toHaveProperty("value", "me_myself");
    store.setItem(FRONT_PEEK_KEY, "<script>");
    expect(keptName(store)).toBe("");
    store.fail = true;
    expect(keptName(store)).toBe("");
  });

  it("works with storage switched off", async () => {
    const store = new Store();
    store.fail = true;
    box(world(), store);
    ask("me_myself");
    expect(await screen.findByText("2nd of 4")).toBeTruthy();
  });

  it("says what is wrong with the name without asking Sleeper", () => {
    const made = world();
    box(made);
    ask("me@example.com");
    expect(screen.getByRole("alert").textContent).toBe("That's an email, not a username.");
    expect(made.asked).toEqual([]);
  });

  it("says so when the name has no leagues in either season", async () => {
    box(world({ [`/user/${ME}/leagues/nfl/2026`]: [] }));
    ask("me_myself");
    expect((await screen.findByRole("alert")).textContent).toBe(
      "me_myself has no Sleeper leagues this season or last.",
    );
    expect(screen.queryByText(words.BRIDGE_TITLE)).toBeNull();
  });

  it("says so when Sleeper cannot be reached, for the name and for the league", async () => {
    box(world({ "/state/nfl": new Error("down") }));
    ask("me_myself");
    expect((await screen.findByRole("alert")).textContent).toBe(words.PROBLEM_WORDS.offline);
    cleanup();
    box(world({ [`/league/${LEAGUE}/rosters`]: 503 }));
    ask("me_myself");
    expect((await screen.findByRole("alert")).textContent).toBe(words.PROBLEM_WORDS.busy);
    expect(screen.queryByText(words.BRIDGE_TITLE)).toBeNull();
  });

  it("lets someone with several leagues choose between them", async () => {
    const other = "444444444444444444";
    const made = world({
      [`/user/${ME}/leagues/nfl/2026`]: [
        league(),
        league({ league_id: other, name: "Second League", status: "pre_draft" }),
      ],
      "/draft/333333333333333333": {
        status: "pre_draft",
        type: "snake",
        start_time: null,
        settings: { teams: 10, rounds: 16 },
        draft_order: { [ME]: 3 },
      },
    });
    box(made);
    ask("me_myself");
    await screen.findByText("2nd of 4");
    const chips = within(screen.getByRole("group", { name: "Your leagues" })).getAllByRole(
      "button",
    );
    expect(chips.map((chip) => chip.getAttribute("aria-pressed"))).toEqual(["true", "false"]);
    fireEvent.click(chips[1] as HTMLElement);
    expect(await screen.findByRole("heading", { name: "Your draft" })).toBeTruthy();
    expect(await screen.findByText("No date yet")).toBeTruthy();
    expect(screen.getByText("Snake draft, 16 rounds, 10 teams.")).toBeTruthy();
    expect(screen.getByText("You pick 3rd.")).toBeTruthy();
    expect(screen.getByText(/On draft night Handcuff sits beside your draft/)).toBeTruthy();
    expect(made.asked.filter((path) => path.startsWith(`/league/${other}/matchups`))).toEqual([]);
  });

  it("has no chooser for a single league", async () => {
    box(world());
    ask("me_myself");
    await screen.findByText("2nd of 4");
    expect(screen.queryByRole("group", { name: "Your leagues" })).toBeNull();
  });

  it("says so when the visitor has no team in the league", async () => {
    box(world({ [`/league/${LEAGUE}/rosters`]: [] }));
    ask("me_myself");
    expect(await screen.findByText(words.PEEK_NO_TEAM)).toBeTruthy();
  });

  it("shows a labelled sample league without asking anybody", async () => {
    const made = world();
    box(made);
    fireEvent.click(screen.getByRole("button", { name: words.PEEK_SAMPLE }));
    expect(await screen.findByText(words.PEEK_SAMPLE_NOTE)).toBeTruthy();
    expect(screen.getByText("6th of 12")).toBeTruthy();
    // The sample card goes on to the whole app on a made-up league (#2533).
    const walk = screen.getByRole("link", { name: words.WALK_SAMPLE });
    expect(walk.getAttribute("href")).toBe("sample/");
    expect(screen.getByText(/Your schedule cost you about 2\.4 wins\./)).toBeTruthy();
    expect(made.asked).toEqual([]);
    // The sample's own button goes once it is showing; a real name replaces the sample.
    expect(screen.queryByRole("button", { name: words.PEEK_SAMPLE })).toBeNull();
    ask("me_myself");
    expect(await screen.findByText("2nd of 4")).toBeTruthy();
    expect(screen.queryByText(words.PEEK_SAMPLE_NOTE)).toBeNull();
    expect(screen.queryByRole("link", { name: words.WALK_SAMPLE })).toBeNull();
  });

  it("shows the league of a name handed over in the address at once", async () => {
    const made = world();
    render(
      <Peek
        store={new Store()}
        first=" @me_myself "
        load={() => Promise.resolve((props) => <PeekCard {...props} fetch={made.fetch} />)}
      />,
    );
    expect(screen.getByLabelText(words.PEEK_LABEL)).toHaveProperty("value", "me_myself");
    expect(await screen.findByText("2nd of 4")).toBeTruthy();
  });

  it("lists every team's schedule luck, and shows the season of the team tapped", async () => {
    box(world());
    ask("me_myself");
    await screen.findByText("2nd of 4");
    const table = screen.getByRole("region", { name: words.LUCK_TITLE });
    const rows = within(table).getAllByRole("button");
    expect(rows).toHaveLength(4);
    const mine = rows.filter((row) => row.getAttribute("aria-current") === "true");
    expect(mine.map((row) => row.textContent)).toEqual([expect.stringContaining("My Team")]);
    expect(mine[0]?.textContent).toContain("2-2-1");
    expect(mine[0]?.textContent).toContain("−1.3");
    // A leaguemate who opened a shared link taps their own team: the card is theirs.
    fireEvent.click(within(table).getByRole("button", { name: /^third: / }));
    expect(await screen.findByText("1st of 4")).toBeTruthy();
    expect(screen.queryByText("2nd of 4")).toBeNull();
    const now = within(screen.getByRole("region", { name: words.LUCK_TITLE })).getAllByRole(
      "button",
    );
    expect(
      now.filter((row) => row.getAttribute("aria-current") === "true").map((r) => r.textContent),
    ).toEqual([expect.stringContaining("third")]);
  });

  it("goes back to the visitor's own team when another league is chosen", async () => {
    const other = "444444444444444444";
    const made = world({
      [`/user/${ME}/leagues/nfl/2026`]: [league(), league({ league_id: other, name: "Two" })],
    });
    for (const [path, answer] of Object.entries(made.routes))
      if (path.startsWith(`/league/${LEAGUE}/`)) made.routes[path.replace(LEAGUE, other)] = answer;
    box(made);
    ask("me_myself");
    await screen.findByText("2nd of 4");
    fireEvent.click(screen.getByRole("button", { name: /^third: / }));
    await screen.findByText("1st of 4");
    fireEvent.click(screen.getByRole("button", { name: "Two" }));
    expect(await screen.findByText("2nd of 4")).toBeTruthy();
  });

  it("opens on the league a shared link names, when the name has it", async () => {
    const other = "444444444444444444";
    const made = world({
      [`/user/${ME}/leagues/nfl/2026`]: [
        league(),
        league({ league_id: other, name: "Second League", status: "pre_draft" }),
      ],
    });
    const load = (): Promise<typeof PeekCard> =>
      Promise.resolve((props) => <PeekCard {...props} fetch={made.fetch} />);
    render(<Peek store={new Store()} first="me_myself" firstLeague={other} load={load} />);
    expect(await screen.findByRole("heading", { name: "Your draft" })).toBeTruthy();
    expect(made.asked).not.toContain(`/league/${LEAGUE}/rosters`);
    cleanup();
    // A league the name does not have: their first league, as without a link.
    render(<Peek store={new Store()} first="me_myself" firstLeague="555" load={load} />);
    expect(await screen.findByText("2nd of 4")).toBeTruthy();
  });

  it("writes and reads the shared link's address", () => {
    expect(peekHash("me_myself", LEAGUE)).toBe(`#peek=me_myself&league=${LEAGUE}`);
    expect(peekOf(`#peek=me_myself&league=${LEAGUE}`)).toBe("me_myself");
    expect(peekLeagueOf(`#peek=me_myself&league=${LEAGUE}`)).toBe(LEAGUE);
    expect(peekLeagueOf("#peek=me_myself")).toBe("");
    expect(peekLeagueOf("#peek=me_myself&league=<script>")).toBe("");
    expect(peekLeagueOf(`#league=${LEAGUE}`)).toBe("");
  });

  describe("sharing", () => {
    const link = `${location.origin}${location.pathname}#peek=me_myself&league=${LEAGUE}`;
    afterEach(() => {
      vi.unstubAllGlobals();
      history.replaceState(null, "", location.pathname);
    });

    async function shown(): Promise<HTMLElement> {
      box(world());
      ask("me_myself");
      await screen.findByText("2nd of 4");
      return screen.getByRole("button", { name: words.SHARE_BUTTON });
    }

    it("copies a link to this league where there is no share sheet, and says so", async () => {
      const writeText = vi.fn(() => Promise.resolve());
      vi.stubGlobal("navigator", { clipboard: { writeText } });
      fireEvent.click(await shown());
      expect(await screen.findByText(words.SHARE_COPIED)).toBeTruthy();
      expect(writeText).toHaveBeenCalledWith(link);
      // The page's own address is that link now, so a reload shows the same card.
      expect(location.hash).toBe(`#peek=me_myself&league=${LEAGUE}`);
    });

    it("uses the phone's share sheet where there is one, and says nothing when it is closed", async () => {
      const closed = Object.assign(new Error("closed"), { name: "AbortError" });
      const share = vi.fn(() => Promise.reject(closed));
      const writeText = vi.fn();
      vi.stubGlobal("navigator", { share, clipboard: { writeText } });
      fireEvent.click(await shown());
      await waitFor(() => expect(share).toHaveBeenCalledTimes(1));
      expect(share).toHaveBeenCalledWith({ text: words.shareText("Test League"), url: link });
      expect(writeText).not.toHaveBeenCalled();
      expect(screen.queryByText(words.SHARE_FAILED)).toBeNull();
      expect(screen.queryByText(words.SHARE_COPIED)).toBeNull();
    });

    it("says so when the link cannot be copied", async () => {
      vi.stubGlobal("navigator", {
        clipboard: { writeText: () => Promise.reject(new Error("not allowed")) },
      });
      fireEvent.click(await shown());
      expect(await screen.findByText(words.SHARE_FAILED)).toBeTruthy();
    });

    it("offers no link for the sample league, or before a league shows", async () => {
      box(world({ [`/league/${LEAGUE}/rosters`]: 503 }));
      ask("me_myself");
      await screen.findByRole("alert");
      expect(screen.queryByRole("button", { name: words.SHARE_BUTTON })).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: words.PEEK_SAMPLE }));
      await screen.findByText(words.PEEK_SAMPLE_NOTE);
      expect(screen.queryByRole("button", { name: words.SHARE_BUTTON })).toBeNull();
      expect(screen.getByRole("region", { name: words.LUCK_TITLE })).toBeTruthy();
    });
  });

  it("ignores a handed-over name that cannot be a username", () => {
    const made = world();
    const load = vi.fn();
    const store = new Store();
    store.setItem(FRONT_PEEK_KEY, "kept_name");
    render(<Peek store={store} first="https://evil.example/<script>" load={load} />);
    expect(load).not.toHaveBeenCalled();
    expect(made.asked).toEqual([]);
    expect(screen.getByLabelText(words.PEEK_LABEL)).toHaveProperty("value", "kept_name");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("tries the card's download once more, then says so", async () => {
    const load = vi
      .fn()
      .mockRejectedValueOnce(new Error("offline"))
      .mockRejectedValueOnce(new Error("offline"));
    render(<Peek store={new Store()} load={load} />);
    ask("me_myself");
    expect((await screen.findByRole("alert")).textContent).toMatch(/Couldn't load/);
    expect(load).toHaveBeenCalledTimes(2);
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: words.PEEK_BUTTON }).getAttribute("aria-busy"),
      ).toBe("false"),
    );
  });
});

describe("the front page", () => {
  it("offers the box before any sign-in, to invited and uninvited alike", () => {
    for (const google of [true, false]) {
      render(
        <FrontPage
          account={{ google, signedIn: false, signup: "invite", frontResults: false }}
          phone
          picture="p.jpg"
          onKey={vi.fn()}
          store={new Store()}
        />,
      );
      const field = screen.getByLabelText(words.PEEK_LABEL);
      expect(field.getAttribute("placeholder")).toBe(words.PEEK_FIELD);
      expect(screen.getByText(words.PEEK_PROMISE)).toBeTruthy();
      cleanup();
    }
  });
});

describe("before the page's code was here", () => {
  const early = (over: Partial<Early>): Early => ({
    typed: "",
    pressed: null,
    focused: false,
    ...over,
  });
  const boxWith = (
    made: World,
    props: Partial<Parameters<typeof Peek>[0]>,
    store = new Store(),
  ) => {
    render(
      <Peek
        store={store}
        load={() => Promise.resolve((card) => <PeekCard {...card} fetch={made.fetch} />)}
        {...props}
      />,
    );
    return store;
  };
  /** The first drawing: the box and its button, then the sample's button, unless `bare`. */
  const drawn = (bare = false): HTMLElement => {
    const host = document.createElement("main");
    render(
      <div data-boot>
        {bare ? null : (
          <>
            <div class="otf-peek-row">
              <input id="otf-peek-name" />
              <button type="button">See</button>
            </div>
            <button type="button" class="otf-peek-sample">
              Sample
            </button>
          </>
        )}
      </div>,
      { container: document.body.appendChild(host) },
    );
    return host;
  };

  it("reads what was typed and pressed off the first drawing", () => {
    const host = drawn();
    const field = host.querySelector("input")!;
    expect(takeEarly(host)).toEqual(early({}));
    field.value = "me_myself";
    field.focus();
    expect(takeEarly(host)).toEqual(early({ typed: "me_myself", focused: true }));
    field.setAttribute("data-pressed", "");
    expect(takeEarly(host).pressed).toBe("name");
    field.removeAttribute("data-pressed");
    host.querySelector("button")!.setAttribute("data-pressed", "");
    expect(takeEarly(host).pressed).toBe("name");
    host.querySelector(".otf-peek-sample")!.setAttribute("data-pressed", "");
    expect(takeEarly(host).pressed).toBe("sample");
    expect(takeEarly(drawn(true))).toEqual(NOTHING_EARLY);
    expect(takeEarly(document.createElement("main"))).toEqual(NOTHING_EARLY);
  });

  it("keeps a half-typed name, with the cursor behind it, and asks nothing", () => {
    const made = world();
    const store = new Store();
    store.setItem(FRONT_PEEK_KEY, "older");
    boxWith(made, { early: early({ typed: "me_my", focused: true }) }, store);
    const field = screen.getByLabelText<HTMLInputElement>(words.PEEK_LABEL);
    expect(field.value).toBe("me_my");
    expect(document.activeElement).toBe(field);
    expect(field.selectionStart).toBe(5);
    expect(made.asked).toEqual([]);
  });

  it("does what was pressed", async () => {
    boxWith(world(), { early: early({ typed: "@me_myself", pressed: "name" }) });
    expect(await screen.findByText("2nd of 4")).toBeTruthy();
    cleanup();
    boxWith(world(), { early: early({ pressed: "name" }) });
    expect(screen.getByRole("alert").textContent).toBe("Enter your Sleeper username.");
    cleanup();
    boxWith(world(), { early: early({ pressed: "sample" }) });
    expect(await screen.findByText(words.PEEK_SAMPLE_NOTE)).toBeTruthy();
  });

  it("does not keep the name in a leaguemate's shared link, but keeps the visitor's own", async () => {
    const made = world({
      "/user/friend": { user_id: ME, display_name: "friend" },
    });
    const store = boxWith(made, { first: "friend", firstLeague: LEAGUE });
    await screen.findByText("2nd of 4");
    expect(store.data.has(FRONT_PEEK_KEY)).toBe(false);
    ask("me_myself");
    await waitFor(() => expect(store.data.get(FRONT_PEEK_KEY)).toBe("me_myself"));
  });

  it("sends an ESPN person to the page about the extension", () => {
    boxWith(world(), {});
    expect(screen.getByRole("link", { name: words.PEEK_ESPN }).getAttribute("href")).toBe(
      "extension/",
    );
    ask("https://fantasy.espn.com/football/league?leagueId=1");
    expect(screen.getByRole("alert").textContent).toContain(words.PEEK_ESPN);
  });
});
