/** Week by week (issue #2305): the season's table as a race, every team's place as a line,
 * and every score in one grid. */
import type { JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import type { LuckOut, LuckTeamOut, RegretOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { TeamDisc } from "../site/TeamDisc";
import { TeamTap } from "./TeamTap";
import { askForWeek } from "./asked-week";
import { ScrubFrame, ScrubLine, weekX } from "./chart-scrub";
import { ChartBox, mainLines } from "./chartkit";
import { NO_LUCK, NO_LUCK_SLEEPER, record, STANDINGS_NOTE } from "./Luck";
import { Stale } from "./Stale";
import { finding, places, season, type Season } from "./week-by-week";

type Label = (team: number) => string;

export interface WeekByWeekProps {
  readonly luck: LuckOut | null | undefined;
  readonly regret: RegretOut | null | undefined;
  readonly label: Label;
  readonly platform?: "sleeper" | "espn" | "yahoo";
  readonly mine?: number | null | undefined;
  readonly onOpenTab?: ((id: string) => void) | undefined;
}

export function WeekByWeek(props: WeekByWeekProps): JSX.Element {
  const { luck, regret } = props;
  if (!luck || !regret || luck.teams.length === 0)
    return <Stale message={props.platform === "sleeper" ? NO_LUCK_SLEEPER : NO_LUCK} />;
  const made = season(luck, regret);
  const race = made.tables.length > 1;
  const mine = props.mine ?? null;
  return (
    <div class="otl-page otl-wbw-page">
      {race && <Race made={made} label={props.label} mine={mine} />}
      {race && <Lines made={made} label={props.label} mine={mine} />}
      <Grid {...props} made={made} heading={!race} />
      {luck.standingsDiffer === true && <p class="otl-note">{STANDINGS_NOTE}</p>}
      {luck.standingsDiffer !== true && made.tables.length === 0 && (
        <p class="otl-note">
          These scores don&apos;t add up to your league&apos;s records, so there is no race to play.
        </p>
      )}
    </div>
  );
}

const lessMotion = (): boolean =>
  globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;

/** The whole season in about ten seconds. */
const PLAY_MS = 10_000;

/** The week shown (an index), and playing through them; it stops when the page is hidden. */
function usePlayer(count: number) {
  const last = count - 1;
  const [at, setAt] = useState(last);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return undefined;
    const timer = setInterval(() => setAt((n) => Math.min(n + 1, last)), PLAY_MS / count);
    const hidden = (): void => {
      if (document.hidden) setPlaying(false);
    };
    document.addEventListener("visibilitychange", hidden);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, [playing, count, last]);
  useEffect(() => {
    if (at === last) setPlaying(false);
  }, [at, last]);
  const go = (to: number): void => {
    setPlaying(false);
    setAt(Math.min(Math.max(to, 0), last));
  };
  const play = (): void => {
    if (at === last) setAt(0);
    setPlaying(true);
  };
  return { at: Math.min(at, last), playing, go, play, pause: () => setPlaying(false) };
}

/** Rows that change places slide there; only `transform` moves. */
function useRaceMoves(at: number) {
  const list = useRef<HTMLOListElement>(null);
  const tops = useRef(new Map<string, number>());
  useLayoutEffect(() => {
    const was = tops.current;
    const now = new Map<string, number>();
    for (const row of list.current?.querySelectorAll<HTMLElement>("[data-team]") ?? []) {
      const team = row.dataset["team"] as string;
      now.set(team, row.offsetTop);
      const by = (was.get(team) ?? row.offsetTop) - row.offsetTop;
      if (by !== 0 && !lessMotion()) {
        row.animate?.([{ transform: `translateY(${by}px)` }, {}], {
          duration: 350,
          easing: "ease-out",
        });
      }
    }
    tops.current = now;
  }, [at]);
  return list;
}

function Race(props: {
  readonly made: Season;
  readonly label: Label;
  readonly mine: number | null;
}): JSX.Element {
  const { made, label, mine } = props;
  const player = usePlayer(made.tables.length);
  const list = useRaceMoves(player.at);
  const week = made.weeks[player.at];
  const said = finding(made, mine, ordinal);
  return (
    <section class="ots-card otl-wbw otl-wbw-half" aria-labelledby="otl-wbw-title">
      <h2 id="otl-wbw-title" data-page-heading>
        The race after week {week}
      </h2>
      <Controls made={made} player={player} />
      <ol class="otl-wbw-race" ref={list}>
        {(made.tables[player.at] as readonly LuckTeamOut[]).map((team, place) => (
          <li key={team.team} class="ot-taps" data-team={team.team} data-mine={team.team === mine}>
            <span class="otl-wbw-place">{place + 1}</span>
            <TeamTap
              team={team.team}
              name={label(team.team)}
              mine={team.team === mine}
              size="s"
              alone
            />
            <span class="otl-wbw-name">{label(team.team)}</span>
            <span class="otl-wbw-record">{record(team.wins, team.losses, team.ties)}</span>
          </li>
        ))}
      </ol>
      {said !== null && <p class="otl-note">{said}</p>}
    </section>
  );
}

function Controls(props: {
  readonly made: Season;
  readonly player: ReturnType<typeof usePlayer>;
}): JSX.Element {
  const { made, player } = props;
  const last = made.tables.length - 1;
  return (
    <div class="otl-wbw-controls">
      {!lessMotion() && (
        <button
          type="button"
          class="ot-btn"
          data-primary=""
          onClick={player.playing ? player.pause : player.play}
        >
          {player.playing ? "Pause" : "Play"}
        </button>
      )}
      <button
        type="button"
        class="ot-btn"
        disabled={player.at === 0}
        onClick={() => player.go(player.at - 1)}
      >
        Back
      </button>
      <button
        type="button"
        class="ot-btn"
        disabled={player.at === last}
        onClick={() => player.go(player.at + 1)}
      >
        Forward
      </button>
      <input
        type="range"
        min={0}
        max={last}
        value={player.at}
        aria-label="Week"
        aria-valuetext={`Week ${made.weeks[player.at]}`}
        data-noswipe=""
        onInput={(event) => player.go(Number(event.currentTarget.value))}
      />
    </div>
  );
}

const HEIGHT = 260;
const SIDES = { left: 28, right: 10 } as const;
const TOP = 12;
const BOTTOM = 28;

type Kind = "mine" | "picked" | "lead" | "other";

/** Yours, the one tapped, the leader, or one of the rest. */
function kindOf(team: number, mine: number | null, picked: number | null, lead: number): Kind {
  if (team === mine) return "mine";
  if (team === picked) return "picked";
  return team === lead ? "lead" : "other";
}

const LAYERS: readonly Kind[] = ["other", "lead", "picked", "mine"];
const dotKind = (kind: Kind): "mine" | "picked" | "other" => (kind === "lead" ? "other" : kind);

interface Marks {
  readonly made: Season;
  readonly teams: number;
  readonly kind: (team: number) => Kind;
}

const yOf = (place: number, teams: number): number =>
  TOP + ((place - 1) / Math.max(1, teams - 1)) * (HEIGHT - TOP - BOTTOM);

function Axes(props: Marks & { readonly width: number }): JSX.Element {
  const { teams, width } = props;
  const { weeks } = props.made;
  const step = Math.max(1, Math.ceil((weeks.length * 28) / width));
  return (
    <g>
      {[1, teams].map((place) => (
        <text
          key={place}
          class="otc-tick"
          x={SIDES.left - 8}
          y={yOf(place, teams) + 4}
          text-anchor="end"
        >
          {place}
        </text>
      ))}
      {weeks.map((week, i) =>
        (weeks.length - 1 - i) % step === 0 ? (
          <text
            key={week}
            class="otc-tick"
            x={weekX(i, weeks.length, width, SIDES)}
            y={HEIGHT - 8}
            text-anchor="middle"
          >
            {week}
          </text>
        ) : null,
      )}
    </g>
  );
}

function Drawing(
  props: Marks & {
    readonly width: number;
    readonly at: number | null;
    readonly main: readonly number[];
    readonly order: readonly number[];
  },
): JSX.Element {
  const { made, teams, width, at, kind } = props;
  const x = (i: number): number => weekX(i, made.weeks.length, width, SIDES);
  return (
    <g>
      <Axes made={made} teams={teams} kind={kind} width={width} />
      {props.order.map((team) => (
        <polyline
          key={team}
          class="otl-wbw-line"
          data-kind={kind(team)}
          points={places(made.tables, team)
            .map((place, i) => `${x(i)},${yOf(place, teams)}`)
            .join(" ")}
        />
      ))}
      {at !== null && (
        <ScrubLine
          x={x(at)}
          top={TOP}
          bottom={HEIGHT - BOTTOM}
          dots={props.main.map((team) => ({
            team,
            y: yOf(places(made.tables, team)[at] as number, teams),
            kind: dotKind(kind(team)),
          }))}
        />
      )}
    </g>
  );
}

function Lines(props: {
  readonly made: Season;
  readonly label: Label;
  readonly mine: number | null;
}): JSX.Element {
  const { made, label, mine } = props;
  const [picked, setPicked] = useState<number | null>(null);
  const ranked = (made.tables.at(-1) as readonly LuckTeamOut[]).map((t) => t.team);
  const kind = (team: number): Kind => kindOf(team, mine, picked, ranked[0] as number);
  const main = [...mainLines(ranked, mine, picked)];
  const order = [...ranked].sort((a, b) => LAYERS.indexOf(kind(a)) - LAYERS.indexOf(kind(b)));
  return (
    <section class="ots-card otl-wbw otl-wbw-half" aria-labelledby="otl-wbwlines-title">
      <h2 id="otl-wbwlines-title">Places, week by week</h2>
      <ScrubFrame
        count={made.weeks.length}
        sides={SIDES}
        title={(at) => `After week ${made.weeks[at]}`}
        rows={(at) =>
          main.map((team) => ({
            team,
            name: label(team),
            value: ordinal(places(made.tables, team)[at] as number),
            kind: dotKind(kind(team)),
          }))
        }
      >
        {(at) => (
          <ChartBox
            height={HEIGHT}
            label={`Each team's place after every week. ${label(ranked[0] as number)} leads.`}
          >
            {(width) => (
              <Drawing {...{ made, kind, width, at, main, order }} teams={ranked.length} />
            )}
          </ChartBox>
        )}
      </ScrubFrame>
      <div class="otl-wbw-picks" role="group" aria-label="Show a team's line">
        {ranked.map((team) => (
          <button
            key={team}
            type="button"
            data-kind={kind(team)}
            aria-pressed={team === picked}
            onClick={() => setPicked(team === picked ? null : team)}
          >
            {label(team)}
          </button>
        ))}
      </div>
    </section>
  );
}

const MARK = { W: "won", L: "lost", T: "tied" } as const;

/** Five shades, from the week's best score to its worst. */
const shade = (rank: number, of: number): number =>
  Math.min(4, Math.floor(((rank - 1) * 5) / Math.max(1, of)));

function Grid(
  props: WeekByWeekProps & { readonly made: Season; readonly heading: boolean },
): JSX.Element {
  const { made, label, onOpenTab } = props;
  const teams = (made.tables.at(-1) ?? (props.luck as LuckOut).teams).map((t) => t.team);
  const first = (team: number): number => (team === props.mine ? 0 : 1);
  const rows = [...teams].sort((a, b) => first(a) - first(b));
  const open = (week: number): void => {
    askForWeek(week);
    onOpenTab?.("week-recap");
  };
  return (
    <section class="ots-card otl-wbw" aria-labelledby="otl-wbwgrid-title">
      <h2 id="otl-wbwgrid-title" {...(props.heading ? { "data-page-heading": "" } : {})}>
        Every score
      </h2>
      <p class="otl-note">
        Darker is a better score that week. W, L and T are the game&apos;s result. A score opens
        that week&apos;s recap.
      </p>
      <div class="otl-wbw-scroll" data-noswipe="">
        <table>
          <thead>
            <tr>
              <th scope="col">Team</th>
              {made.weeks.map((week) => (
                <th key={week} scope="col">
                  <span class="ot-sr">Week </span>
                  {week}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((team) => (
              <tr key={team} data-mine={team === props.mine}>
                <th scope="row">
                  <span class="otl-wbw-team">
                    <TeamDisc team={team} name={label(team)} mine={team === props.mine} size="s" />
                    <span>{label(team)}</span>
                  </span>
                </th>
                {made.weeks.map((week) => {
                  const cell = made.scores.get(team)?.get(week);
                  return (
                    <td key={week}>
                      {cell !== undefined && (
                        <button
                          type="button"
                          data-shade={shade(cell.rank, teams.length)}
                          disabled={onOpenTab === undefined}
                          onClick={() => open(week)}
                        >
                          {cell.score.toFixed(1)}
                          {cell.result !== null && <b> {cell.result}</b>}
                          <span class="ot-sr">
                            {cell.result === null ? "" : `, ${MARK[cell.result]}`}, week {week}{" "}
                            recap
                          </span>
                        </button>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
