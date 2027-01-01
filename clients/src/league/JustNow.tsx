/**
 * "Just now" under the score while games are on (issue #2007): what changed for a starter of
 * yours or of your opponent's, as the server saw it between two reads of the week's stats.
 * It comes with the matchup answer, asked again each time the tab has a newer one, so never
 * faster than the live pace. Nothing slides or flashes. Loaded with `import()`.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, LineupPlayerOut, MatchupOut, MomentOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { Tap } from "../player/Tap";
import { loadBoth } from "./both-load";
import { ageText, type LeagueFetch, type Platform } from "./load";

export interface JustNowProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  /** The tab's answer: a new one means a new look. */
  readonly lineup: LineupOut;
  readonly now: number;
}

const FIRST = 3;
/** New lines are read out at most this often. */
const SAID_EVERY_MS = 60_000;

const CSS = `
.otjn > h2 { margin-bottom: var(--ot-space-2); }
.otjn-list { list-style: none; margin: 0; padding: 0; }
.otjn-row { display: flex; align-items: center; gap: var(--ot-space-2); min-height: 56px; padding: var(--ot-space-2) 0; border-bottom: 1px solid var(--ot-line); }
.otjn-row[data-side="theirs"] { flex-direction: row-reverse; text-align: right; }
.otjn-row > :is(.op-lead, .ot-tap) { flex: none; margin: 0; }
.otjn-what { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.otjn-who { display: block; color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otjn-words { display: block; font-size: var(--ot-text-sm); font-weight: 600; }
.otjn-points { flex: none; font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; font-variant-numeric: tabular-nums; }
.otjn-points[data-up="false"] { color: var(--ot-bad); }
.ots-frame .otjn-all { min-height: 44px; margin-top: var(--ot-space-2); }
.otjn > .otl-note { margin: var(--ot-space-2) 0 0; }
`;

const signed = (points: number): string =>
  `${points < 0 ? "−" : "+"}${Math.abs(points).toFixed(1)}`;

const ago = (at: string, now: number): string => ageText(at, now).replace(" old", " ago");

/** The starters of both sides, by id: who a line is about. */
const starters = (both: MatchupOut): ReadonlyMap<string, LineupPlayerOut> =>
  new Map(
    both.seats
      .flatMap(({ mine, theirs }) => [mine, theirs])
      .flatMap((p) => (p === null ? [] : [[p.playerId, p] as const])),
  );

const sentence = (moment: MomentOut, player: LineupPlayerOut): string =>
  `${moment.side === "mine" ? "Yours" : "Theirs"}: ${player.name}, ${moment.words}, ` +
  `${signed(moment.points)} points`;

/** The newest line, to be read out: no more than one a minute. */
function useSaid(newest: string, lineup: LineupOut): string {
  const [said, setSaid] = useState("");
  const last = useRef({ at: 0, words: "" });
  useEffect(() => {
    const { at, words } = last.current;
    if (newest === "" || newest === words || Date.now() - at < SAID_EVERY_MS) return;
    // What stood there as the page opened is not news.
    if (at !== 0 || words !== "") setSaid(newest);
    last.current = { at: words === "" ? 0 : Date.now(), words: newest };
  }, [newest, lineup]);
  return said;
}

function Line(props: {
  readonly moment: MomentOut;
  readonly player: LineupPlayerOut;
  readonly now: number;
}): JSX.Element {
  const { moment, player } = props;
  return (
    <li class="otjn-row ot-taps" data-side={moment.side}>
      <Tap player={player} />
      <span class="otjn-what">
        <span class="otjn-words">{moment.words}</span>
        <span class="otjn-who">
          {moment.side === "mine" ? "Yours" : "Theirs"} ·{" "}
          {player.position === null ? player.name : shortName(player.name, player.position)} ·{" "}
          {ago(moment.at, props.now)}
        </span>
      </span>
      <span class="otjn-points" data-up={moment.points >= 0}>
        {signed(moment.points)}
      </span>
    </li>
  );
}

export function JustNow(props: JustNowProps): JSX.Element | null {
  const { serverUrl, fetch, token, platform, leagueId, username, lineup, now } = props;
  const [both, setBoth] = useState<MatchupOut | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => {
    let live = true;
    // A read that fails leaves the last list up: the tab says what it couldn't read.
    void loadBoth(fetch, serverUrl, token, platform, leagueId, username).then((answer) => {
      if (live && answer.kind === "ok") setBoth(answer.both);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId, username, lineup]);
  const players = both === null ? null : starters(both);
  const lines = (both?.moments ?? []).flatMap((moment) => {
    const player = players?.get(moment.playerId);
    return player === undefined ? [] : [{ moment, player }];
  });
  const newest = lines[0] === undefined ? "" : sentence(lines[0].moment, lines[0].player);
  const said = useSaid(newest, lineup);
  if (lines.length === 0 || both === null) return null;
  const since = both.momentsSince;
  return (
    <section class="ots-card otjn" aria-labelledby="otjn-title">
      <style>{CSS}</style>
      <h2 id="otjn-title">Just now</h2>
      <p class="ot-sr" role="status">
        {said}
      </p>
      <ul class="otjn-list">
        {(all ? lines : lines.slice(0, FIRST)).map(({ moment, player }) => (
          <Line
            key={`${moment.at}-${moment.playerId}-${moment.words}`}
            moment={moment}
            player={player}
            now={now}
          />
        ))}
      </ul>
      {lines.length > FIRST && (
        <button
          type="button"
          class="ot-btn otjn-all"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? "Show fewer" : "Show all"}
        </button>
      )}
      {since !== undefined && (
        <p class="otl-note">
          Since {new Date(since).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}.
        </p>
      )}
    </section>
  );
}
