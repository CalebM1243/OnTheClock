/**
 * What the League page shows once a league's season is over: how it ended for you, what
 * each look-back page says about your team, and what to do until kickoff. Every number
 * comes from an answer the look-back pages already read; nothing is advice.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PlayoffOdds, TransactionCard } from "../core/api.gen";
import type { IconName } from "../site/Icon";
import { LaterRoad } from "../site/road-later";
import { Skeleton } from "../site/Skeleton";
import { TeamDisc } from "../site/TeamDisc";
import { dynastyLeague, useGuillotine } from "./kind";
import { LeagueNews } from "./LeagueNews";
import { toKickoff } from "./kickoff";
import { moveGoals } from "./goals";
import { Loading } from "./Loading";
import { loadChoice } from "./load";
import { meta, type MoreId } from "./more-meta";
import { goToLeague, NewSeason } from "./NewSeason";
import { loadStory } from "./story-load";
import { PageRow } from "./PageRow";
import { readSeason } from "./season-read";
import { SEASON_OVER, useOffSeason } from "./off-season";
import { noPlayoffsSentence } from "./season-over";
import {
  championOf,
  chopEnd,
  withChop,
  type Champion,
  type ChopEnd,
  mySeason,
  nextThings,
  type MySeason,
} from "./off-season-facts";
import { OFF_SEASON_CSS } from "./off-season.styles";
import { checkRenewal, type Renewal } from "./renewal";
import { gapOf, luckLine } from "./season-gap";
import { SeasonGap } from "./SeasonGap";
import { StillOn } from "./StillOn";
import { Figure, toneOf, type Tone } from "./TeamRow";
import type { TabProps } from "./types";
import { WinterCard } from "./WinterCard";

export interface OffSeasonProps extends TabProps {
  readonly leagueId: string | null;
  /** The sentence the tab would show by itself. */
  readonly message: string;
}

interface Answers {
  readonly odds: PlayoffOdds | null;
  /** The server said the league has no playoffs. */
  readonly noPlayoffs: boolean;
  readonly card: TransactionCard | null;
  readonly reading: boolean;
}

/** The two answers a finished season is read from. A failed one only leaves its lines out. */
function useSeason(props: OffSeasonProps): Answers {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [got, setGot] = useState<Answers>({
    odds: null,
    noPlayoffs: false,
    card: null,
    reading: true,
  });
  useEffect(() => {
    if (leagueId === null) {
      setGot({ odds: null, noPlayoffs: false, card: null, reading: false });
      return undefined;
    }
    let live = true;
    void readSeason(props, leagueId).then(({ odds, card }) => {
      if (!live) return;
      setGot({
        odds: odds.kind === "ok" ? odds.odds : null,
        noPlayoffs: odds.kind === "stale" && noPlayoffsSentence({ detail: odds.message }) !== null,
        card: card.kind === "ok" ? card.card : null,
        reading: false,
      });
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId]);
  return got;
}

/** How a guillotine league ended. `waiting` until the league's kind and its recap are in. */
function useChop(props: OffSeasonProps): { chop: ChopEnd | null; waiting: boolean } {
  const { serverUrl, fetch, token, platform, leagueId, storage } = props;
  const guillotine = useGuillotine(props);
  const [got, setGot] = useState<ChopEnd | null | undefined>(undefined);
  useEffect(() => {
    if (guillotine !== true || leagueId === null) return undefined;
    let live = true;
    const username = loadChoice(storage)?.username ?? "";
    void loadStory(fetch, serverUrl, token, platform, leagueId, null, username).then((told) => {
      if (live) setGot(told.kind === "ok" ? chopEnd(told.story) : null);
    });
    return () => {
      live = false;
    };
  }, [guillotine, serverUrl, fetch, token, platform, leagueId]);
  const waiting = guillotine === null || (guillotine && leagueId !== null && got === undefined);
  return { chop: guillotine === true ? (got ?? null) : null, waiting };
}

function Mine(props: { readonly mine: MySeason }): JSX.Element {
  const { mine } = props;
  // How it ended can be unknown: the name leads instead.
  const finish = mine.finish === "Champion" ? "You won the title" : mine.finish;
  return (
    <div class="otl-half-team">
      <TeamDisc team={mine.team} name={mine.name} mine size="l" />
      <span class="otl-team-words">
        <span class="otl-kicker">{finish === null ? "Your team" : mine.name}</span>
        <strong class="otl-off-finish">{finish ?? mine.name}</strong>
      </span>
      {mine.record !== null && <Figure under="record">{mine.record}</Figure>}
    </div>
  );
}

/** This year's league, when the Sleeper one that ended has been renewed (#1313). */
function useRenewal(props: OffSeasonProps): Renewal | null {
  const { serverUrl, fetch, token, platform, leagueId, storage } = props;
  const [found, setFound] = useState<Renewal | null>(null);
  useEffect(() => {
    setFound(null);
    const choice = platform === "sleeper" ? loadChoice(storage) : null;
    if (choice === null || choice.leagueId !== leagueId) return undefined;
    let live = true;
    void checkRenewal({
      fetch,
      serverUrl,
      token,
      username: choice.username,
      old: { leagueId: choice.leagueId, name: choice.name ?? null, teams: null },
      over: true,
    }).then((got) => {
      if (live) setFound(got);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId]);
  return found;
}

/** The way on to this year's league; it saves the choice only on a tap. */
function ThisYears(props: OffSeasonProps & { readonly found: Renewal }): JSX.Element {
  const choice = loadChoice(props.storage);
  return (
    <NewSeason
      found={props.found}
      name={choice?.name ?? null}
      onGo={(league) => {
        const { fetch, serverUrl, token, leagueId } = props;
        void moveGoals(
          { fetch, serverUrl, token },
          `sleeper:${leagueId ?? ""}`,
          `sleeper:${league.leagueId}`,
        );
        goToLeague(props.storage, choice?.username ?? "", league, () => props.onLeagueChanged?.());
      }}
    />
  );
}

function OverTitle(): JSX.Element {
  return (
    <h2 id="otl-draft-title" data-page-heading>
      This season is over
    </h2>
  );
}

/** Who won, in a line under your own season. */
function WonBy(props: {
  readonly champion: Champion | null;
  readonly mine: number | undefined;
  readonly guillotine: boolean;
}) {
  const { champion } = props;
  if (champion === null || champion.team === props.mine) return null;
  return (
    <p class="otl-off-champion">
      <TeamDisc team={champion.team} name={champion.name} size="s" />
      <span>
        <strong>{champion.name}</strong>{" "}
        {props.guillotine ? "is the last one standing." : "won the title."}
      </span>
    </p>
  );
}

/** How the season ended: your team and the champion. */
function Ended(
  props: OffSeasonProps & { readonly answers: Answers; readonly chop: ChopEnd | null },
): JSX.Element {
  const { answers, chop, onOpenTab } = props;
  const found = useRenewal(props);
  if (answers.reading) {
    return (
      <section class="ots-card otl-leadcard otl-off-lead otl-off-wait">
        <OverTitle />
        <Loading shape="rows">Reading how it ended…</Loading>
      </section>
    );
  }
  const mine = withChop(mySeason(answers.odds, answers.card, answers.noPlayoffs), chop);
  const champion = chop?.champion ?? championOf(answers.odds);
  // A league found for sure is the next thing to do; the recap steps back.
  const onward = found?.kind === "found";
  return (
    <section class="ots-card otl-leadcard otl-off-lead" aria-labelledby="otl-draft-title">
      <OverTitle />
      {mine !== null && <Mine mine={mine} />}
      <WonBy champion={champion} mine={mine?.team} guillotine={chop !== null} />
      {mine === null && champion === null && (
        <p class="otl-off-text">
          {props.message === SEASON_OVER ? "All its games are played." : props.message}
        </p>
      )}
      {found !== null && <ThisYears {...props} found={found} />}
      {onOpenTab !== undefined && (
        <button
          type="button"
          class="ot-btn"
          data-kind={onward ? undefined : "primary"}
          onClick={() => onOpenTab("recap")}
        >
          See the season recap
        </button>
      )}
    </section>
  );
}

const signed = (value: number): string => `${value > 0 ? "+" : ""}${value.toFixed(1)}`;

export interface Look {
  readonly id: MoreId;
  readonly icon: IconName;
  readonly name: string;
  readonly about: string;
  readonly figure?: { readonly text: string; readonly under: string; readonly tone: Tone };
}

function luckLook(luck: number): Look {
  return {
    id: "luck",
    icon: "clover",
    name: "Luck",
    about:
      Math.abs(luck) < 0.05
        ? "You got the wins your scores earned"
        : `The schedule ${luck > 0 ? "helped" : "hurt"} you`,
    figure: { text: signed(luck), under: "wins", tone: toneOf(luck) },
  };
}

/** `versus`: the league plays head to head, so there are wins to have lost. */
export function benchLook(bench: NonNullable<MySeason["bench"]>, versus: boolean): Look {
  const { losses } = bench;
  return {
    id: "regret",
    icon: "armchair",
    name: "Left on your bench",
    about: !versus
      ? "Points your best lineup would have added"
      : losses === 0
        ? "It never cost you a win"
        : `${losses} ${losses === 1 ? "loss" : "losses"} your best lineup would have won`,
    figure: { text: bench.points.toFixed(0), under: "points", tone: "flat" },
  };
}

export function movesLook(moves: MySeason["moves"] | undefined): Look {
  return {
    id: "moves",
    icon: "arrow-left-right",
    name: "Trades and pickups",
    ...(moves === null || moves === undefined
      ? { about: "Every one of the season, graded" }
      : {
          about: `What your ${moves.count === 1 ? "one move" : `${moves.count} moves`} added`,
          figure: { text: signed(moves.points), under: "points", tone: toneOf(moves.points) },
        }),
  };
}

/** The look-back pages, each with the number it has for your team. A guillotine league
 * has no head-to-head games: who went out when stands in for the pages about them.
 * `whoLeft` is false where that page has nothing to read. */
export function looksBack(mine: MySeason | null, versus: boolean, whoLeft = true): readonly Look[] {
  return [
    ...(versus || !whoLeft
      ? []
      : [
          {
            id: "who",
            icon: "list-ordered",
            name: "Who's left",
            about: "Every team, and the week it went out",
          } as const,
        ]),
    ...(!versus || mine === null || mine.luck === null ? [] : [luckLook(mine.luck)]),
    ...(mine === null || mine.bench === null ? [] : [benchLook(mine.bench, versus)]),
    movesLook(mine?.moves),
    {
      id: "draft",
      icon: "clipboard-list",
      name: "Draft vs reality",
      about: "Which picks paid off, for every team",
    },
    ...(versus
      ? [
          {
            id: "rivalries",
            icon: "swords",
            name: "Rivalries",
            about: "Your record against each leaguemate",
          } as const,
          {
            id: "history",
            icon: "clock",
            name: "League history",
            about: "Champions and all-time records",
          } as const,
          {
            id: "records",
            icon: "award",
            name: "Record book",
            about: "The best weeks, wins and games",
          } as const,
        ]
      : []),
  ];
}

/** The rows left when "in one minute" stands above and has told the rest: its rows open
 * those pages. Luck stays where that card doesn't speak of it. */
export function looksLeft(all: readonly Look[], luckSaid: boolean): readonly Look[] {
  const told: readonly MoreId[] = [
    "regret",
    "moves",
    "draft",
    ...(luckSaid ? ["luck" as const] : []),
  ];
  return [
    ...all.filter((look) => !told.includes(look.id)),
    {
      id: "built",
      icon: "users",
      name: "How teams were built",
      about: "Where each team's points came from",
    },
  ];
}

function LookBack(props: {
  readonly answers: Answers;
  readonly guillotine: boolean;
  /** False for ESPN: the server answers no waivers once its season is over. */
  readonly whoLeft: boolean;
  /** The tabs on screen: what is one has no row here. */
  readonly tabRow?: readonly string[] | undefined;
  readonly onOpen: (id: string) => void;
}): JSX.Element {
  const { odds, card } = props.answers;
  const all = looksBack(mySeason(odds, card), !props.guillotine, props.whoLeft);
  const gap = props.guillotine ? null : gapOf(odds, card, championOf(odds)?.team ?? null);
  const left = gap === null ? all : looksLeft(all, luckLine(gap) !== null);
  const looks = left.filter((look) => props.tabRow?.includes(meta(look.id).id) !== true);
  return (
    <section class="ots-card otl-menu" aria-labelledby="otl-back-title">
      <h2 id="otl-back-title">{gap === null ? "Your season in numbers" : "Your league"}</h2>
      <ul>
        {looks.map((look) => (
          <PageRow
            key={look.id}
            icon={look.icon}
            name={look.name}
            about={look.about}
            onClick={() => props.onOpen(meta(look.id).id)}
            {...(look.figure === undefined
              ? {}
              : {
                  figure: (
                    <Figure under={look.figure.under} tone={look.figure.tone}>
                      {look.figure.text}
                    </Figure>
                  ),
                })}
          />
        ))}
      </ul>
    </section>
  );
}

function UntilKickoff(props: { readonly now: number; readonly dynasty: boolean }): JSX.Element {
  return (
    <section class="ots-card otl-menu" aria-labelledby="otl-next-title">
      <h2 id="otl-next-title">{toKickoff(props.now)}</h2>
      <ul>
        {nextThings(props.dynasty).map((thing) => (
          <PageRow
            key={thing.href}
            icon={thing.icon}
            name={thing.name}
            about={thing.about}
            href={thing.href}
          />
        ))}
      </ul>
    </section>
  );
}

export function OffSeason(props: OffSeasonProps): JSX.Element {
  const { onOpenTab } = props;
  const answers = useSeason(props);
  const guillotine = useGuillotine(props);
  const { chop, waiting } = useChop(props);
  // Which rows there are depends on both, and the ending on the recap.
  const reading = answers.reading || waiting;
  useOffSeason(props);
  return (
    <>
      <style>{OFF_SEASON_CSS}</style>
      <div class="otl-page otl-off otl-off-two">
        <Ended {...props} answers={{ ...answers, reading }} chop={chop} />
        <WinterCard {...props} wait={reading} />
        <StillOn {...props} />
        {!reading && guillotine !== true && (
          <SeasonGap
            {...props}
            odds={answers.odds}
            card={answers.card}
            champion={championOf(answers.odds)?.team ?? null}
            {...(onOpenTab === undefined ? {} : { onOpen: onOpenTab })}
          />
        )}
        <LaterRoad now={props.now()} wanted={!reading} />
        {(props.platform === "sleeper" || props.platform === "espn") && props.leagueId !== null && (
          <LeagueNews {...props} platform={props.platform} leagueId={props.leagueId} />
        )}
        <div class="otl-off-cols">
          {onOpenTab !== undefined &&
            (reading ? (
              <Skeleton shape="rows" />
            ) : (
              <LookBack
                answers={answers}
                guillotine={guillotine === true}
                whoLeft={props.platform !== "espn"}
                tabRow={props.tabRow}
                onOpen={onOpenTab}
              />
            ))}
          <UntilKickoff now={props.now()} dynasty={dynastyLeague(props)} />
        </div>
      </div>
    </>
  );
}
