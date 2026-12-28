/** What the draft grade card says (issue #1181): the person's own team and nobody else's,
 * so no leaguemate's name can leave with the picture. */
import type { TeamReport } from "./api.gen";
import { PRACTICE_ID } from "./ids";
import { ordinal, percent } from "./format";

export interface GradeSpot {
  readonly label: string;
  /** 1 is the best in the league. */
  readonly rank: number;
}

export interface GradeCardData {
  readonly heading: "Draft grade" | "Practice draft grade";
  readonly team: string;
  readonly grade: string;
  readonly place: string;
  readonly teams: number;
  /** The playoff chance, or the weekly wins when the report has no playoffs. */
  readonly chance: string;
  readonly chanceOf: string;
  readonly spots: readonly GradeSpot[];
}

/** The report's row for the person's own team, as the report view hands it over. */
export interface OwnGrade {
  readonly team: Pick<
    TeamReport,
    "name" | "grade" | "powerRank" | "playoffs" | "winRate" | "lineup"
  >;
  readonly teams: number;
  readonly draftId: string;
}

export const MOST_SPOTS = 10;

const SHORT: Readonly<Record<string, string>> = {
  SUPER_FLEX: "SFLEX",
  BN: "Bench",
  WRRB_FLEX: "W/R",
  REC_FLEX: "W/T",
  IDP_FLEX: "IDP",
};

/** One column a lineup spot, the bench last. Too many to read: kickers and defenses go
 * first, then the last starters. */
function spots(team: OwnGrade["team"]): GradeSpot[] {
  let kept = [
    ...team.lineup.filter((one) => one.slot !== "BN"),
    ...team.lineup.filter((one) => one.slot === "BN"),
  ];
  for (const slot of ["DEF", "K"] as const) {
    while (kept.length > MOST_SPOTS) {
      const at = kept.map((one) => one.slot).lastIndexOf(slot);
      if (at < 0) break;
      kept.splice(at, 1);
    }
  }
  const bench = kept.filter((one) => one.slot === "BN");
  const starters = kept.filter((one) => one.slot !== "BN");
  kept = [...starters.slice(0, MOST_SPOTS - bench.length), ...bench];
  return kept.map((one) => ({
    label: `${SHORT[one.slot] ?? one.slot}${/\d+$/.exec(one.label)?.[0] ?? ""}`,
    rank: one.leagueRank,
  }));
}

export function gradeCardData(own: OwnGrade): GradeCardData {
  const { team, teams, draftId } = own;
  const playoffs = team.playoffs;
  const rank = team.powerRank === 1 ? "Best" : `${ordinal(team.powerRank)} best`;
  return {
    heading: PRACTICE_ID.test(draftId) ? "Practice draft grade" : "Draft grade",
    team: team.name,
    grade: team.grade,
    place: `${rank} team of ${teams}`,
    teams,
    chance: percent(playoffs ?? team.winRate),
    chanceOf: playoffs === null ? "of weekly games won, on paper" : "to make the playoffs",
    spots: spots(team),
  };
}
