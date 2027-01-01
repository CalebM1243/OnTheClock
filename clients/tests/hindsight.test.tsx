import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { HindsightOut, HindsightPlayerOut } from "../src/core/api.gen";
import { askedDraft, HindsightApp } from "../src/hindsight/HindsightApp";
import { marginWords, NOBODY } from "../src/hindsight/words";
import type { RewindFetch } from "../src/rewind/load";
import { hindsightCard, MOST_ROWS } from "../src/share/hindsight-card";

afterEach(cleanup);

const player = (id: string, name: string): HindsightPlayerOut => ({
  playerId: id,
  name,
  position: "RB",
  nflTeam: "DET",
  seasonPoints: 120.5,
});

const BEST: HindsightOut = {
  season: "2025",
  teams: 12,
  rounds: 3,
  seat: 4,
  points: 2314.2,
  realPoints: 1900,
  place: 1,
  realPlace: 7,
  margin: 214,
  picks: [
    {
      pickNo: 4,
      round: 1,
      kept: true,
      real: player("1", "Kept Kim"),
      best: player("1", "Kept Kim"),
    },
    {
      pickNo: 21,
      round: 2,
      kept: false,
      real: player("2", "Took Tom"),
      best: player("3", "Could Cal"),
    },
    {
      pickNo: 28,
      round: 3,
      kept: false,
      real: player("4", "Right Ray"),
      best: player("4", "Right Ray"),
    },
  ],
};

class Store {
  readonly data = new Map<string, string>([["ontheclock.rewind.user.v1", "dana"]]);
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

const answer = (status: number, body: unknown) => ({
  status,
  json: () => Promise.resolve(body),
});

function server(best: () => ReturnType<typeof answer>) {
  return vi.fn<RewindFetch>((url) => Promise.resolve(route(url)));
  function route(url: string) {
    if (url.endsWith("/api/v1/rewind")) return answer(200, ["2025"]);
    if (url.includes("/hindsight")) return best();
    if (url.endsWith("/rewind/espn/drafts")) return answer(200, []);
    return answer(200, [
      {
        draftId: "555",
        season: "2025",
        name: "Made-up league",
        startedAt: null,
        week: "2025-W35",
        draftType: "snake",
        mock: false,
        teams: 12,
        rounds: 15,
        problem: null,
      },
    ]);
  }
}

class EmptyStore extends Store {
  override readonly data = new Map<string, string>();
}

const app = (get: RewindFetch, search: string) =>
  render(
    <HindsightApp serverUrl="https://x.test" storage={new Store()} fetch={get} search={search} />,
  );

describe("the best possible draft page", () => {
  it("says it was not to be known, pick by pick", async () => {
    const get = server(() => answer(200, BEST));
    app(get, "?draft=555");
    expect(await screen.findByText("If you had known, you'd have finished 1st of 12")).toBeTruthy();
    expect(document.body.textContent).toContain(NOBODY);
    expect(document.body.textContent).toContain("214 points ahead of the next team");
    expect(screen.getByText("You kept")).toBeTruthy();
    expect(screen.getByText("You could have had")).toBeTruthy();
    expect(screen.getByText("You took the right one")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Share" })).toBeTruthy();
    expect(get.mock.calls.some(([url]) => url.includes("/sleeper/555/hindsight?user=dana"))).toBe(
      true,
    );
  });

  it("lists the drafts when none is named, and opens the one pressed", async () => {
    app(
      server(() => answer(200, BEST)),
      "",
    );
    fireEvent.click(await screen.findByRole("button", { name: /Made-up league/ }));
    expect(await screen.findByText("Round by round")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /All my drafts/ }));
    expect(await screen.findByRole("button", { name: /Made-up league/ })).toBeTruthy();
  });

  it("gives the server's own words for a refusal", async () => {
    const words = "This opens after the 2026 season's last week.";
    app(
      server(() => answer(422, { detail: words })),
      "?draft=555",
    );
    expect(await screen.findByText(words)).toBeTruthy();
  });

  it("opens an ESPN league's draft without a Sleeper username, and says how it was read", async () => {
    const get = server(() => answer(200, { ...BEST, notes: ["No draft date from ESPN."] }));
    render(
      <HindsightApp
        serverUrl="https://x.test"
        storage={new EmptyStore()}
        fetch={get}
        search="?site=espn&draft=777&season=2025"
      />,
    );
    expect(await screen.findByText("No draft date from ESPN.")).toBeTruthy();
    expect(get.mock.calls.some(([url]) => url.endsWith("/rewind/espn/777/2025/hindsight"))).toBe(
      true,
    );
  });

  it("takes only digits from the address", () => {
    expect(askedDraft("?site=espn&draft=7")).toBeNull();
    expect(askedDraft("?site=espn&draft=7&season=2025")?.site).toBe("espn");
    expect(askedDraft("?draft=12")?.draftId).toBe("12");
    expect(askedDraft("?draft=../x")).toBeNull();
    expect(askedDraft("")).toBeNull();
  });
});

describe("the picture", () => {
  it("holds players and points and no league or team name", () => {
    const card = hindsightCard(BEST);
    expect(card.alt).toContain("Could Cal");
    expect(card.alt).toContain("1st of 12");
    expect(card.alt).not.toContain("Made-up league");
  });

  it("draws at most sixteen rounds, and says when it is still behind", () => {
    const many = { ...BEST, picks: Array.from({ length: 20 }, () => BEST.picks[1]!) };
    const words: string[] = [];
    const context = new Proxy(
      {},
      {
        get: (_, key) => {
          if (key === "measureText") return (text: string) => ({ width: text.length * 10 });
          if (key === "fillText") return (text: string) => words.push(text);
          if (key === "createRadialGradient" || key === "createLinearGradient")
            return () => ({ addColorStop: () => undefined });
          return () => undefined;
        },
        set: () => true,
      },
    ) as unknown as CanvasRenderingContext2D;
    hindsightCard(many).draw(context);
    expect(words.filter((w) => w === "Could Cal")).toHaveLength(MOST_ROWS);
    expect(marginWords({ ...BEST, margin: -12 })).toBe("12 points behind the best");
    expect(marginWords({ ...BEST, margin: 0 })).toBe("level with the best team");
  });
});
