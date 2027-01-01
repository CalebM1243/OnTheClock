import { describe, expect, it, vi } from "vitest";

import type { SlotStrength, TeamReport } from "../src/core/api.gen";
import { gradeCardData, MOST_SPOTS, type OwnGrade } from "../src/core/grade-card";
import { addCardFonts, readCardFonts } from "../src/extension/card-font";
import { gradeCard } from "../src/share/grade-card";
import { demoDraftReport } from "../src/demo/scenario";
import { fakeContext } from "./share-canvas";

const teams = demoDraftReport().report.teams;
const team = teams[0]!;

const spot = (slot: SlotStrength["slot"], label: string, leagueRank = 3): SlotStrength => ({
  slot,
  label,
  leagueRank,
  points: 10,
  playerName: "Somebody",
});

function own(change: Partial<TeamReport> = {}, draftId = "123"): OwnGrade {
  return { team: { ...team, ...change }, teams: 12, draftId };
}

function words(data = gradeCardData(own())): string[] {
  const { context, drawn } = fakeContext();
  gradeCard(data).draw(context);
  for (const one of drawn) {
    expect(one.left, one.text).toBeGreaterThanOrEqual(0);
    expect(one.right, one.text).toBeLessThanOrEqual(1080);
  }
  return drawn.map((one) => one.text);
}

describe("the draft grade card's words", () => {
  it.each(["A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D"])("shares grade %s", (grade) => {
    expect(words(gradeCardData(own({ grade })))).toContain(grade);
  });

  it("says the place from first to last", () => {
    expect(words(gradeCardData(own({ powerRank: 1 })))).toContain("Best");
    const second = gradeCardData(own({ powerRank: 2 }));
    expect(second.place).toBe("2nd best team of 12");
    expect(words(second)).toEqual(expect.arrayContaining(["2nd best", "team of 12"]));
    expect(gradeCardData(own({ powerRank: 12 })).place).toBe("12th best team of 12");
  });

  it("gives the playoff chance, or the weekly wins without playoffs", () => {
    expect(words(gradeCardData(own({ playoffs: 0.62 })))).toEqual(
      expect.arrayContaining(["62%", "to make the playoffs"]),
    );
    expect(words(gradeCardData(own({ playoffs: null, winRate: 0.54 })))).toEqual(
      expect.arrayContaining(["54%", "of weekly games won,", "on paper"]),
    );
  });

  it("calls a practice draft's grade a practice grade", () => {
    const practice = gradeCardData(own({}, `practice-${"a".repeat(32)}`));
    expect(words(practice)).toContain("Practice draft grade");
    expect(words(practice)).not.toContain("Draft grade");
  });

  it.each([7, 8, 9, 10, 11, 12, 13, 14])("fits a lineup of %i spots", (count) => {
    const lineup = [
      ...Array.from({ length: count - 3 }, (_, i) => spot("WR", `WR${i + 1}`, i + 1)),
      spot("K", "K"),
      spot("DEF", "DEF"),
      spot("BN", "BENCH", 12),
    ];
    const data = gradeCardData(own({ lineup }));
    expect(data.spots).toHaveLength(Math.min(count, MOST_SPOTS));
    expect(data.spots.at(-1)?.label).toBe("Bench");
    words(data);
  });

  it("leaves out kickers and defenses first, then the last starters", () => {
    const starters = Array.from({ length: 9 }, (_, i) => spot("RB", `RB${i + 1}`));
    const lineup = [...starters, spot("K", "K"), spot("DEF", "DEF"), spot("BN", "BENCH")];
    const labels = (kept: SlotStrength[]) =>
      gradeCardData(own({ lineup: kept })).spots.map((one) => one.label);
    expect(labels(lineup.slice(1))).toContain("K");
    expect(labels(lineup.slice(1))).not.toContain("DEF");
    expect(labels(lineup)).toEqual([...starters.map((one) => one.label), "Bench"]);
    const flex = [spot("FLEX", "FLEX2"), spot("SUPER_FLEX", "SUPER_FLEX")];
    expect(labels(flex)).toEqual(["FLEX2", "SFLEX"]);
  });

  it("carries no other team's or manager's name, and no player's", () => {
    const others = teams.slice(1);
    const all = [...words(), gradeCard(gradeCardData(own())).alt].join("\n");
    for (const other of others) expect(all).not.toContain(other.name);
    for (const one of teams) if (one.managerId) expect(all).not.toContain(one.managerId);
    for (const one of team.lineup) if (one.playerName) expect(all).not.toContain(one.playerName);
    expect(all).toContain("Where each spot ranks in the league");
  });
});

describe("the card's font in the panel", () => {
  it("is read from the packed files and added from its bytes", async () => {
    const asked: string[] = [];
    const bytes = await readCardFonts(
      (path) => `chrome-extension://x/${path}`,
      (url) => {
        asked.push(url as string);
        return Promise.resolve(new Response(new Uint8Array([1, 2, 3])));
      },
    );
    expect(asked).toEqual([
      "chrome-extension://x/fonts/barlow-condensed-600-v1.woff2",
      "chrome-extension://x/fonts/barlow-condensed-700-v1.woff2",
    ]);
    const made: [string, number[], string | undefined][] = [];
    vi.stubGlobal(
      "FontFace",
      class {
        constructor(family: string, data: Uint8Array, how: FontFaceDescriptors) {
          made.push([family, [...data], how.weight]);
        }
        load() {
          return Promise.resolve(this);
        }
      },
    );
    const add = vi.fn();
    await addCardFonts(bytes, { add } as unknown as FontFaceSet);
    expect(made).toEqual([
      ["Barlow Condensed", [1, 2, 3], "600"],
      ["Barlow Condensed", [1, 2, 3], "700"],
    ]);
    expect(add).toHaveBeenCalledTimes(2);
    vi.unstubAllGlobals();
  });
});
