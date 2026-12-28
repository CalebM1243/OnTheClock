/** What This week and Your leagues tell the app's icon (site/app-badge.ts). */
import { useContext, useEffect } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { setJobs } from "../site/app-badge";
import { jobsOf, leagueKey, type LeagueWeek, type MyLeague } from "./all-leagues";
import type { Loaded, Platform } from "./load";
import type { LoadedLineup } from "./lineup-load";
import { isMarked, MarksContext } from "./marked";
import { oneDefense, withoutDone, workOut, type Work } from "./this-week";

export const badgeLeague = (platform: Platform, leagueId: string): string =>
  `${platform}:${leagueId}`;

/** One time for each job listed; two defenses for one spot are one job. */
export function duesOf(work: Work): (number | null)[] {
  const dues = jobsOf(work).map((job) => job.due ?? null);
  return work.twin ? dues.slice(0, -1) : dues;
}

interface Answers {
  readonly lineup: LoadedLineup | null;
  readonly advice: Loaded | null;
  /** Part of it is the last visit's. */
  readonly kept: boolean;
}

/** The answers can be counted: both are in and new, or the season is over. */
const countable = ({ lineup, advice, kept }: Answers): boolean => {
  if (kept) return false;
  const over = [lineup, advice].some((read) => read?.kind === "stale" && read.over === true);
  return over || (lineup?.kind === "ok" && advice?.kind === "ok");
};

/** The jobs of the league on This week, those marked done left out. Draws nothing. */
export function BadgeJobs(
  props: Answers & {
    readonly storage: TextStore;
    readonly platform: Platform;
    readonly leagueId: string;
    readonly now: () => number;
  },
): null {
  const marks = useContext(MarksContext);
  const { storage, platform, leagueId, now } = props;
  const all = countable(props) ? workOut(props.lineup, props.advice, platform) : null;
  const work =
    all === null
      ? null
      : oneDefense(marks === null ? all : withoutDone(all, (job) => isMarked(marks, job)));
  const dues = work === null ? null : JSON.stringify(duesOf(work));
  useEffect(() => {
    if (dues === null) return;
    setJobs(storage, badgeLeague(platform, leagueId), JSON.parse(dues) as number[], now());
  }, [dues, platform, leagueId]);
  return null;
}

/** The same for each league on Your leagues, once its week is read whole. */
export function useLeagueBadges(
  storage: TextStore,
  leagues: readonly MyLeague[],
  weekOf: (league: MyLeague) => LeagueWeek | null,
  now: () => number,
): void {
  const found = leagues.flatMap((league) => {
    const week = weekOf(league);
    if (league.over || league.undrafted || week?.kind === "over") {
      return [[leagueKey(league), [] as (number | null)[]] as const];
    }
    if (week?.kind !== "ok" || week.missing !== null) return [];
    return [[leagueKey(league), duesOf(week.work)] as const];
  });
  const said = JSON.stringify(found);
  useEffect(() => {
    for (const [key, dues] of JSON.parse(said) as [string, (number | null)[]][]) {
      setJobs(storage, key, dues, now());
    }
  }, [said]);
}
