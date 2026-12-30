/**
 * The line of a person's chance that the server kept (issue #2182): every reading of the
 * week's games, from any device and from the phone alerts, with the biggest turn marked.
 * Asked for only when the fold is opened.
 */
import type { JSX } from "preact";
import { useContext, useEffect, useState } from "preact/hooks";

import type { ChanceLineOut, ChanceTurnOut, LineupOut } from "../core/api.gen";
import { clock } from "../core/clock";
import { ChanceContext, type Look, type Whose } from "./chance-seen";
import { Drawing, lineWords, runsOf } from "./ChanceLine";
import { OnlyPages } from "./limit";
import { chance } from "./lineup-words";
import { failure, request } from "./load";
import { stageOf } from "./matchup-words";

/** As the server counts it: longer than this unseen, and nobody was looking. */
const AWAY_MS = 20 * 60 * 1000;
const SHORTEST_MS = 10 * 60 * 1000;
const NOT_YET =
  "No line yet. It is kept while this page is open during a game, or your alerts are on.";

type Loaded =
  | { readonly kind: "ok"; readonly line: ChanceLineOut }
  | { readonly kind: "problem"; readonly message: string };

async function load(whose: Whose, week: number): Promise<Loaded> {
  const { read, platform, leagueId } = whose;
  if (read === undefined) return { kind: "problem", message: NOT_YET };
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/chance-line?week=${week}`;
  const got = await request<Loaded>(
    read.fetch,
    read.serverUrl,
    read.token,
    path,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_YET);
      const line = (await answer.json()) as Partial<ChanceLineOut> | null;
      return Array.isArray(line?.points)
        ? { kind: "ok", line: line as ChanceLineOut }
        : { kind: "problem", message: NOT_YET };
    },
    20_000,
  );
  if (got.kind === "needs-key") return { kind: "problem", message: "Sign in to see this." };
  return got.kind === "stale" ? { kind: "problem", message: got.message } : got;
}

/** The most room a stretch gets across the drawing: the days between one game and the next
 * would otherwise squeeze Sunday into a sliver. Longer than {@link AWAY_MS}, so a gap stays
 * a gap. */
const WIDEST_MS = 60 * 60 * 1000;

/** Where a time stands once no stretch between two looks is wider than that. */
export function squeezed(looks: readonly Look[]): (at: number) => number {
  const placed: [number, number][] = [];
  for (const [at] of looks) {
    const [was, stood] = placed.at(-1) ?? [at, 0];
    placed.push([at, stood + Math.min(at - was, WIDEST_MS)]);
  }
  return (when) => {
    const next = placed.findIndex(([at]) => at >= when);
    if (next <= 0) return next === 0 ? 0 : (placed.at(-1)?.[1] ?? 0);
    const [from, start] = placed[next - 1] ?? [0, 0];
    const [to, end] = placed[next] ?? [0, 0];
    return start + ((when - from) / (to - from)) * (end - start);
  };
}

/** A time of day, with the day's name once the line runs over more than one. */
export function timeOf(first: number, last: number): (at: number) => string {
  const days = new Date(first).toDateString() !== new Date(last).toDateString();
  return (at) => {
    const time = clock(new Date(at));
    return days
      ? `${new Date(at).toLocaleDateString(undefined, { weekday: "short" })} ${time}`
      : time;
  };
}

/** A stretch where nothing changed is its two ends. */
export function looksOf(line: ChanceLineOut): readonly Look[] {
  return line.points.flatMap((point): Look[] => {
    const at = Date.parse(point.at);
    const until = Date.parse(point.until);
    return until > at
      ? [
          [at, point.chance],
          [until, point.chance],
        ]
      : [[at, point.chance]];
  });
}

export function turnWords(
  turn: ChanceTurnOut,
  time: (at: number) => string = (at) => clock(new Date(at)),
): string {
  const when = time(Date.parse(turn.at));
  const step = `Biggest turn: ${when}, from ${chance(turn.before)} to ${chance(turn.after)}`;
  if (turn.news) return `${step}, on news, not points.`;
  if (turn.player === null) return `${step}.`;
  return `${step}, ${turn.player} ${turn.by > 0 ? "scored" : "lost points"}.`;
}

/** Whether there is enough of it to draw, and it is this team's. */
function drawable(lineup: LineupOut, line: ChanceLineOut): readonly Look[] | null {
  if (lineup.teamId && line.teamId !== lineup.teamId) return null;
  const looks = looksOf(line);
  const span = (looks.at(-1)?.[0] ?? 0) - (looks[0]?.[0] ?? 0);
  return looks.length < 2 || span < SHORTEST_MS ? null : looks;
}

function Kept(props: {
  readonly line: ChanceLineOut;
  readonly looks: readonly Look[];
}): JSX.Element {
  const { line, looks } = props;
  const first = looks[0]?.[0] ?? 0;
  const last = looks.at(-1) ?? [0, 0];
  const time = timeOf(first, last[0]);
  const place = squeezed(looks);
  const marks = (line.kickoffs ?? []).map((at) => Date.parse(at));
  const turn = line.turn;
  const gaps = runsOf(looks, AWAY_MS).length > 1;
  return (
    <>
      <Drawing
        looks={looks.map(([at, value]): Look => [place(at), value])}
        away={AWAY_MS}
        marks={marks.map((at) => place(Math.max(first, at)))}
        turn={turn === null ? null : [place(Date.parse(turn.at)), turn.after]}
      />
      {marks.length > 0 && <p class="otl-trail-words">Kickoffs: {marks.map(time).join(", ")}</p>}
      <p class="otl-trail-words">
        {lineWords(looks, false, time)} · {chance(last[1])} at {time(last[0])}
      </p>
      {turn !== null && <p class="otl-trail-words">{turnWords(turn, time)}</p>}
      {gaps && <p class="otl-trail-words">Dotted: nobody was looking.</p>}
    </>
  );
}

/** The whole line the server kept, behind a tap, in a card of its own under the starters:
 * not in the matchup card, so the first thing to do stays on a phone's first screen. Once a
 * game of the week has started; never in the sample league, which keeps nothing. */
export function KeptFold(props: { readonly lineup: LineupOut }): JSX.Element | null {
  const { lineup } = props;
  const whose = useContext(ChanceContext);
  const whole = useContext(OnlyPages) === null;
  const [open, setOpen] = useState(false);
  const [got, setGot] = useState<Loaded | null>(null);
  const offered = whole && whose?.read !== undefined && stageOf(lineup) !== "before";
  useEffect(() => {
    if (!offered || !open) return undefined;
    let wanted = true;
    void load(whose, lineup.week).then((loaded) => {
      if (wanted) setGot(loaded);
    });
    return () => {
      wanted = false;
    };
    // A new lineup answer may have been kept too.
  }, [offered, open, lineup]);
  if (!offered) return null;
  const kept = got?.kind === "ok" ? drawable(lineup, got.line) : null;
  return (
    <details class="ots-card otl-kept" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Your chance over the week</summary>
      {got?.kind === "ok" && kept !== null ? (
        <Kept line={got.line} looks={kept} />
      ) : (
        <p class="otl-trail-words" role="status">
          {got === null ? "Reading the line…" : got.kind === "problem" ? got.message : NOT_YET}
        </p>
      )}
    </details>
  );
}
