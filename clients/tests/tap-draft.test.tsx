/** The draft page, Practice, Rewind, Handcuffs and Scouting open the player view from their
 * players too (issue #2001), with what each page already holds and no request. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { buildView } from "../src/core/view";
import { LiveGrid } from "../src/dashboard/LiveGrid";
import { HandcuffsPage } from "../src/handcuffs/HandcuffsPage";
import { DraftPlayers } from "../src/player/draft-players";
import { PlayerList } from "../src/practice/Board";
import { PastDrafts } from "../src/practice/Past";
import type { PastDraft } from "../src/practice/past-list";
import { Report } from "../src/scouting/ScoutingApp";
import { Panel } from "../src/ui/Panel";
import type { DraftPick, DraftSnapshot, ScoutingReport } from "../src/core/api.gen";
import { PlayerOpener } from "../src/player/Tap";
import { NOW, demoState } from "./helpers";
import REPORT_JSON from "./fixtures/scouting-report.json";

const fetched = vi.fn(() => Promise.reject(new Error("the view must not ask the server")));
beforeEach(() => vi.stubGlobal("fetch", fetched));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  expect(fetched).not.toHaveBeenCalled();
});

const manager = (slot: number) => ({
  platformId: `m${slot}`,
  displayName: null,
  teamName: `Team name ${slot}`,
  draftSlot: slot,
  userId: null,
  hasAccount: null,
  division: null,
});

function pick(pickNo: number, teams: number, over: Partial<DraftPick> = {}): DraftPick {
  const round = Math.ceil(pickNo / teams);
  const inRound = pickNo - (round - 1) * teams;
  const slot = round % 2 === 1 ? inRound : teams + 1 - inRound;
  return {
    pickNo,
    round,
    roundPick: inRound,
    draftSlot: slot,
    manager: manager(slot),
    player: {
      name: `Player Number${pickNo}`,
      position: "RB",
      playerKey: "sleeper:none",
      nflTeam: null,
    },
    isKeeper: false,
    auctionAmount: null,
    ...over,
  } as unknown as DraftPick;
}

function draft(
  picks: readonly DraftPick[],
  { teams = 12, rounds = 15, type = "snake", status = "drafting" } = {},
): DraftSnapshot {
  const slots = Array.from({ length: teams }, (_, i) => i + 1);
  return {
    status,
    picks,
    onTheClock: null,
    turns: [],
    context: {
      settings: { teams, rounds, draftType: type },
      managers: slots.map(manager),
      slotToManagerId: Object.fromEntries(slots.map((s) => [String(s), `m${s}`])),
    },
  } as unknown as DraftSnapshot;
}

const picks = (n: number, teams = 12) => Array.from({ length: n }, (_, i) => pick(i + 1, teams));

const view = () => waitFor(() => screen.getByRole("dialog"));

const panel = (picksMade?: number) => {
  const state = demoState(picksMade === undefined ? {} : { picksMade });
  return (
    <DraftPlayers place="rail">
      <Panel
        view={buildView(state, 7, NOW)}
        onChooseSlot={vi.fn()}
        onRetry={vi.fn()}
        onCollapse={vi.fn()}
        onOpenSettings={vi.fn()}
      />
    </DraftPlayers>
  );
};

/** The button of the one player named inside `part`. */
const face = (part: HTMLElement, name: string) =>
  within(part).getByRole("button", { name: `${name}, player details` });

describe("the draft panel", () => {
  it("opens the best pick with the row's numbers", async () => {
    render(panel());
    fireEvent.click(face(screen.getByLabelText("Best pick now"), "Trey McBride"));
    const sheet = await view();
    expect(sheet.textContent).toContain("Trey McBride");
    expect(sheet.textContent).toContain("Projected");
  });

  it("opens the other options and the who-lasts table", async () => {
    render(panel());
    const options = screen.getByRole("table", { name: "Other options" });
    fireEvent.click(face(options, "Kyren Williams"));
    expect((await view()).textContent).toContain("Kyren Williams");
    cleanup();
    render(panel(26));
    fireEvent.click(screen.getByRole("tab", { name: "Who lasts" }));
    const odds = screen.getByRole("table", { name: "Chance each player is still available" });
    const first = within(odds).getAllByRole("button", { name: /, player details$/ })[0]!;
    fireEvent.click(first);
    expect((await view()).textContent).toContain(first.getAttribute("aria-label")!.split(",")[0]!);
  });

  it("opens a likely pick from its name in the chip", async () => {
    render(panel(26));
    fireEvent.click(screen.getByRole("tab", { name: "Opponents" }));
    fireEvent.click(screen.getAllByRole("button", { name: "Garrett Wilson" })[0]!);
    expect((await view()).textContent).toContain("Garrett Wilson");
  });

  it("leaves a view for the best pick when your turn starts", async () => {
    const { rerender } = render(panel(26));
    fireEvent.click(screen.getByRole("tab", { name: "Who lasts" }));
    const odds = screen.getByRole("table", { name: "Chance each player is still available" });
    fireEvent.click(within(odds).getAllByRole("button", { name: /, player details$/ })[0]!);
    await view();
    rerender(panel());
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(screen.getByRole("tab", { name: "Advice" }));
    await waitFor(() => expect(document.activeElement?.classList.contains("otc-lead")).toBe(true));
  });
});

describe("the draft board", () => {
  it("opens a drafted player from his cell, and stays through a redraw", async () => {
    const snapshot = draft(picks(14, 12), { teams: 12, rounds: 2 });
    const grid = (
      <DraftPlayers place="rail">
        <LiveGrid snapshot={snapshot} slot={2} />
      </DraftPlayers>
    );
    const { container, rerender } = render(grid);
    const name = container.querySelector<HTMLElement>(".otp-cell-name [role=button]")!;
    fireEvent.click(name);
    const sheet = await view();
    expect(sheet.textContent).toContain("Pick1.01");
    rerender(grid);
    expect(screen.getByRole("dialog")).toBe(sheet);
  });
});

describe("practice", () => {
  const free = { playerId: "77", name: "Ann Runner", position: "RB", nflTeam: "DET", adp: 14 };
  const OPEN = { name: "Ann Runner, player details" };

  it("opens a free player from the picture only, and drafts from the button only", async () => {
    const onPick = vi.fn();
    render(
      <DraftPlayers place="left">
        <PlayerList players={[free]} canPick action="Draft" onPick={onPick} teams={12} />
      </DraftPlayers>,
    );
    const picture = screen.getByRole("button", OPEN);
    expect(picture.getAttribute("data-alone")).toBe("true");
    picture.focus();
    expect(document.activeElement).toBe(picture);
    fireEvent.click(picture);
    expect((await view()).textContent).toContain("Usual pick2.02");
    expect(onPick).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Draft Ann Runner" }));
    expect(onPick).toHaveBeenCalledTimes(1);
  });

  it("opens a player of a finished draft", async () => {
    const past = {
      draftId: "practice-1",
      at: 1_798_000_000_000,
      kind: "k",
      label: "12 teams · PPR",
      teams: 12,
      auction: false,
      slot: 2,
      grade: "B+",
      rank: 3,
      playoffs: null,
      helped: 0,
      choices: [],
      team: [{ playerId: "9509", name: "Bo Back", position: "RB", nflTeam: "ATL", at: "1.02" }],
    } satisfies PastDraft;
    render(<PastDrafts past={[past]} onClear={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Bo Back, player details" }));
    expect((await view()).textContent).toContain("Pick1.02");
  });
});

describe("the handcuffs page", () => {
  const row = {
    team: "SEA",
    name: "Seattle Seahawks",
    logo: "sea",
    starter: "Al Able",
    backup: "Bo Baker",
    starterId: "espn:1",
    backupId: null,
    starterSleeperId: null,
    backupSleeperId: null,
  };

  it("opens a back whose id the list has, and leaves the other as words", async () => {
    render(<HandcuffsPage list={{ line: "Today.", teams: [row] }} />);
    expect(screen.queryByRole("button", { name: "Bo Baker" })).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: "Al Able" })[0]!);
    expect((await view()).textContent).toContain("RoleStarter");
  });
});

describe("the scouting report", () => {
  it("opens the likeliest first pick at the end of a manager's row", async () => {
    const report = REPORT_JSON as ScoutingReport;
    const { container } = render(
      <PlayerOpener platform="sleeper">
        <Report report={report} />
      </PlayerOpener>,
    );
    const button = container.querySelector<HTMLElement>(".osc-top button")!;
    expect(button.closest("summary")).toBeNull();
    fireEvent.click(button);
    expect((await view()).textContent).toContain(button.getAttribute("aria-label")!.split(",")[0]!);
  });
});
