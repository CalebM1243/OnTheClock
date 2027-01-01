/**
 * "What defenses give up" (issue #2074): for each position, what every NFL defense has
 * given up a game so far, in the league's scoring. Under More. It only describes. A wide
 * window shows every position in one table, sorted by the pressed one (#2601).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AllowedOut, DefenseOut, LineupPlayerOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { Tap } from "../player/Tap";
import { Problem } from "../site/Problem";
import { shadeOf } from "./allowed-shade";
import { ALLOWED_CSS } from "./allowed.styles";
import { takePosition } from "./allowed-ask";
import { loadAllowed, type LoadedAllowed } from "./allowed-load";
import { AllowedStarters, Club } from "./AllowedStarters";
import {
  aGame,
  COUNTED,
  KEY,
  lastFour,
  missingWords,
  placeWords,
  POSITION_NAMES,
  restsOn,
  TOO_EARLY,
  UNREAD,
} from "./allowed-words";
import { useHold } from "../ui/hold";
import { Loading } from "./Loading";
import { usernameFor } from "./load";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { sidesOf } from "./nfl-mine";
import { Pic, PicturesFrom } from "./pics";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";
import { useWeekLineup } from "./use-week-lineup";

/** This week's starters; nobody while the lineup isn't here: the table stands without.
 * `settled`: it has come, or couldn't be read. */
function useStarters(
  props: TabProps,
  leagueId: string,
): { starters: readonly LineupPlayerOut[]; settled: boolean } {
  const { fetch, serverUrl, token, platform, storage, onKey } = props;
  const username = usernameFor(storage, leagueId);
  const asking = { fetch, serverUrl, token, platform, leagueId, username, onKey };
  const read = useWeekLineup(asking, props, true);
  const lineup = read.loaded?.kind === "ok" ? read.loaded.lineup : null;
  return { starters: sidesOf(null, lineup).mine, settled: read.loaded !== null };
}

/** From this width there is room for all the positions side by side. */
const WIDE = "(min-width: 1000px)";

const isWide = (): boolean => typeof matchMedia === "function" && matchMedia(WIDE).matches;

/** Whether the window is wide, now and as it changes. */
function useWide(): boolean {
  const [wide, setWide] = useState(isWide);
  useEffect(() => {
    if (typeof matchMedia !== "function") return undefined;
    const asked = matchMedia(WIDE);
    const read = (): void => setWide(asked.matches);
    asked.addEventListener("change", read);
    read();
    return () => asked.removeEventListener("change", read);
  }, []);
  return wide;
}

/** The starters who meet this defense, as small pictures. */
function Facing(props: { readonly players: readonly LineupPlayerOut[] }): JSX.Element {
  return (
    <span class="otl-allowed-mine">
      {props.players.map((player) => (
        <Tap key={player.playerId} alone player={player} pic={<Pic player={player} size="s" />} />
      ))}
    </span>
  );
}

type Position = AllowedOut["positions"][number];

/** Every club once, in the sorted position's order; a club it lacks comes last. */
function clubsBy(positions: readonly Position[], sorted: Position): string[] {
  const codes = [sorted, ...positions].flatMap((p) => p.defenses.map((row) => row.team));
  return [...new Set(codes)];
}

function Figure(props: {
  readonly row: DefenseOut | undefined;
  readonly sorted: boolean;
  readonly count: number;
}): JSX.Element {
  const { row } = props;
  return (
    <td
      data-sorted={props.sorted || undefined}
      data-step={row === undefined ? undefined : shadeOf(row.place, props.count)}
    >
      {row === undefined ? (
        "—"
      ) : (
        <>
          <b>{row.perGame.toFixed(1)}</b> <small>{ordinal(row.place)}</small>
        </>
      )}
    </td>
  );
}

function Table(props: {
  readonly found: AllowedOut;
  readonly sorted: Position;
  readonly starters: readonly LineupPlayerOut[];
}): JSX.Element {
  const { found, sorted } = props;
  const playing = Object.keys(found.opponents).length > 0;
  const rows = found.positions.map((p) => new Map(p.defenses.map((row) => [row.team, row])));
  const positions: string[] = found.positions.map((p) => p.position);
  const meeting = (code: string): LineupPlayerOut[] =>
    props.starters.filter(
      (p) => p.team === found.opponents[code] && positions.includes(p.position ?? ""),
    );
  const codes = clubsBy(found.positions, sorted);
  const mine = codes.some((code) => meeting(code).length > 0);
  return (
    <table>
      <caption>Points a game and each defense's place. {KEY}</caption>
      <thead>
        <tr>
          <th scope="col">Defense</th>
          {playing && <th scope="col">Plays</th>}
          {found.positions.map((p) => (
            <th key={p.position} scope="col" aria-sort={p === sorted ? "descending" : undefined}>
              {p.position}
            </th>
          ))}
          {mine && <th scope="col">Yours</th>}
        </tr>
      </thead>
      <tbody>
        {codes.map((code) => (
          <tr key={code}>
            <th scope="row">
              <Club code={code} />
            </th>
            {playing && <td>{found.opponents[code] ?? "Bye"}</td>}
            {found.positions.map((p, i) => (
              <Figure
                key={p.position}
                row={rows[i]?.get(code)}
                sorted={p === sorted}
                count={p.defenses.length}
              />
            ))}
            {mine && (
              <td>
                <Facing players={meeting(code)} />
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Row(props: {
  readonly row: DefenseOut;
  readonly opponent: string | undefined;
  /** What a club with no opponent says: nothing once no games are left. */
  readonly idle: string;
  readonly facing: readonly LineupPlayerOut[];
  readonly count: number;
}): JSX.Element {
  const { row, opponent } = props;
  return (
    <li>
      <span>
        <Club code={row.team} />
        <br />
        <small>
          {lastFour(row)}
          {opponent === undefined ? props.idle : ` · Plays ${opponent}`}
        </small>
      </span>
      <Facing players={props.facing} />
      <span class="otl-allowed-figure" data-step={shadeOf(row.place, props.count)}>
        <b>{aGame(row)}</b> <small>{placeWords(row.place)}</small>
      </span>
    </li>
  );
}

export function AllowedView(props: {
  readonly found: AllowedOut;
  readonly starters: readonly LineupPlayerOut[];
}): JSX.Element {
  const { found } = props;
  const [chosen, setChosen] = useState(() => takePosition() ?? "QB");
  const wide = useWide();
  if (found.unread || found.early) {
    return (
      <section class="ots-card">
        <h2 data-page-heading>What defenses give up</h2>
        <p>{found.unread ? UNREAD : TOO_EARLY}</p>
      </section>
    );
  }
  const shown = found.positions.find((p) => p.position === chosen) ?? found.positions[0];
  const missing = missingWords(found);
  const table = wide && shown !== undefined;
  return (
    <section class="ots-card otl-allowed" aria-label="What defenses give up">
      <h2 data-page-heading>
        {table ? "Points given up" : `${POSITION_NAMES[shown?.position ?? "QB"]}: points given up`}
      </h2>
      <AllowedStarters found={found} starters={props.starters} />
      <div class="ot-seg" role="group" aria-label={table ? "Sort by position" : "Position"}>
        {found.positions.map((p) => (
          <button
            key={p.position}
            type="button"
            aria-pressed={p === shown}
            onClick={() => setChosen(p.position)}
          >
            {p.position}
          </button>
        ))}
      </div>
      <p class="otl-note">
        {restsOn(found.weeks)} {COUNTED}
      </p>
      {missing !== null && <p class="otl-note">{missing}</p>}
      {!table && <p class="otl-note">{KEY}</p>}
      {table ? (
        <Table found={found} sorted={shown} starters={props.starters} />
      ) : (
        <ol>
          {shown?.defenses.map((row) => (
            <Row
              key={row.team}
              row={row}
              opponent={found.opponents[row.team]}
              count={shown.defenses.length}
              idle={Object.keys(found.opponents).length > 0 ? " · Bye" : ""}
              facing={props.starters.filter(
                (p) => p.position === shown.position && p.team === found.opponents[row.team],
              )}
            />
          ))}
        </ol>
      )}
    </section>
  );
}

function Allowed(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedAllowed | null>(null);
  const [attempt, setAttempt] = useState(0);
  const { starters, settled } = useStarters(props, leagueId);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadAllowed(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  const again = (): void => setAttempt((n) => n + 1);
  // My starters stand above the table: drawn without them, it would then move a screen down.
  const hold = useHold(loaded?.kind === "ok", settled);
  if (loaded === null || hold) return <Loading shape="rows">Adding up the season…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return (
      <Stale message={loaded.message} leagueId={leagueId} over={loaded.over} onAgain={again} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="what defenses give up" message={loaded.message} onRetry={again} />;
  }
  return <AllowedView found={loaded.found} starters={starters} />;
}

function AllowedPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return <NoLeague {...props} leagueId={leagueId} />;
  }
  return (
    <PicturesFrom platform={props.platform}>
      <Allowed {...props} leagueId={leagueId} />
    </PicturesFrom>
  );
}

export const allowedTab: LeagueTab = {
  ...meta("allowed"),
  panel: (props) => <AllowedPanel {...props} />,
  css: ALLOWED_CSS,
};
