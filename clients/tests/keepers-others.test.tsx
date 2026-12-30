import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { EveryoneOut, KeptPlayer } from "../src/core/api.gen";
import { saveRemembered, loadRemembered } from "../src/dashboard/remembered";
import { Others, ruleLine, saidOf, type OthersProps } from "../src/keepers/Others";
import type { KeepersFetch } from "../src/keepers/load";
import { saveChoice } from "../src/league/load";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";

afterEach(cleanup);

const LEAGUE = "1180000000000000001";

function store(): { getItem(k: string): string | null; setItem(k: string, v: string): void } {
  const map = new Map<string, string>();
  return { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => void map.set(k, v) };
}

function kept(name: string, extra: Partial<KeptPlayer> = {}): KeptPlayer {
  return {
    playerId: name,
    name,
    position: "RB",
    team: "KC",
    round: 9,
    price: null,
    named: false,
    likely: "likely",
    ...extra,
  };
}

const OUT: EveryoneOut = {
  leagueName: "Office",
  draftType: "snake",
  maxKeepers: 3,
  final: false,
  costSeason: "2026",
  roundsEarlier: 0,
  teams: [
    { name: "My Team", mine: true, noCost: 0, keepers: [kept("Mine Only")] },
    {
      name: "The Rivals",
      mine: false,
      noCost: 1,
      keepers: [kept("Ann Named", { named: true, likely: null }), kept("Bo Guess")],
    },
    { name: "The Empty", mine: false, noCost: 0, keepers: [] },
  ],
  back: [{ playerId: "9", name: "Cy Free", position: "WR", team: "KC", pick: 4 }],
  picksFrom: "sleeper",
};

function show(answers: EveryoneOut[], extra: Partial<OthersProps> = {}) {
  const storage = store();
  saveChoice(storage, { leagueId: LEAGUE, username: "someone", name: "Office" });
  saveRemembered(storage, { ...loadRemembered(storage), token: "k".repeat(24) });
  const asked: string[] = [];
  const fetchFn: KeepersFetch = (url) => {
    asked.push(url);
    const body = answers[Math.min(asked.length, answers.length) - 1];
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };
  const setup: LeagueSetup = {
    ...DEFAULT_SETUP,
    source: { kind: "sleeper", id: LEAGUE, name: "Office" },
  };
  const props: OthersProps = {
    serverUrl: "https://otc.example",
    storage,
    fetch: fetchFn,
    token: "k".repeat(24),
    setup,
    maxKeepers: 3,
    earlier: 0,
    onKeyProblem: vi.fn(),
    ...extra,
  };
  render(<Others {...props} />);
  return asked;
}

const tap = (): boolean =>
  fireEvent.click(screen.getByRole("button", { name: "Show the other teams" }));

describe("what the others will probably keep", () => {
  it("asks only on a tap, and leaves your own team out", async () => {
    const asked = show([OUT]);
    expect(asked).toEqual([]);
    tap();
    await screen.findByText("Back in the draft", { selector: "h3" });
    expect(asked).toEqual([
      `https://otc.example/api/v1/keepers/sleeper/${LEAGUE}/everyone?user=someone&roundsEarlier=0`,
    ]);
    expect(screen.queryByText("Mine Only")).toBeNull();
    expect(screen.getByText("Named on Sleeper · round 9")).toBeTruthy();
    expect(screen.getByText("Likely · round 9")).toBeTruthy();
    expect(screen.getByText(/we see no player worth their cost/)).toBeTruthy();
    expect(screen.getByText("Pick 4")).toBeTruthy();
    expect(screen.getByText(/^Up to 3 a team/)).toBeTruthy();
  });

  it("shows a dash and the credit where the list isn't Sleeper's", async () => {
    const back = [{ ...OUT.back[0]!, pick: null }];
    show([{ ...OUT, back, picksFrom: "ffc" }]);
    tap();
    await screen.findByText("Back in the draft", { selector: "h3" });
    expect(screen.getByText("Pick –")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Fantasy Football Calculator" })).toBeTruthy();
  });

  it("sends the rules set on the page", async () => {
    const asked = show([OUT], { maxKeepers: 2, earlier: 1 });
    tap();
    await waitFor(() => expect(asked).toHaveLength(1));
    expect(asked[0]).toContain("roundsEarlier=1&maxKeepers=2");
  });

  it("asks how many may be kept where the league doesn't say", async () => {
    const asked = show([{ ...OUT, maxKeepers: null, teams: [], back: [] }, OUT]);
    tap();
    const field = await screen.findByLabelText(/How many\?/);
    fireEvent.change(field, { target: { value: "2" } });
    tap();
    await screen.findByText("Bo Guess");
    expect(asked[1]).toContain("maxKeepers=2");
  });

  it("asks about an ESPN league with no username, and says whose draft set the costs", async () => {
    const asked = show([{ ...OUT, unmatched: 2 }], {
      setup: { ...DEFAULT_SETUP, source: { kind: "espn", id: "1234" } },
    });
    tap();
    await screen.findByText("Named on ESPN · round 9");
    expect(asked).toEqual([
      "https://otc.example/api/v1/keepers/espn/1234/everyone?roundsEarlier=0",
    ]);
    expect(screen.getByText(/from the 2026 draft/)).toBeTruthy();
    expect(screen.getByText(/2 players we couldn't match are left out/)).toBeTruthy();
  });

  it("shows nothing with no league", () => {
    const { container } = render(
      <Others
        serverUrl="https://otc.example"
        storage={store()}
        fetch={vi.fn()}
        token=""
        setup={DEFAULT_SETUP}
        maxKeepers={3}
        earlier={0}
        onKeyProblem={vi.fn()}
      />,
    );
    expect(container.textContent).toBe("");
  });

  it("words each rule", () => {
    expect(ruleLine({ ...OUT, roundsEarlier: 2 })).toContain("2 rounds earlier");
    expect(ruleLine({ ...OUT, draftType: "auction" })).toContain("last season's price");
    expect(ruleLine({ ...OUT, final: true })).toContain("named on Sleeper");
    expect(saidOf(kept("x", { likely: "maybe", round: null, price: 12 }))).toBe("Maybe · $12");
  });
});
