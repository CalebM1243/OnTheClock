/**
 * What the empty search box offers to ask (issue #3109): up to three questions about the
 * person's own team, from the lineup this device kept of it. Nothing is asked of the server;
 * without a kept team there are none.
 */
import type { LineupPlayerOut } from "../core/api.gen";
import { keptLineup } from "../league/kept";
import { lastLeague, type AskPlace } from "./answer-parts";
import { namedIn, readQuestion, type Find } from "./ask";

/** Positions that are weighed against each other for one spot. */
const FLEXED = new Set(["RB", "WR", "TE"]);

const SUFFIX = / (?:jr|sr|ii|iii|iv|v)\.?$/i;
const surname = (name: string): string => name.replace(SUFFIX, "").split(" ").at(-1) ?? name;

/** The question by surnames, or by whole names where a surname is somebody else's too. */
function between(a: string, b: string, find: Find): string | null {
  const asks = [`${surname(a)} or ${surname(b)} this week?`, `${a} or ${b} this week?`];
  const clear = (text: string): boolean => {
    const question = readQuestion(text, find);
    if (question?.kind !== "start") return false;
    return [a, b].every((name, at) => {
      const fits = namedIn(question)[at]?.fits ?? [];
      return fits.length === 1 && fits[0]?.name === name;
    });
  };
  return asks.find(clear) ?? null;
}

/** The nearest call between a starter and someone on the bench at his position. */
function nearest(
  starters: readonly LineupPlayerOut[],
  bench: readonly LineupPlayerOut[],
): readonly [LineupPlayerOut, LineupPlayerOut] | null {
  const pairs = starters.flatMap((one) =>
    bench
      .filter((other) => other.position === one.position && FLEXED.has(one.position ?? ""))
      .map((other) => [one, other] as const),
  );
  const gap = ([a, b]: readonly [LineupPlayerOut, LineupPlayerOut]): number =>
    Math.abs((a.counted ?? a.projected) - (b.counted ?? b.projected));
  return [...pairs].sort((a, b) => gap(a) - gap(b))[0] ?? null;
}

export function examples(place: AskPlace, find: Find, now: number = Date.now()): readonly string[] {
  const league = lastLeague(place);
  if (league === null) return [];
  const { token, platform, leagueId, username } = league;
  const whose = { storage: place.store, token, platform, leagueId, username };
  const kept = keptLineup(whose).find(now)?.answer;
  if (kept?.kind !== "ok") return [];
  const { lineup } = kept;
  const starters = lineup.best.flatMap((seat) => (seat.player === null ? [] : [seat.player]));
  const pair = nearest(starters, lineup.bench ?? []);
  const call = pair === null ? null : between(pair[0].name, pair[1].name, find);
  return [
    ...(call === null ? [] : [call]),
    ...(lineup.opponent === null ? [] : ["Who do I play?"]),
    ...(platform === "yahoo" ? [] : [`Best free ${pair?.[0].position ?? "RB"}`]),
  ];
}
