/** "The draft board, colored": every pick where it was made, colored by how it turned
 * out, with a Play button that fills it in pick by pick (issue #2310). */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { SeasonDraftPick, SeasonDraftReport } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { Tap } from "../player/Tap";
import { TeamDisc } from "../site/TeamDisc";
import { teamLabel, type TeamNames } from "./names";
import { takeBoardWish } from "./board-wish";
import { resultBoard, standouts, step, widest, type Board, type Column } from "./result-board";

/** How long Play takes to fill the board. */
export const PLAY_MS = 20_000;

const still = (): boolean =>
  globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

/** How many picks show: all of them, until Play starts over. */
function usePlay(total: number) {
  const [shown, setShown] = useState(total);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return undefined;
    const timer = setInterval(
      () => setShown((n) => Math.min(total, n + 1)),
      PLAY_MS / Math.max(total, 1),
    );
    return () => clearInterval(timer);
  }, [playing, total]);
  useEffect(() => {
    if (playing && shown >= total) setPlaying(false);
  }, [playing, shown, total]);
  return {
    shown,
    playing,
    toggle: (): void => {
      if (!playing && shown >= total) setShown(0);
      setPlaying(!playing);
    },
    seek: (to: number): void => {
      setPlaying(false);
      setShown(to);
    },
  };
}

function Controls(props: { total: number; play: ReturnType<typeof usePlay> }): JSX.Element {
  const { total, play } = props;
  const word = play.playing ? "Pause" : play.shown < total ? "Carry on" : "Play";
  return (
    <div class="otrb-play">
      <button type="button" class="ot-btn" onClick={play.toggle}>
        {word}
      </button>
      <input
        type="range"
        min="0"
        max={total}
        value={play.shown}
        aria-label="Picks shown"
        aria-valuetext={`${play.shown} of ${total} picks`}
        onInput={(e) => play.seek(Number(e.currentTarget.value))}
      />
      <span class="otrb-count">
        {play.shown} of {total}
      </span>
    </div>
  );
}

function signedWhole(value: number): string {
  const whole = Math.round(value);
  return whole > 0 ? `+${whole}` : `${whole}`;
}

interface CellProps {
  readonly pick: SeasonDraftPick;
  readonly column: Column;
  readonly names: TeamNames;
  readonly auction: boolean;
  readonly scale: number;
  readonly bySleeperId?: boolean | undefined;
}

/** His picture, short name, position and points against the slot; a traded pick carries
 * its owner's badge. */
function Picked(props: CellProps): JSX.Element {
  const { pick, column, names, auction } = props;
  const player = {
    playerId: pick.playerId ?? "",
    name: pick.name,
    position: pick.position,
    team: pick.club ?? null,
    bySleeperId: props.bySleeperId,
  };
  const said = pick.keeper ? "kept" : pick.unrated === true ? "–" : signedWhole(pick.over);
  return (
    <div class="ot-taps otrb-pick">
      <Tap player={player} size="s" />
      <span class="otrb-name" title={pick.name}>
        {shortName(pick.name, pick.position)}
      </span>
      <span class="otrb-line">
        {pick.position ?? "?"}
        {auction && pick.amount !== null ? ` · $${pick.amount}` : ""}
        <b>{said}</b>
      </span>
      {pick.team !== column.team && (
        <span class="otrb-owner" title={`Picked by ${teamLabel(names, pick.team)}`}>
          <TeamDisc team={pick.team} name={teamLabel(names, pick.team)} size="s" />
          <span class="ot-sr">Picked by {teamLabel(names, pick.team)}</span>
        </span>
      )}
    </div>
  );
}

function Head(props: {
  readonly column: Column;
  readonly names: TeamNames;
  readonly only: boolean;
  readonly onPress: () => void;
}): JSX.Element {
  const { column, names, only } = props;
  const name = teamLabel(names, column.team);
  return (
    <th scope="col">
      <button type="button" aria-pressed={only} title={name} onClick={props.onPress}>
        <TeamDisc team={column.team} name={name} size="s" />
        <span class="otrb-team">{name}</span>
        {column.grade !== "" && <b>{column.grade}</b>}
      </button>
    </th>
  );
}

export function Grid(props: {
  readonly board: Board;
  readonly names: TeamNames;
  readonly auction: boolean;
  readonly shown: number;
  /** The players' ids are Sleeper's although the league may not be. */
  readonly bySleeperId?: boolean;
}): JSX.Element {
  const { board, names, auction, shown } = props;
  const [only, setOnly] = useState<number | null>(null);
  const scale = widest(board.order);
  const made = new Set(board.order.slice(0, shown).map((p) => p.pickNo));
  const out = shown >= board.order.length ? standouts(board.order) : new Set<number>();
  return (
    <div class="otrb-box" role="region" aria-label="Draft board" tabIndex={0}>
      <table
        class="otrb-grid"
        style={{ "--teams": board.columns.length }}
        data-only={only === null ? undefined : ""}
      >
        <thead>
          <tr>
            <th scope="col">
              <span class="ot-sr">{auction ? "Player" : "Round"}</span>
            </th>
            {board.columns.map((column, c) => (
              <Head
                key={column.team}
                column={column}
                names={names}
                only={only === c}
                onPress={() => setOnly(only === c ? null : c)}
              />
            ))}
          </tr>
        </thead>
        <tbody>
          {board.rows.map((row, r) => (
            <tr key={r}>
              <th scope="row">{r + 1}</th>
              {board.columns.map((column, c) => {
                const pick = row[c];
                const here = pick !== undefined && made.has(pick.pickNo) ? pick : undefined;
                return (
                  <td
                    key={column.team}
                    data-step={here === undefined ? undefined : (step(here, scale) ?? "none")}
                    data-out={here !== undefined && out.has(here.pickNo) ? "" : undefined}
                    data-dim={only !== null && only !== c ? "" : undefined}
                  >
                    {here !== undefined && (
                      <Picked
                        pick={here}
                        column={column}
                        names={names}
                        auction={auction}
                        scale={scale}
                        bySleeperId={props.bySleeperId}
                      />
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Whole(props: { report: SeasonDraftReport; names: TeamNames }): JSX.Element {
  const board = resultBoard(props.report);
  const play = usePlay(board.order.length);
  const auction = props.report.kind === "auction";
  return (
    <>
      <p class="otl-note">
        Each pick's starting-lineup points against what that {auction ? "price rank" : "draft spot"}{" "}
        returned in your league: green did better, red worse. Press a team to see only its picks.
      </p>
      {!still() && <Controls total={board.order.length} play={play} />}
      <Grid board={board} names={props.names} auction={auction} shown={play.shown} />
    </>
  );
}

export function ResultBoard(props: {
  readonly report: SeasonDraftReport;
  readonly names: TeamNames;
}): JSX.Element {
  const [asked] = useState(takeBoardWish);
  const [open, setOpen] = useState(asked);
  const card = useRef<HTMLElement | null>(null);
  const title = useRef<HTMLHeadingElement | null>(null);
  const [pressed, setPressed] = useState(false);
  // The pressed button goes away; the keyboard moves to the card's title, not to nowhere.
  useEffect(() => {
    if (pressed) title.current?.focus();
  }, [pressed]);
  useEffect(() => {
    if (asked) card.current?.scrollIntoView?.({ block: "start" });
  }, [asked]);
  return (
    <section class="ots-card otl-wide otrb" ref={card} aria-labelledby="otrb-title">
      <h2 id="otrb-title" ref={title} tabIndex={-1}>
        The draft board, colored
      </h2>
      {open ? (
        <Whole report={props.report} names={props.names} />
      ) : (
        <button
          type="button"
          class="ot-btn"
          onClick={() => {
            setOpen(true);
            setPressed(true);
          }}
        >
          Show the board
        </button>
      )}
    </section>
  );
}
