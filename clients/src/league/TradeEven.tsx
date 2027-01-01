/**
 * Under a lopsided trade (issue #2951): one player at a time who would bring the two sides
 * closer, checked with a tap. Closer is not accepted: nothing here says what anyone will
 * answer (docs/TRADES.md, "Closer to even").
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { EvenPlayerOut, TradeAnalysisOut, TradeRequest } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { ProblemRow } from "../site/Problem";
import type { LeagueFetch, Platform } from "./load";
import { Loading } from "./Loading";
import { Pic } from "./pics";
import { loadTradeEven, signed, type LoadedTradeEven } from "./trade-load";
import { THEIR_LIMIT } from "./TradeTheirLoss";

export interface EvenFrom {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

/** The player a tap put into the trade, to take out again. */
export interface Added {
  readonly playerId: string;
  readonly name: string;
  readonly teamId: string;
}

const weekly = (value: number, weeks: number): number =>
  Math.round((value / Math.max(weeks, 1)) * 10) / 10;

/** Which way the trade is lopsided for the person: "even" (the other team loses a lot),
 * "more" (the person does), or null. The server's rule (trades/even.py). */
export function lopsided(analysis: TradeAnalysisOut, you: string | null): "even" | "more" | null {
  const mine = analysis.sides.find((s) => s.teamId === you);
  const them = analysis.sides.find((s) => s.teamId !== you);
  if (mine === undefined || them === undefined) return null;
  if (analysis.sides.some((s) => s.gets.some((p) => p.unrated === true))) return null;
  const a = weekly(mine.value, analysis.weeksCounted);
  const b = weekly(them.value, analysis.weeksCounted);
  if (-b > THEIR_LIMIT && a >= 0) return "even";
  return -a > THEIR_LIMIT && b >= 0 ? "more" : null;
}

export interface TradeEvenProps {
  readonly from: EvenFrom;
  /** The trade that was checked, as it was sent. */
  readonly asked: TradeRequest;
  readonly analysis: TradeAnalysisOut;
  readonly you: string | null;
  /** The person's players no row may name ("Keep these"). */
  readonly keep: readonly string[];
  readonly added: Added | null;
  readonly onAdd: (added: Added) => void;
  readonly onUndo: () => void;
}

export function TradeEven(props: TradeEvenProps): JSX.Element | null {
  const { added, analysis, you } = props;
  const way = lopsided(analysis, you);
  if (way === null && added === null) return null;
  return (
    <div class="otl-even">
      {added !== null && (
        <p class="otl-even-added">
          Added {added.name}.{" "}
          <button type="button" class="otl-loss-find" onClick={props.onUndo}>
            Undo
          </button>
        </p>
      )}
      {way !== null && you !== null && <Rows {...props} way={way} you={you} />}
    </div>
  );
}

function useEven(props: TradeEvenProps & { readonly you: string }) {
  const { from, asked, you, keep } = props;
  const [loaded, setLoaded] = useState<LoadedTradeEven | null>(null);
  const [attempt, setAttempt] = useState(0);
  const key = JSON.stringify({ ...asked, team: you, keep });
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const { fetch, serverUrl, token, platform, leagueId } = from;
    const body = { ...asked, team: you, keep: [...keep] };
    void loadTradeEven(fetch, serverUrl, token, platform, leagueId, body).then((r) => {
      if (live) setLoaded(r);
    });
    return () => {
      live = false;
    };
  }, [key, attempt]);
  return { loaded, again: () => setAttempt((n) => n + 1) };
}

function Rows(
  props: TradeEvenProps & { readonly way: "even" | "more"; readonly you: string },
): JSX.Element {
  const { loaded, again } = useEven(props);
  const title = props.way === "even" ? "Closer to even" : "Ask for more";
  return (
    <section aria-labelledby="otl-even-title" aria-live="polite">
      <h3 id="otl-even-title">{title}</h3>
      {loaded === null && <Loading shape="none">Looking for one player who would even it…</Loading>}
      {loaded !== null && loaded.kind !== "ok" && (
        <ProblemRow
          part={title}
          message={"message" in loaded ? loaded.message : "Sign in again."}
          onRetry={again}
        />
      )}
      {loaded?.kind === "ok" && loaded.even.players.length === 0 && (
        <p class="otl-team-sub">No single player makes this closer without hurting you.</p>
      )}
      {loaded?.kind === "ok" && (
        <ul class="otl-even-list">
          {loaded.even.players.map((row) => (
            <Row
              key={row.player.playerId}
              row={row}
              weeks={loaded.even.weeksCounted}
              you={props.you}
              verb={props.way === "even" ? "Add" : "Ask for"}
              onAdd={props.onAdd}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

function Row(props: {
  readonly row: EvenPlayerOut;
  readonly weeks: number;
  readonly you: string;
  readonly verb: string;
  readonly onAdd: (added: Added) => void;
}): JSX.Element {
  const { row, weeks, you } = props;
  const value = (mine: boolean): string => {
    const side = row.sides.find((s) => (s.teamId === you) === mine);
    return signed((side?.value ?? 0) / Math.max(weeks, 1));
  };
  const added = { playerId: row.player.playerId, name: row.player.name, teamId: row.fromTeam };
  return (
    <li class="ot-taps">
      <Tap player={row.player} size="s" alone pic={<Pic player={row.player} size="s" />} />
      <button type="button" class="otl-even-row" onClick={() => props.onAdd(added)}>
        <span class="otl-tface-words">
          <strong>
            {props.verb} {row.player.name}
          </strong>{" "}
          <span class="otl-team-sub">
            you {value(true)}, they {value(false)} a week
          </span>
        </span>
      </button>
    </li>
  );
}
