/**
 * The end of the season on Standings (issue #2572): once the playoffs are on, that the table
 * is the regular season's; after the final, the champion and how far each team came. From
 * the playoff-odds answer, read only when the regular season is over. A guillotine league
 * has no bracket: its recap says who is the last one standing. A failed read adds nothing.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { LuckOut, PlayoffOdds } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { championOf, chopEnd } from "./off-season-facts";
import { CAVEATS, roundText } from "./oddsChart";
import { loadPlayoffOdds } from "./oddsLoad";
import { loadStory } from "./story-load";
import type { RosterAsking } from "./TeamRoster";

export interface SeasonEnd {
  /** `null` while the playoffs are on. */
  readonly champion: number | null;
  /** By team, how a team that didn't win came out: the round it lost in, `null` when it
   * missed the playoffs. */
  readonly out: ReadonlyMap<number, string | null>;
  /** What to know about the bracket (rebuilt from the seeds, say). */
  readonly notes: readonly string[];
}

/** What the odds say about the end; `null` before the playoffs and without a bracket.
 * `teams`: everyone in the standings, so that those who never made it are listed too. */
export function endFrom(odds: PlayoffOdds, teams: readonly number[]): SeasonEnd | null {
  const bracket = odds.bracket;
  if (!bracket) return null;
  const champion = championOf(odds)?.team ?? null;
  const out = new Map<number, string | null>();
  if (champion !== null) {
    for (const team of teams) {
      const row = bracket.teams.find((t) => t.team === team);
      if (team !== champion) out.set(team, row?.outRound ?? null);
    }
  }
  const notes = bracket.caveats.map((c) => CAVEATS[c] ?? c);
  return { champion, out, notes: bracket.note === null ? notes : [bracket.note, ...notes] };
}

/** How far a team came, as the card groups them. */
export function howFar(round: string | null): string {
  if (round === null) return "Missed the playoffs";
  return round === "final" ? "Lost the final" : `Out in ${roundText(round)}`;
}

/** The same in your own card's sentence: "out in the semifinals". */
export function myEnd(end: SeasonEnd, team: number): string | null {
  if (end.champion === team) return "won the title";
  const round = end.out.get(team);
  if (round === undefined) return null;
  const words = howFar(round);
  return words.charAt(0).toLowerCase() + words.slice(1);
}

/** The latest round first, "Missed the playoffs" last. */
const RANK = ["final", "semifinals", "quarterfinals"];
function rank(round: string | null): number {
  if (round === null) return 100;
  const at = RANK.indexOf(round);
  // An earlier round: "round 2" came further than "round 1".
  return at >= 0 ? at : 50 - Number(round.replace(/\D/g, ""));
}

export function groups(end: SeasonEnd): readonly (readonly [string, readonly number[]])[] {
  const found = new Map<string | null, number[]>();
  for (const [team, round] of end.out) found.set(round, [...(found.get(round) ?? []), team]);
  return [...found]
    .sort(([a], [b]) => rank(a) - rank(b))
    .map(([round, teams]) => [howFar(round), teams] as const);
}

/** Whether every regular-season week is in the standings. */
const regularOver = (luck: LuckOut | null, regularWeeks: number): boolean =>
  luck !== null && luck.weeks.length > 0 && Math.max(...luck.weeks) >= regularWeeks;

/** The end of this league's season, once the standings show the regular season is over. */
export function useSeasonEnd(
  asking: RosterAsking,
  luck: LuckOut | null,
  regularWeeks: number,
): SeasonEnd | null {
  const { fetch, serverUrl, token, platform, leagueId, username } = asking;
  const over = regularOver(luck, regularWeeks);
  const [end, setEnd] = useState<SeasonEnd | null>(null);
  useEffect(() => {
    setEnd(null);
    if (!over) return undefined;
    let live = true;
    const league = { platform, leagueId, username: username ?? "" };
    void loadPlayoffOdds(fetch, serverUrl, token, league).then((got) => {
      if (live && got.kind === "ok")
        setEnd(
          endFrom(
            got.odds,
            (luck?.teams ?? []).map((t) => t.team),
          ),
        );
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, over]);
  return end;
}

/** A guillotine league has no standings of games: its recap names the last one standing. */
export function useLastStanding(asking: RosterAsking, wanted: boolean): number | null {
  const { fetch, serverUrl, token, platform, leagueId, username } = asking;
  const [champion, setChampion] = useState<number | null>(null);
  useEffect(() => {
    setChampion(null);
    if (!wanted) return undefined;
    let live = true;
    void loadStory(fetch, serverUrl, token, platform, leagueId, null, username ?? "").then(
      (got) => {
        if (live && got.kind === "ok") setChampion(chopEnd(got.story)?.champion?.team ?? null);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, wanted]);
  return champion;
}

type Label = (team: number) => string;

/** The champion, then everyone else by how far they came. Your team's name says "(you)". */
export function HowItEnded(props: {
  readonly end: SeasonEnd & { readonly champion: number };
  readonly label: Label;
  readonly mine?: number | null | undefined;
  readonly guillotine?: boolean;
}): JSX.Element {
  const { end, label, mine } = props;
  return (
    <section class="ots-card otl-ended" aria-labelledby="otl-ended">
      <h2 id="otl-ended">How it ended</h2>
      <p class="otl-ended-champion">
        <TeamDisc team={end.champion} name={label(end.champion)} mine={end.champion === mine} />
        <span>
          <strong>{label(end.champion)}</strong>{" "}
          {props.guillotine ? "is the last one standing." : "won the title."}
        </span>
      </p>
      <dl>
        {groups(end).map(([words, teams]) => (
          <div key={words}>
            <dt>{words}</dt>
            <dd>
              <ul class="otl-ended-teams">
                {teams.map((team) => (
                  <li key={team}>
                    <TeamDisc team={team} name={label(team)} mine={team === mine} size="s" />
                    {label(team)}
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        ))}
      </dl>
      {end.notes.map((note) => (
        <p key={note} class="otl-note">
          {note}
        </p>
      ))}
    </section>
  );
}

/** Under the heading while the playoffs are on: the table no longer moves. */
export function PlayoffsOn(props: { readonly onBracket?: (() => void) | undefined }): JSX.Element {
  return (
    <p class="otl-note">
      The playoffs are on. These are the final places of the regular season.{" "}
      {props.onBracket && (
        <button type="button" class="otl-ended-link" onClick={props.onBracket}>
          See the bracket
        </button>
      )}
    </p>
  );
}
