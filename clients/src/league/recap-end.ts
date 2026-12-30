/** The top and the end of a finished season's recap, worked out from what the page has
 * already read (issue #3178). Pure: no browser, no server. */
import { bestWeekOf } from "../season/cards";
import { placeIn } from "../season/end";
import { bestDraft } from "../site/links-to";
import { FROM_RECAP } from "../site/PageBack";
import type { IconName } from "../site/Icon";
import type { Platform } from "./load";
import { meta } from "./more-meta";
import { plural } from "./plural";
import type { RecapInput } from "./recap-text";

export interface MyEnd {
  readonly team: number;
  readonly name: string;
  /** How it ended, large: "You won the title", "Out in the semifinals". */
  readonly finish: string;
  /** "4th of 10 in the regular season"; `null` where the finish says it or nobody can. */
  readonly place: string | null;
  readonly record: string | null;
  /** One true sentence, and a kind one: a last place is told by its best week. */
  readonly line: string | null;
}

/** The awards that say how your season ended: the top of the page does. */
export const HOW_IT_ENDED: ReadonlySet<string> = new Set(["champion", "your-season"]);

const wonIt = ({ finish }: RecapInput, you: number): boolean => finish?.champion.team === you;

/** `null` when the league can't say how yours ended. */
function finishWords(input: RecapInput, you: number): string | null {
  if (wonIt(input, you)) return "You won the title";
  const mine = input.finish?.mine;
  return (mine?.team === you ? mine.state : null) ?? input.ended?.words ?? null;
}

function lineOf(input: RecapInput, you: number): string | null {
  const row = input.records?.find((r) => r.team === you);
  if (wonIt(input, you) && row !== undefined && row.wins > 0) {
    return `You won it all, after ${plural(row.wins, "win")} in the regular season.`;
  }
  const best = bestWeekOf(input, you);
  if (best !== null) {
    const top = best.top ? ", the most in the league that week" : "";
    return `Your best week was week ${best.week}: ${best.points.toFixed(1)} points${top}.`;
  }
  if (row === undefined || row.pointsFor <= 0) return null;
  return `You scored ${row.pointsFor.toFixed(1)} points in the regular season.`;
}

/** How the person's own season ended. */
export function myEnd(input: RecapInput, you: number): MyEnd {
  const finish = finishWords(input, you);
  const card = input.transactions;
  const placed = card === undefined ? null : placeIn(card, you);
  const row = input.records?.find((r) => r.team === you);
  return {
    team: you,
    name: input.teamName?.(you) ?? `Team ${you}`,
    finish: finish ?? placed ?? "The season is over",
    place:
      finish === null || placed === null || placed === finish
        ? null
        : `${placed.replace("Finished ", "")} in the regular season`,
    record:
      row === undefined
        ? null
        : [row.wins, row.losses, ...(row.ties > 0 ? [row.ties] : [])].join("-"),
    line: lineOf(input, you),
  };
}

export interface MoreRow {
  readonly icon: IconName;
  readonly name: string;
  readonly about: string;
  /** A page under More; its address otherwise, which says that it was opened here. */
  readonly tab?: string;
  readonly href?: string;
  readonly figure?: { readonly text: string; readonly under: string };
}

export interface MoreOf {
  readonly input: RecapInput;
  readonly you: number | null | undefined;
  readonly platform: Platform;
  readonly leagueId: string;
}

const underMore = (page: string, icon: IconName, about: string): MoreRow => {
  const { id, label } = meta(page);
  return { icon, name: label, about, tab: id };
};

function benchRow({ input, you }: MoreOf): MoreRow | null {
  const regret = input.transactions?.regret;
  // Best ball sets its own lineups: nothing was left on a bench.
  if (!regret || regret.bestBall === true) return null;
  const mine = regret.teams.find((t) => t.team === you);
  return {
    ...underMore("regret", "armchair", "What a perfect lineup would have added."),
    name: "Left on your bench",
    ...(mine === undefined ? {} : { figure: { text: mine.regret.toFixed(1), under: "points" } }),
  };
}

/** ESPN's needs the season to name the draft; Yahoo's drafts can't be read. */
function draftRow({ input, platform, leagueId }: MoreOf): MoreRow | null {
  const { season, finish } = input;
  if (!finish || platform === "yahoo" || (platform === "espn" && season === undefined)) return null;
  const espn = platform === "espn" && season !== undefined ? { leagueId, season } : undefined;
  return {
    icon: "undo-2",
    name: "Your best possible draft",
    about: "The picks you should have made, one by one.",
    href: bestDraft(espn) + FROM_RECAP,
  };
}

/** "More of this season": only the pages this league has. */
export function moreOfSeason(of: MoreOf): readonly MoreRow[] {
  const card = of.input.transactions;
  const rows: readonly (MoreRow | null)[] = [
    of.platform === "yahoo"
      ? null
      : {
          icon: "book-open",
          name: "The season's yearbook",
          about: "The whole season in one book, to print or keep.",
          href: `/app/yearbook/${FROM_RECAP}`,
        },
    card?.allLeague ? underMore("stars", "trophy", "The best starter at every spot.") : null,
    draftRow(of),
    benchRow(of),
    // A guillotine league plays no games against one team: it has no record book.
    card?.luck ? underMore("records", "award", "The best weeks, wins and games.") : null,
    {
      icon: "check",
      name: "Lineup record",
      about: "Every swap we advised, and how it came out.",
      href: `../record/${FROM_RECAP}`,
    },
  ];
  return rows.filter((row) => row !== null);
}
