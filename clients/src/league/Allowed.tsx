/**
 * "What defenses give up" (issue #2074): for each position, what every NFL defense has
 * given up a game so far, in the league's scoring. Under More. It only describes. A wide
 * window shows every position in one table, sorted by the pressed one (#2601).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AllowedOut, DefenseOut, LineupPlayerOut } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { TapName } from "../player/Tap";
import { Problem } from "../site/Problem";
import { ClubLogo } from "../teams/ClubLogo";
import { ClubLink } from "../site/ClubLink";
import { CLUBS } from "../teams/clubs";
import { ALLOWED_CSS } from "./allowed.styles";
import { loadAllowed, type LoadedAllowed } from "./allowed-load";
import {
  aGame,
  COUNTED,
  lastFour,
  missingWords,
  placeWords,
  POSITION_NAMES,
  restsOn,
  TOO_EARLY,
  UNREAD,
} from "./allowed-words";
import { Loading } from "./Loading";
import { usernameFor } from "./load";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { sidesOf } from "./nfl-mine";
import { PicturesFrom } from "./pics";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";
import { useWeekLineup } from "./use-week-lineup";

const clubName = (code: string): string => CLUBS.find((c) => c.code === code)?.name ?? code;

/** This week's starters; nobody while the lineup isn't here: the table stands without. */
function useStarters(props: TabProps, leagueId: string): readonly LineupPlayerOut[] {
  const { fetch, serverUrl, token, platform, storage, onKey } = props;
  const username = usernameFor(storage, leagueId);
  const asking = { fetch, serverUrl, token, platform, leagueId, username, onKey };
  const read = useWeekLineup(asking, props, true);
  const lineup = read.loaded?.kind === "ok" ? read.loaded.lineup : null;
  return sidesOf(null, lineup).mine;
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

function Club(props: { readonly code: string }): JSX.Element {
  return (
    <ClubLink code={props.code}>
      <span class="otl-allowed-club">
        <ClubLogo code={props.code} />
        <span>{clubName(props.code)}</span>
      </span>
    </ClubLink>
  );
}

function Facing(props: { readonly players: readonly LineupPlayerOut[] }): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <span class="otl-allowed-mine">
      Your starters here:{" "}
      {props.players.map((player, i) => (
        <span key={player.playerId}>
          {i > 0 ? ", " : ""}
          <TapName player={player} />
        </span>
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
}): JSX.Element {
  const { row } = props;
  return (
    <td data-sorted={props.sorted || undefined}>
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
  return (
    <table>
      <caption>Points a game, and each defense's place: 1st gives up the most.</caption>
      <thead>
        <tr>
          <th scope="col">Defense</th>
          {playing && <th scope="col">Plays</th>}
          {found.positions.map((p) => (
            <th key={p.position} scope="col" aria-sort={p === sorted ? "descending" : undefined}>
              {p.position}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {clubsBy(found.positions, sorted).map((code) => {
          const opponent = found.opponents[code];
          return (
            <tr key={code}>
              <th scope="row">
                <Club code={code} />
                <Facing
                  players={props.starters.filter(
                    (p) => p.team === opponent && positions.includes(p.position ?? ""),
                  )}
                />
              </th>
              {playing && <td>{opponent ?? "Bye"}</td>}
              {found.positions.map((p, i) => (
                <Figure key={p.position} row={rows[i]?.get(code)} sorted={p === sorted} />
              ))}
            </tr>
          );
        })}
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
      <span class="otl-allowed-figure">
        <b>{aGame(row)}</b> <small>{placeWords(row.place)}</small>
      </span>
      <Facing players={props.facing} />
    </li>
  );
}

export function AllowedView(props: {
  readonly found: AllowedOut;
  readonly starters: readonly LineupPlayerOut[];
}): JSX.Element {
  const { found } = props;
  const [chosen, setChosen] = useState("QB");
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
      {table ? (
        <Table found={found} sorted={shown} starters={props.starters} />
      ) : (
        <ol>
          {shown?.defenses.map((row) => (
            <Row
              key={row.team}
              row={row}
              opponent={found.opponents[row.team]}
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
  const starters = useStarters(props, leagueId);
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
  if (loaded === null) return <Loading shape="rows">Adding up the season…</Loading>;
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
