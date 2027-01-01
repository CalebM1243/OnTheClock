/**
 * Both lineups of this week's matchup side by side (issue #1427): the matchup card, one row a
 * slot with yours left and theirs right, and the benches in a fold. It shows what is set and
 * what each player scores; it gives no advice, which is the Lineup tab's. Loaded with
 * `import()` by WithBoth.tsx.
 */
import type { JSX } from "preact";
import { Tap, TapName } from "../player/Tap";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, LineupPlayerOut, MatchupOut, MatchupSideOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { pageTitle } from "../site/name";
import { NO_CONNECTION, Problem } from "../site/Problem";
import { StatusTag } from "../ui/StatusTag";
import { Back } from "./Back";
import { BOTH_LABEL } from "./both";
import { rivalGame, stepsOf } from "./both-games";
import { GameSteps, RivalScore } from "./BothGames";
import { loadBoth, type LoadedBoth } from "./both-load";
import { BOTH_CSS } from "./both.styles";
import { shownPoints } from "./counted";
import { Loading } from "./Loading";
import { MatchupCard } from "./MatchupCard";
import { meetsOf } from "./Meets";
import { GainsOf, useGain } from "./gain";
import { driveOf, NEAR_WORDS } from "./goal-line";
import { BEAT, useMove } from "../ui/motion";
import { More } from "./More";
import { NeedsKey } from "./NeedsKey";
import { ScorePin } from "./ScorePin";
import { SlotName } from "./slot-name";
import { notRated, onHisBye, rowWhen, seatStage, type SeatStage } from "./seat-game";
import { useShort } from "./two-columns";
import type { WithBothProps } from "./WithBoth";

export type VersusProps = Omit<WithBothProps, "children" | "lineup"> & {
  readonly lineup: LineupOut;
  /** Another team's game; `null`: my own. */
  readonly team: string | null;
  readonly onStep: (team: string | null) => void;
  readonly onBack: () => void;
};

/** The figure in his row: his points once his game is on, else what he is projected. */
const figure = (player: LineupPlayerOut): number => player.scored ?? shownPoints(player);

/** Whether `player` has the lower figure of his row. A score and a projection aren't
 * compared: a man who has just kicked off would always look the worse one. */
export function isLower(player: LineupPlayerOut | null, other: LineupPlayerOut | null): boolean {
  if (player === null || other === null || notRated(player) || notRated(other)) return false;
  if ((typeof player.scored === "number") !== (typeof other.scored === "number")) return false;
  // As printed: 12.04 and 12.0 look the same, so neither is the lower.
  return Number(figure(player).toFixed(1)) < Number(figure(other).toFixed(1));
}

/** How far he now stands from what we expected of him before his game, as printed; null
 * before it (or in an answer without the figure), and within a point of it. */
export function against(player: LineupPlayerOut): number | null {
  if (typeof player.before !== "number") return null;
  const off = Math.round((player.projected - player.before) * 10) / 10;
  return Math.abs(off) > 1 ? off : null;
}

/** "+14.1" or "−4.2": his own sign, whoever's side he is on. */
const signed = (off: number): string => `${off > 0 ? "+" : "−"}${Math.abs(off).toFixed(1)}`;

/** His figure, and for a starter how far it stands from what we expected: a bench man's
 * day moves nothing. */
function Score(props: {
  readonly player: LineupPlayerOut;
  readonly starter: boolean;
}): JSX.Element {
  const off = props.starter ? against(props.player) : null;
  // Points that just changed show it for a few seconds, on either side.
  const gain = useGain(props.player.playerId);
  const points = useMove<HTMLSpanElement>(gain, gain === null ? null : BEAT);
  return (
    <span class="otvs-score">
      <span ref={points} class="otvs-pts" data-gain={gain === null ? undefined : gain > 0}>
        {figure(props.player).toFixed(1)}
      </span>
      {off !== null && (
        <span class="otvs-off" data-up={off > 0 ? "true" : "false"}>
          <span class="ot-sr">against what we expected: </span>
          {signed(off)}
        </span>
      )}
    </span>
  );
}

/** A man this far off is worth naming over the table. */
const NAMED_FROM = 3;

interface Stood {
  readonly player: LineupPlayerOut;
  readonly off: number;
  readonly whose: "yours" | "theirs";
}

/** Whose man is named: "yours" or "theirs" in my game, else his team. */
const owner = (man: Stood, both: MatchupOut, rival: boolean): string => {
  if (!rival) return man.whose;
  return man.whose === "yours" ? both.mine.name : both.theirs.name;
};

/** The starter furthest above what we expected, and the one furthest below, among those
 * at least {@link NAMED_FROM} points off. */
export function furthest(seats: MatchupOut["seats"]): {
  readonly above: Stood | null;
  readonly below: Stood | null;
} {
  const all = seats.flatMap(({ mine, theirs }) =>
    (
      [
        [mine, "yours"],
        [theirs, "theirs"],
      ] as const
    ).flatMap(([player, whose]) => {
      const off = player === null ? null : against(player);
      return player === null || off === null ? [] : [{ player, off, whose }];
    }),
  );
  const [first = null, last = null] = [
    [...all].sort((a, b) => b.off - a.off)[0],
    [...all].sort((a, b) => a.off - b.off)[0],
  ];
  return {
    above: first !== null && first.off >= NAMED_FROM ? first : null,
    below: last !== null && last.off <= -NAMED_FROM ? last : null,
  };
}

function Named(props: {
  readonly lead: string;
  readonly man: Stood;
  readonly whose: string;
}): JSX.Element {
  const { lead, man, whose } = props;
  return (
    <span class="otvs-stood-one">
      {lead}: <span class="otvs-stood-who">{shortName(man.player.name, man.player.position)},</span>{" "}
      <span class="otvs-off" data-up={man.off > 0 ? "true" : "false"}>
        {signed(man.off)}
      </span>{" "}
      ({whose}).
    </span>
  );
}

/** Who moved this week's score most against what we expected. Nothing of an older read,
 * whose scores may be long out of date. */
function WhoStood(props: {
  readonly both: MatchupOut;
  readonly rival: boolean;
}): JSX.Element | null {
  const { both, rival } = props;
  const { above, below } = furthest(both.seats);
  if (!both.current || (above === null && below === null)) return null;
  return (
    <p class="otl-note otvs-stood">
      {above !== null && (
        <Named lead="Most above what we expected" man={above} whose={owner(above, both, rival)} />
      )}{" "}
      {below !== null && (
        <Named
          lead={above === null ? "Most below what we expected" : "Most below"}
          man={below}
          whose={owner(below, both, rival)}
        />
      )}
    </p>
  );
}

/** Said beside a projection, so that it isn't read as a score. On a phone the dot goes where
 * nothing follows. */
function Guess(props: {
  readonly player: LineupPlayerOut;
  readonly dotOnPhone: boolean;
}): JSX.Element {
  return (
    <>
      <span class="otvs-guess">{onHisBye(props.player) ? "bye" : "proj"}</span>
      <span class={`otvs-club otvs-dot${props.dotOnPhone ? "" : " otvs-more"}`} aria-hidden="true">
        {" · "}
      </span>
    </>
  );
}

/** "proj" for a number that is a projection: not for a score, or where there is none. */
function Guessed(props: {
  readonly player: LineupPlayerOut;
  readonly dotOnPhone: boolean;
}): JSX.Element | null {
  if (typeof props.player.scored === "number" || notRated(props.player)) return null;
  return <Guess player={props.player} dotOnPhone={props.dotOnPhone} />;
}

/** Whether his expected score stands beside his points: while he plays, if we rate him. */
const expected = (player: LineupPlayerOut, stage: SeatStage): boolean =>
  stage === "playing" && player.unrated !== true;

/** What he has done in his game. Two columns share a phone's width, so there only the part
 * he did most of is shown ("13 car, 78 yds, 1 TD"); the rest joins it where there is room. */
export function ManDid({ player }: { readonly player: LineupPlayerOut }): JSX.Element | null {
  const line = player.line;
  // Nothing before his game: there is nothing he has done.
  if (line === undefined || seatStage(player) === "before") return null;
  const [first, ...rest] = line.split(" \u00b7 ");
  return (
    <span class="otvs-did">
      {first}
      {rest.length > 0 && <span class="otvs-more">{` \u00b7 ${rest.join(" \u00b7 ")}`}</span>}
    </span>
  );
}

/** The end of his line: near the goal line, his expected score while he plays, or when. */
function Now(props: {
  readonly player: LineupPlayerOut;
  readonly when: string;
  readonly near: boolean;
}): JSX.Element | null {
  const { player, when } = props;
  if (props.near) return <span class="otvs-near">{NEAR_WORDS}</span>;
  const stage = seatStage(player);
  if (expected(player, stage)) return <span>proj {player.projected.toFixed(1)}</span>;
  if (when === "") return null;
  return <span class={stage === "before" ? "otvs-more" : undefined}>{when}</span>;
}

/** His club where there is room; before his game, whom he plays in its place, on a phone too. */
function Club({ player }: { readonly player: LineupPlayerOut }): JSX.Element | null {
  const meets = seatStage(player) === "before" ? meetsOf(player) : undefined;
  if (meets !== undefined) return <span class="otvs-club">{meets} </span>;
  return player.team ? <span class="otvs-more otvs-club">{player.team} </span> : null;
}

/** One player: his picture at the outer edge, his name, his points and his game. */
function Man(props: {
  readonly player: LineupPlayerOut | null;
  readonly other: LineupPlayerOut | null;
  readonly slot: string;
  readonly current: boolean;
  /** On the other side of the table: the ring and the dot are quiet. */
  readonly theirs: boolean;
}): JSX.Element {
  const { player, slot } = props;
  if (player === null) {
    return (
      <span class="otvs-man" data-empty>
        <span class="otvs-name">Empty</span>
      </span>
    );
  }
  // A defensive player: we have his points and nothing else of him.
  if (player.position === null) {
    const points = player.scored?.toFixed(1);
    return (
      <span class="otvs-man ot-taps" data-lower={isLower(player, props.other)}>
        <Tap player={player} />
        <span class="otvs-name">
          <TapName player={player} beside />
        </span>
        <span class="otvs-line">
          <span class={points ? "otvs-pts" : "otvs-meta"}>{points ?? "not rated"}</span>
        </span>
      </span>
    );
  }
  const stage = seatStage(player);
  const when = rowWhen(player, props.current);
  const drive = driveOf(player.drive);
  const starter = slot !== "BN";
  // A slot that names his position needs no tag for it.
  const position = player.position === slot ? null : player.position;
  return (
    <span
      class="otvs-man ot-taps"
      data-lower={isLower(player, props.other)}
      data-drive={drive}
      data-theirs={props.theirs || undefined}
    >
      <Tap player={player} />
      {drive === "ball" && <span class="ot-sr">has the ball</span>}
      <strong class="otvs-name">
        <TapName player={player} beside>
          <span class="otvs-short" aria-hidden="true">
            {shortName(player.name, player.position)}
          </span>
          <span class="otvs-full">{player.name}</span>
        </TapName>{" "}
        {stage === "before" && player.injury && <StatusTag status={player.injury} />}
      </strong>
      <span class="otvs-line">
        {notRated(player) ? (
          <span class="otvs-meta">not rated</span>
        ) : (
          <Score player={player} starter={starter} />
        )}{" "}
        <span class="otvs-meta">
          {position !== null && (
            <span class="op-pos" data-pos={position}>
              {position}
            </span>
          )}{" "}
          <Guessed player={player} dotOnPhone={stage !== "before" || player.meets !== undefined} />
          <Club player={player} />
          <Now player={player} when={when} near={starter && drive === "near"} />
        </span>
      </span>
      <ManDid player={player} />
    </span>
  );
}

interface Row {
  readonly slot: string;
  readonly mine: LineupPlayerOut | null;
  readonly theirs: LineupPlayerOut | null;
}

/** Whether some of his game is still to come and he may yet score in it. One ruled out, or on
 * his bye, is projected for nothing and won't. */
function toPlay(player: LineupPlayerOut | null): boolean {
  if (player === null) return false;
  const stage = seatStage(player);
  return stage !== "done" && !(stage === "before" && player.projected === 0);
}

interface Group {
  /** The small heading over its rows; none for the table in its own order. */
  readonly head: string | null;
  readonly rows: readonly Row[];
}

/** The starters with those still to play first, once at least half the rows are done; before
 * that, and when nobody or everybody is done, in their own order. */
export function playOrder(rows: readonly Row[]): readonly Group[] {
  const left = rows.filter(({ mine, theirs }) => toPlay(mine) || toPlay(theirs));
  const done = rows.filter((row) => !left.includes(row));
  if (left.length === 0 || done.length * 2 < rows.length) return [{ head: null, rows }];
  return [
    { head: "Still to play", rows: left },
    { head: "Done", rows: done },
  ];
}

function Rows(props: {
  readonly caption: string;
  readonly heads: readonly [string, string];
  readonly groups: readonly Group[];
  readonly current: boolean;
  /** A bench row has nobody on one side when that bench is shorter: nothing is missing. */
  readonly bench?: boolean;
}): JSX.Element {
  const { groups, heads, current, bench = false } = props;
  const man = (
    player: LineupPlayerOut | null,
    other: LineupPlayerOut | null,
    slot: string,
    theirs = false,
  ) =>
    bench && player === null ? null : (
      <Man {...{ player, slot, current, theirs }} other={bench ? null : other} />
    );
  return (
    <table class="otvs-table">
      <caption class="ot-sr">{props.caption}</caption>
      <thead>
        <tr>
          <th scope="col">{heads[0]}</th>
          <th scope="col">
            <span class="ot-sr">Slot</span>
          </th>
          <th scope="col">{heads[1]}</th>
        </tr>
      </thead>
      {groups.map(({ head, rows }) => (
        <tbody key={head ?? ""}>
          {head !== null && (
            <tr class="otvs-group">
              <th scope="colgroup" colSpan={3}>
                {head}
              </th>
            </tr>
          )}
          {rows.map(({ slot, mine, theirs }, i) => (
            <tr key={`${slot}-${i}`}>
              <td>{man(mine, theirs, slot)}</td>
              <th scope="row" class="otvs-slot">
                <SlotName slot={slot} />
              </th>
              <td>{man(theirs, mine, slot, true)}</td>
            </tr>
          ))}
        </tbody>
      ))}
    </table>
  );
}

const kind = (side: MatchupSideOut): string => (side.shown === "set" ? "set" : "best");

/** What to know about whose lineup is shown: never a word on whom to start. A game that
 * isn't mine is only shown, in its teams' names. */
function Said(props: {
  readonly both: MatchupOut;
  /** My own answer; `null` over another team's game. */
  readonly lineup: LineupOut | null;
  readonly onLineup: (() => void) | undefined;
}): JSX.Element {
  const { both, lineup, onLineup } = props;
  const differs =
    lineup !== null && both.mine.shown === "set" && lineup.changes.length + lineup.holes.length > 0;
  const unknown = [both.mine, both.theirs].filter((side) => side.shown === "assumed");
  const note = (side: MatchupSideOut): string => {
    if (lineup === null)
      return `${side.name}'s set lineup isn't known here, so this is their best one.`;
    const whose = side === both.mine ? ["Your", "your"] : ["Their", "their"];
    return `${whose[0]} set lineup isn't known here, so this is ${whose[1]} best one.`;
  };
  return (
    <>
      {unknown.map((side) => (
        <p key={side.teamId} class="otl-note">
          {note(side)}
        </p>
      ))}
      {differs && (
        <p class="otl-note">
          Your set lineup isn't your best one.{" "}
          {onLineup && (
            <button type="button" class="otvs-link" onClick={onLineup}>
              See your best lineup
            </button>
          )}
        </p>
      )}
    </>
  );
}

/** The benches paired row by row, the longer one running on. */
export function benchRows(both: MatchupOut): readonly Row[] {
  const [mine, theirs] = [both.mine.bench, both.theirs.bench];
  return Array.from({ length: Math.max(mine.length, theirs.length) }, (_, i) => ({
    slot: "BN",
    mine: mine[i] ?? null,
    theirs: theirs[i] ?? null,
  }));
}

type Heads = readonly [string, string];

/** The columns' names: "Your" and "Their" in my own game. In another, each team's name alone,
 * which is all a narrow column has room for; a lineup nobody set says it is the best one. */
export function headsOf(both: MatchupOut, rival: boolean): { starters: Heads; bench: Heads } {
  if (!rival) {
    return {
      starters: [`Your ${kind(both.mine)} lineup`, `Their ${kind(both.theirs)} lineup`],
      bench: ["Your bench", "Their bench"],
    };
  }
  const named = (side: MatchupSideOut): string =>
    side.shown === "set" ? side.name : `${side.name} (best)`;
  return {
    starters: [named(both.mine), named(both.theirs)],
    bench: [both.mine.name, both.theirs.name],
  };
}

function Lineups(props: {
  readonly both: MatchupOut;
  readonly lineup: LineupOut | null;
  readonly onLineup: (() => void) | undefined;
}): JSX.Element {
  const { both } = props;
  const rival = props.lineup === null;
  const heads = headsOf(both, rival);
  const bench = benchRows(both);
  // Of an older read nobody knows who has played.
  const short = useShort() && both.current;
  const starters = short ? playOrder(both.seats) : [{ head: null, rows: both.seats }];
  return (
    <section class="ots-card otvs-card" aria-label="Both lineups, slot by slot">
      <Said {...props} />
      <WhoStood both={both} rival={rival} />
      <Rows caption="Starters" heads={heads.starters} groups={starters} current={both.current} />
      {bench.length > 0 && (
        <More label="Both benches">
          <Rows
            caption="Benches"
            heads={heads.bench}
            groups={[{ head: null, rows: bench }]}
            current={both.current}
            bench
          />
        </More>
      )}
    </section>
  );
}

/** The last good answer of each game, and the tab's answer it was read beside: one answer a
 * game, kept while the page is open. */
type Kept = Map<string | null, { readonly of: LineupOut; readonly both: MatchupOut }>;

/** Both lineups of the game on screen, read again each time the tab under them has a newer
 * answer, so the rows and the card over them are of one moment. The last good answer stays
 * until then. */
function useBoth(props: BodyProps) {
  const { serverUrl, fetch, token, platform, leagueId, username, lineup, team, kept } = props;
  const stale = props.read.kept === true;
  const [good, setGood] = useState<MatchupOut | null>(kept.get(team)?.both ?? null);
  const [failed, setFailed] = useState<Exclude<LoadedBoth, { readonly kind: "ok" }> | null>(null);
  const [tries, setTries] = useState(0);
  useEffect(() => {
    if (stale || kept.get(team)?.of === lineup) return undefined;
    let live = true;
    void loadBoth(fetch, serverUrl, token, platform, leagueId, username, team).then((answer) => {
      if (answer.kind === "ok") kept.set(team, { of: lineup, both: answer.both });
      if (!live) return;
      setFailed(answer.kind === "ok" ? null : answer);
      if (answer.kind === "ok") setGood(answer.both);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId, username, team, lineup, stale, tries]);
  return {
    good,
    failed,
    again: (): void => {
      setFailed(null);
      setTries((n) => n + 1);
    },
  };
}

/** Everyone with a row: both sides' starters and benches. */
const bothPlayers = (both: MatchupOut): readonly (LineupPlayerOut | null)[] => [
  ...both.seats.flatMap((seat) => [seat.mine, seat.theirs]),
  ...both.mine.bench,
  ...both.theirs.bench,
];

type BodyProps = VersusProps & { readonly kept: Kept };

function Body(props: BodyProps): JSX.Element {
  const { good, failed, again } = useBoth(props);
  const { onOpenTab, lineup, read } = props;
  if (failed?.kind === "needs-key") return <NeedsKey wrongKey={failed.wrongKey} />;
  if (good === null) {
    if (failed !== null)
      return <Problem what="both lineups" message={failed.message} onRetry={again} />;
    if (read.kept === true && read.failed && !read.checking)
      return (
        <Problem what="both lineups" message={read.why ?? NO_CONNECTION} onRetry={read.refresh} />
      );
    return <Loading shape="rows">Reading both lineups…</Loading>;
  }
  return (
    <>
      {failed !== null && (
        <p class="otl-note" role="status">
          Couldn't read the newest lineups, so these may be a little old.
        </p>
      )}
      <GainsOf
        answer={good}
        week={good.week}
        players={bothPlayers(good)}
        current={good.current && read.kept !== true}
      >
        <Lineups
          both={good}
          lineup={props.team === null ? lineup : null}
          onLineup={onOpenTab && ((): void => onOpenTab("lineup"))}
        />
      </GainsOf>
    </>
  );
}

/** Over the rows: my own matchup card, or the score of the game stepped to. */
function Over(props: VersusProps): JSX.Element {
  const { lineup, team } = props;
  const rival = rivalGame(lineup, team);
  if (rival !== null) return <RivalScore game={rival.game} around={lineup.around ?? null} />;
  const changes = lineup.changes.length + lineup.holes.filter((hole) => hole.fix !== null).length;
  return (
    <>
      <MatchupCard
        lineup={lineup}
        changes={changes}
        kept={props.read.kept === true}
        pickup={props.pickup}
      />
      <ScorePin lineup={lineup} />
    </>
  );
}

export function Versus(props: VersusProps): JSX.Element {
  const kept = useRef<Kept>(new Map());
  const top = useRef<HTMLDivElement>(null);
  // A new page: it starts at its top, with focus on the way back.
  useLayoutEffect(() => {
    globalThis.scrollTo?.(0, 0);
    top.current?.querySelector("button")?.focus({ preventScroll: true });
    const was = document.title;
    document.title = pageTitle(BOTH_LABEL, "League");
    return () => {
      document.title = was;
    };
  }, []);
  return (
    <div ref={top} class="otvs-page" role="group" aria-label={BOTH_LABEL}>
      <style>{BOTH_CSS}</style>
      <Back to={props.tab} title={BOTH_LABEL} onBack={props.onBack} />
      <GameSteps steps={stepsOf(props.lineup)} team={props.team} onStep={props.onStep} />
      <Over {...props} />
      <Body key={props.team ?? ""} {...props} kept={kept.current} />
    </div>
  );
}
