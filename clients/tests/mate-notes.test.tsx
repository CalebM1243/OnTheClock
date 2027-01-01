/** A person's own notes on their leaguemates (#3047): written in Scouting, read in a draft
 * and on the cheat sheet, and never in anything others may see. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MatesPage, MatesSwitch, SheetMates } from "../src/cheatsheet/MatesPage";
import type { MateMark, MateNotes, ScoutingReport } from "../src/core/api.gen";
import type { PanelView } from "../src/core/view";
import { MatesBeforeYou } from "../src/mates/BeforeYou";
import { mateLeague } from "../src/mates/load";
import { canAdd, markWords, saidWords, toggled } from "../src/mates/words";
import { ScoutingApp } from "../src/scouting/ScoutingApp";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { MateSaidContext, WithAdvice } from "../src/ui/mate-said";
import { OpponentsTab } from "../src/ui/Opponents";
import { BeforePick } from "../src/ui/Panel";
import { TurnRail } from "../src/ui/Rails";
import REPORT_JSON from "./fixtures/scouting-report.json";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const REPORT = REPORT_JSON as ScoutingReport;
const LEAGUE = "1180208371531350016";
const SERVER = "https://otc.example";
const [first, second] = REPORT.leaguemates;
if (first === undefined || second === undefined) throw new Error("the report has two teams");

const mark = (kind: MateMark["kind"], who: Partial<MateMark> = {}): MateMark => ({
  kind,
  club: null,
  player: null,
  playerId: null,
  ...who,
});
const NONE: MateNotes = { notes: [], questions: [] };
const holding = (managerId: string, note: string, marks: MateMark[] = []): MateNotes => ({
  notes: [{ managerId, name: "Aces", note, marks }],
  questions: [],
});

function memory() {
  const data = new Map<string, string>();
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
}

interface Sent {
  readonly url: string;
  readonly body: unknown;
}

/** Answers the report, and the notes: what is kept, then each of `saves` in turn. */
function serving(kept: MateNotes | number, saves: (MateNotes | number)[] = []) {
  const sent: Sent[] = [];
  const answer = (what: unknown) =>
    Promise.resolve({
      status: typeof what === "number" ? what : 200,
      json: () => Promise.resolve(typeof what === "number" ? {} : what),
    });
  const fetch = vi.fn((url: string, init?: { method?: string; body?: string }) => {
    if (!url.includes("/mate-notes/")) return answer(REPORT);
    if (init?.method !== "PUT") return answer(kept);
    sent.push({ url, body: JSON.parse(init.body ?? "null") });
    return answer(saves.shift() ?? 500);
  });
  return { fetch, sent };
}

function scouting(kept: MateNotes | number, saves: (MateNotes | number)[] = []) {
  const storage = memory();
  saveSetup(storage, { ...DEFAULT_SETUP, source: { kind: "sleeper", id: LEAGUE } });
  const server = serving(kept, saves);
  render(<ScoutingApp serverUrl={SERVER} storage={storage} fetch={server.fetch as never} />);
  return server;
}

const noteOn = (name: string) => screen.findByRole("region", { name: `Your note on ${name}` });

describe("the words", () => {
  it("say each mark and the note in one line", () => {
    expect(markWords(mark("reaches", { club: "DAL" }))).toBe("Always reaches for Cowboys");
    expect(markWords(mark("reaches", { player: "A. Example", playerId: "1" }))).toBe(
      "Always reaches for A. Example",
    );
    expect(saidWords({ marks: [mark("rookies")], note: "Wants Smith" })).toBe(
      "Loves rookies · Wants Smith",
    );
  });

  it("keep at most three marks, and only one about quarterbacks", () => {
    const early = toggled([], mark("qb_early"));
    expect(toggled(early, mark("qb_waits")).map((m) => m.kind)).toEqual(["qb_waits"]);
    const three = [mark("qb_early"), mark("rookies"), mark("site_list")];
    expect(canAdd(three, "reaches")).toBe(false);
    expect(canAdd(three, "qb_waits")).toBe(true);
    expect(toggled(three, mark("reaches", { club: "DAL" }))).toBe(three);
    expect(toggled(three, mark("rookies"))).toHaveLength(2);
  });

  it("know a league only by its site and number", () => {
    expect(mateLeague("espn", "77")).toBe("espn:77");
    expect(mateLeague("typed", "77")).toBeNull();
    expect(mateLeague("sleeper", null)).toBeNull();
  });
});

describe("Scouting", () => {
  it("writes a note with a mark, and shows what the server kept", async () => {
    const kept = holding(first.managerId, "Wants Smith", [mark("reaches", { club: "DAL" })]);
    const { sent } = scouting(NONE, [kept]);
    const place = await noteOn(first.teamName);
    fireEvent.click(within(place).getByRole("button", { name: /Add a note/, hidden: true }));
    fireEvent.input(await within(place).findByLabelText("Only you see this"), {
      target: { value: " Wants Smith " },
    });
    fireEvent.click(within(place).getByText("Always reaches for…"));
    fireEvent.change(within(place).getByLabelText("A club they reach for"), {
      target: { value: "DAL" },
    });
    fireEvent.click(within(place).getByText("Save"));
    await within(place).findByText("Wants Smith");
    expect(within(place).getByText("Always reaches for Cowboys")).toBeTruthy();
    expect(sent).toEqual([
      {
        url: `${SERVER}/api/v1/mate-notes/sleeper%3A${LEAGUE}/teams/${first.managerId}`,
        body: {
          name: first.teamName,
          note: "Wants Smith",
          marks: [mark("reaches", { club: "DAL" })],
        },
      },
    ]);
    // On the closed row too, on a line of its own.
    expect(screen.getByText("Your note: Always reaches for Cowboys · Wants Smith")).toBeTruthy();
  });

  it("keeps what was typed when a save fails, and says so", async () => {
    scouting(NONE, [500]);
    const place = await noteOn(first.teamName);
    fireEvent.click(within(place).getByRole("button", { name: /Add a note/, hidden: true }));
    const box = await within(place).findByLabelText<HTMLTextAreaElement>("Only you see this");
    fireEvent.input(box, { target: { value: "Wants Smith" } });
    fireEvent.click(within(place).getByText("Save"));
    expect((await within(place).findByRole("alert", { hidden: true })).textContent).toMatch(
      /^Not saved\./,
    );
    expect(box.value).toBe("Wants Smith");
  });

  it("removes a note", async () => {
    const { sent } = scouting(holding(first.managerId, "Wants Smith"), [NONE]);
    const place = await noteOn(first.teamName);
    fireEvent.click(within(place).getByRole("button", { name: /Change your note/, hidden: true }));
    fireEvent.click(await within(place).findByText("Remove"));
    await waitFor(() => expect(within(place).queryByText("Wants Smith")).toBeNull());
    expect(sent[0]?.body).toEqual({ name: first.teamName, note: "", marks: [] });
  });

  it("offers nothing to write on when the notes can't be read", async () => {
    scouting(503);
    await screen.findAllByText(first.teamName);
    await waitFor(() => expect(screen.queryByText("Your note")).toBeNull());
  });

  it("asks once whose an old note is, with the guess chosen", async () => {
    const asked: MateNotes = {
      notes: [{ managerId: first.managerId, name: "Old Name", note: "Waits", marks: [] }],
      questions: [
        { id: "0a0b0c0d", name: "Old Name", note: "Waits", marks: [], managerId: first.managerId },
      ],
    };
    const { sent } = scouting(asked, [holding(second.managerId, "Waits")]);
    const card = await screen.findByRole("region", { name: "Whose notes are these now?" });
    const select = within(card).getByRole<HTMLSelectElement>("combobox");
    expect(select.value).toBe(first.managerId);
    fireEvent.change(select, { target: { value: second.managerId } });
    fireEvent.click(within(card).getByText("Keep the note"));
    await waitFor(() => expect(screen.queryByText("Whose notes are these now?")).toBeNull());
    expect(sent[0]?.url).toMatch(/\/questions\/0a0b0c0d$/);
    expect(sent[0]?.body).toEqual({ managerId: second.managerId, name: second.teamName });
  });
});

const opponent = (managerId: string, name: string, beforeMe: boolean) => ({
  managerId,
  name,
  beforeMe,
  onTheClock: false,
  nextPick: "3.08",
  roster: "No picks yet",
  counts: [],
  autopick: null,
  budget: null,
  slot: null,
  presence: "auto",
  saying: false,
  likely: [],
  habits: [],
});
const VIEW = {
  me: {},
  opponents: {
    rows: [opponent("1", "Aces", true), opponent("2", "Bolts", true), opponent("3", "Cubs", false)],
    upcoming: [],
    note: null,
    canSay: false,
    sayProblem: null,
    notStarted: false,
  },
} as unknown as PanelView;
const SAID = new Map([
  ["1", "Wants Smith"],
  ["3", "Loves rookies"],
]);

describe("a draft", () => {
  it("shows the notes on the teams that pick before you", () => {
    const { container } = render(
      <MateSaidContext.Provider value={SAID}>
        <MatesBeforeYou view={VIEW} />
      </MateSaidContext.Provider>,
    );
    expect(container.textContent).toBe("2 teams pick before your next turnAces Wants Smith");
  });

  it("leads the advice while others pick, and stands under it on your turn", () => {
    const said = (mode: string, shown = true) =>
      render(
        <MateSaidContext.Provider value={SAID}>
          <WithAdvice.Provider value={MatesBeforeYou}>
            <BeforePick view={{ ...VIEW, clock: { mode } } as unknown as PanelView} shown={shown}>
              <p>The players</p>
            </BeforePick>
          </WithAdvice.Provider>
        </MateSaidContext.Provider>,
      ).container.textContent;
    expect(said("waiting")).toMatch(/Wants SmithThe players$/);
    expect(said("mine")).toMatch(/^The players.*Wants Smith$/);
    expect(said("waiting", false)).toBe("The players");
  });

  it("shows each team's note in the Opponents list and in the laptop's column", () => {
    const at = (body: preact.JSX.Element) =>
      render(<MateSaidContext.Provider value={SAID}>{body}</MateSaidContext.Provider>).container;
    const list = at(<OpponentsTab opponents={VIEW.opponents} hasMe onSayPresence={undefined} />);
    expect(list.querySelectorAll(".otc-mate-said")).toHaveLength(2);
    const rail = at(<TurnRail opponents={VIEW.opponents} />);
    expect(rail.querySelectorAll(".otc-mate-said")).toHaveLength(2);
  });

  it("shows none where nobody hands them over: the panel in a draft room", () => {
    const { container } = render(
      <>
        <OpponentsTab opponents={VIEW.opponents} hasMe onSayPresence={undefined} />
        <MatesBeforeYou view={VIEW} />
      </>,
    );
    expect(container.querySelector(".otc-mate-said, .otc-mates")).toBeNull();
  });
});

describe("the cheat sheet", () => {
  const sheet = (league: string | null) =>
    render(
      <SheetMates
        server={{ ...serving(holding("1", "Wants Smith")), serverUrl: SERVER, token: "k" }}
        source={{ kind: "espn", id: "77" }}
      >
        <MatesSwitch league={league} />
        <MatesPage league={league} />
      </SheetMates>,
    );

  it("prints them only when chosen", async () => {
    sheet("77");
    const choose = await screen.findByLabelText("Print my notes on leaguemates");
    expect(screen.queryByText("Wants Smith")).toBeNull();
    fireEvent.click(choose);
    expect(screen.getByText("Wants Smith")).toBeTruthy();
  });

  it("leaves them off the sheet of another league's draft", async () => {
    sheet("78");
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByLabelText("Print my notes on leaguemates")).toBeNull();
  });
});
