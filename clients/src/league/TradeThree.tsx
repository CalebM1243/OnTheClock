/**
 * "Check a trade" with a third team (issue #2982, Sleeper only; docs/TRADES.md, "Three
 * teams"): three sides, where each picked player goes, and one line of answer a team.
 * Fetched when "Add a third team" is first tapped. Nothing is sent to the league.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type {
  TradeLeagueOut,
  TradeSideOut,
  TradeTeamOut,
  TradeThreeOut,
  TradeThreeRequest,
} from "../core/api.gen";
import { TeamTap } from "./TeamTap";
import { CopyText } from "./CopyText";
import { GoLink, type Go } from "./GoLink";
import { More } from "./More";
import { NeedsKey } from "./NeedsKey";
import { Change, toneFor } from "./TradeAnswer";
import { TeamCard, type Goes } from "./TradePicker";
import { Faces, names, teamNumber } from "./TradePieces";
import { analyzeThree, type LoadedThree, type LoadedTradeLeague } from "./trade-load";
import type { LeagueFetch, Platform } from "./load";
import type { KeptThree } from "./trade-kept";

export interface ThreeProps {
  readonly league: Extract<LoadedTradeLeague, { kind: "ok" }>["league"];
  readonly from: {
    readonly fetch: LeagueFetch;
    readonly serverUrl: string;
    readonly token: string;
    readonly platform: Platform;
    readonly leagueId: string;
  };
  /** The first two sides: the same picks the two-team check holds. */
  readonly picks: {
    readonly teamA: string;
    readonly teamB: string;
    readonly givesA: ReadonlySet<string>;
    readonly givesB: ReadonlySet<string>;
    readonly filled: number;
    readonly pickA: (id: string) => void;
    readonly pickB: (id: string) => void;
    readonly giveA: (next: ReadonlySet<string>) => void;
    readonly giveB: (next: ReadonlySet<string>) => void;
  };
  readonly three: KeptThree;
  readonly onThree: (next: KeptThree) => void;
  readonly onRemove: () => void;
  /** Opened by its button just now (not restored with the tab): it takes the keyboard. */
  readonly takeFocus: boolean;
}

interface Side {
  readonly team: TradeTeamOut;
  readonly gives: ReadonlySet<string>;
}

/** The three sides in order: the trade goes round them unless a player is moved. */
function sidesOf(props: ThreeProps): readonly Side[] {
  const { league, picks, three } = props;
  const rows = [
    [picks.teamA, picks.givesA],
    [picks.teamB, picks.givesB],
    [three.teamC, new Set(three.givesC)],
  ] as const;
  return rows.flatMap(([id, gives]) => {
    const team = league.teams.find((t) => t.teamId === id);
    return team === undefined ? [] : [{ team, gives }];
  });
}

/** Where a player of side `from` goes: where he was moved to, else the next team round. */
function goingTo(sides: readonly Side[], from: number, player: string, kept: KeptThree): Side {
  const moved = sides.find((s, i) => i !== from && s.team.teamId === kept.to[player]);
  return moved ?? (sides[(from + 1) % sides.length] as Side);
}

function requestOf(sides: readonly Side[], three: KeptThree): TradeThreeRequest {
  return {
    sides: sides.map((s, i) => ({
      team: s.team.teamId,
      gives: [...s.gives]
        .sort()
        .map((player) => ({ player, to: goingTo(sides, i, player, three).team.teamId })),
    })),
  };
}

/** What still keeps the trade from being checked, in words. */
export function missing(sides: readonly Side[], request: TradeThreeRequest): readonly string[] {
  return sides.flatMap((s) => {
    const you = s.team.mine;
    const got = request.sides.some((o) => o.gives.some((m) => m.to === s.team.teamId));
    const lines = [];
    if (s.gives.size === 0)
      lines.push(you ? "You give nobody yet." : `${s.team.label} gives nobody yet.`);
    if (!got) lines.push(you ? "You get nobody yet." : `${s.team.label} gets nobody yet.`);
    return lines;
  });
}

/** The newest question's answer, shown only while the sides are as they were asked. */
function useThreeCheck(props: ThreeProps, request: TradeThreeRequest, ready: boolean) {
  const key = JSON.stringify(request);
  const [got, setGot] = useState<{ key: string; result: LoadedThree | "busy" } | null>(null);
  const latest = useRef("");
  const check = (): void => {
    const { fetch, serverUrl, token, platform, leagueId } = props.from;
    latest.current = key;
    setGot({ key, result: "busy" });
    void analyzeThree(fetch, serverUrl, token, platform, leagueId, request).then((result) => {
      if (latest.current === key) setGot({ key, result });
    });
  };
  // Back in the tab with a trade that had its answer: ask once more, so it is never old.
  useEffect(() => {
    if (props.three.checked && ready) check();
  }, []);
  const result = got?.key === key ? got.result : null;
  const answered = result !== null && result !== "busy" && result.kind === "ok";
  // Written down as it changes, like the two-team check.
  const checked = answered || (props.three.checked && result === "busy");
  useEffect(() => {
    if (props.three.checked !== checked) props.onThree({ ...props.three, checked });
  }, [checked]);
  return { result, check };
}

export function TradeThree(props: ThreeProps): JSX.Element {
  const sides = sidesOf(props);
  const request = requestOf(sides, props.three);
  const lines = missing(sides, request);
  const { result, check } = useThreeCheck(props, request, lines.length === 0);
  // The button that opened the third side left with the two: its heading goes on.
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (props.takeFocus) box.current?.querySelectorAll("h2")[2]?.focus();
  }, []);
  const busy = result === "busy";
  return (
    <div ref={box} class="otl-analyzer" data-analyzer>
      <Sides {...props} sides={sides} />
      <button type="button" class="otl-loss-find otl-third" onClick={props.onRemove}>
        Remove the third team
      </button>
      {lines.length > 0 ? (
        <ul class="otl-unmet" aria-live="polite">
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      ) : (
        (result === null || busy) && (
          <div class="otl-analyze-bar otl-picking">
            <button
              type="button"
              class="ot-btn"
              data-kind="primary"
              data-analyze
              disabled={busy}
              data-busy={busy}
              onClick={check}
            >
              {busy ? "Analyzing…" : "Check the trade"}
            </button>
          </div>
        )
      )}
      {result !== null && result !== "busy" && (
        <ThreeResult
          result={result}
          league={props.league}
          go={{ platform: props.from.platform, leagueId: props.from.leagueId }}
        />
      )}
    </div>
  );
}

/** The three rosters, each chosen player saying where he goes. */
function Sides(props: ThreeProps & { readonly sides: readonly Side[] }): JSX.Element {
  const { sides, picks, three, onThree, league } = props;
  const goes =
    (from: number) =>
    (player: { readonly playerId: string }): Goes => {
      const to = goingTo(sides, from, player.playerId, three);
      const other = sides.find((s, i) => i !== from && s !== to) ?? to;
      const name = (side: Side) => (side.team.mine ? "you" : side.team.label);
      return {
        to: name(to),
        other: name(other),
        move: () =>
          onThree({ ...three, to: { ...three.to, [player.playerId]: other.team.teamId } }),
      };
    };
  const change = [
    { team: picks.pickA, gives: picks.giveA },
    { team: picks.pickB, gives: picks.giveB },
    {
      team: (teamC: string) => onThree({ ...three, teamC, givesC: [] }),
      gives: (next: ReadonlySet<string>) => onThree({ ...three, givesC: [...next] }),
    },
  ];
  return (
    <div class="otl-trade-cols otl-trade-three">
      {sides.map((side, i) => {
        const words = ["First", "Second", "Third"][i] ?? "";
        const rest = sides.filter((_, j) => j !== i).map((s) => s.team.teamId);
        return (
          <TeamCard
            key={words}
            title={side.team.mine ? "You give" : `${words} team gives`}
            first={i === 0}
            // The third roster opens with it; the two already picked stay as they were.
            fromStart={i === 2}
            nothing={side.gives.size === 0}
            filled={picks.filled}
            league={league}
            team={side.team}
            exclude={rest[0] ?? null}
            also={rest[1]}
            gives={side.gives}
            onTeam={(id) => change[i]?.team(id)}
            onGives={(next) => change[i]?.gives(next)}
            onFind={null}
            named={null}
            goes={goes(i)}
          />
        );
      })}
    </div>
  );
}

/** "A and B", "A, B and C". */
const joined = (words: readonly string[]): string =>
  words.length < 2
    ? (words[0] ?? "")
    : `${words.slice(0, -1).join(", ")} and ${words.at(-1) ?? ""}`;

/** Who gains most and who loses, by the same line between better and even as a two-team
 * check. */
export function whoWins(sides: readonly TradeSideOut[], you: string | null): string {
  const name = (s: TradeSideOut) => (s.teamId === you ? "You" : s.label);
  const best = sides.reduce((a, b) => (b.value > a.value ? b : a));
  const losers = sides.filter((s) => toneFor(s.value) === "down");
  const gains =
    toneFor(best.value) === "up"
      ? `${name(best)} ${best.teamId === you ? "gain" : "gains"} most.`
      : "Nobody gains much.";
  if (losers.length === 0) return `${gains} Nobody loses much.`;
  const alone = losers.length === 1 && losers[0]?.teamId !== you;
  return `${gains} ${joined(losers.map(name))} ${alone ? "loses" : "lose"}.`;
}

/** The trade to copy, naming all three teams: what each sends and to whom. */
export function threeSentence(answer: TradeThreeOut, league: TradeLeagueOut): string {
  const you = league.teams.find((t) => t.mine)?.teamId ?? null;
  const name = (id: string) =>
    id === you ? "me" : (answer.sides.find((s) => s.teamId === id)?.label ?? id);
  const parts = answer.sides.map((s) => {
    const sent = answer.sides
      .filter((o) => o.teamId !== s.teamId)
      .flatMap((o) => {
        const players = o.gets.filter((p) => s.gives.some((g) => g.playerId === p.playerId));
        return players.length === 0
          ? []
          : [`${joined(players.map((p) => p.name))} to ${name(o.teamId)}`];
      });
    const who = s.teamId === you ? "I send" : `${s.label} sends`;
    return `${who} ${sent.join(" and ")}.`;
  });
  return `Three-team trade: ${parts.join(" ")}`;
}

function ThreeResult(props: {
  readonly result: LoadedThree;
  readonly league: TradeLeagueOut;
  readonly go: Go;
}): JSX.Element {
  const { result, league, go } = props;
  const shown = useRef<HTMLElement>(null);
  useEffect(() => {
    shown.current?.scrollIntoView?.({ block: "nearest" });
    if (document.activeElement === document.body) shown.current?.focus({ preventScroll: true });
  }, [result]);
  if (result.kind === "needs-key") return <NeedsKey wrongKey={result.wrongKey} />;
  if (result.kind !== "ok") {
    return (
      <p class="otd-problem" role="alert">
        {result.message}
      </p>
    );
  }
  const { answer } = result;
  const you = league.teams.find((t) => t.mine)?.teamId ?? null;
  const unrated = answer.sides.flatMap((s) => s.gets.filter((p) => p.unrated === true));
  const judged = unrated.length === 0;
  const ordered = [...answer.sides].sort(
    (a, b) => Number(b.teamId === you) - Number(a.teamId === you),
  );
  return (
    <section
      ref={shown}
      class="ots-card otl-topcard otl-answer"
      aria-labelledby="otl-three-result"
      aria-live="polite"
      tabIndex={-1}
    >
      <h2 id="otl-three-result">{judged ? "What this trade changes" : "Not judged"}</h2>
      <p class="otl-trade-confidence">
        {judged
          ? whoWins(answer.sides, you)
          : `We don't rate ${joined(unrated.map((p) => p.name))}, so we can't say who gains.`}
      </p>
      <div class="otl-halves otl-three-halves">
        {ordered.map((side) => (
          <ThreeSideView
            key={side.teamId}
            side={side}
            weeks={answer.weeksCounted}
            you={side.teamId === you}
            judged={judged}
          />
        ))}
      </div>
      {you !== null && league.tradesOff !== true && answer.sides.some((s) => s.teamId === you) && (
        <div class="otl-send">
          <h3>Next</h3>
          <div class="otl-send-row">
            <GoLink go={go} />
            <CopyText
              label="Copy the offer"
              name="The offer, ready to copy"
              text={threeSentence(answer, league)}
            />
          </div>
        </div>
      )}
      <More label="How far to trust this">
        <p class="otl-note">
          Estimate, not a promise, and not advice on whether to accept. Each team's number is the
          change in its best starting lineup's projected points over weeks {answer.week} to{" "}
          {answer.week + answer.weeksCounted - 1}, worked out as for a trade between two teams. Not
          checked against real three-team trades.
          {answer.byesKnown ? "" : " Byes are missing from the numbers."}
        </p>
      </More>
    </section>
  );
}

function ThreeSideView(props: {
  readonly side: TradeSideOut;
  readonly weeks: number;
  readonly you: boolean;
  readonly judged: boolean;
}): JSX.Element {
  const { side, you } = props;
  return (
    <div class="otl-trade-side">
      <div class="otl-half-team ot-taps">
        <TeamTap team={teamNumber(side.teamId)} name={side.label} mine={you} />
        <h3>{you ? `${side.label} (you)` : side.label}</h3>
        {props.judged && <Change total={side.value} weeks={props.weeks} />}
      </div>
      <div>
        <h4>{you ? "You give" : "Gives"}</h4>
        <Faces players={side.gives} />
      </div>
      <div>
        <h4>{you ? "You get" : "Gets"}</h4>
        <Faces players={side.gets} />
      </div>
      {side.dropped.length > 0 && (
        <p class="otl-team-sub">Has to drop {names(side.dropped, ", ")} to fit the roster.</p>
      )}
    </div>
  );
}
