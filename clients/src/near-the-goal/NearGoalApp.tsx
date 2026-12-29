/** The page on chances near the goal line (`/app/near-the-goal/`). */
import type { JSX } from "preact";
import { KeptLine, useLast } from "../site/use-kept";
import { useState } from "preact/hooks";

import type { NearGoalOut, NearGoalRow, ZoneOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { PlayerOpener, TapName, type TapPlayer } from "../player/Tap";
import type { Owner } from "../roles/owners";
import { useOwners, type OwnerOf } from "../roles/use-owners";
import { MoreRight } from "../site/MoreRight";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PlayerMeta } from "../ui/PlayerMeta";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { loadNearGoal, type LoadedNearGoal, type Weeks } from "./load";
import * as words from "./words";

export const SHOWN = 30;
const POSITIONS = ["All", "QB", "RB", "WR", "TE"] as const;
type Position = (typeof POSITIONS)[number];
const ZONES = [
  ["inside20", "Inside the 20"],
  ["inside10", "Inside the 10"],
  ["inside5", "Inside the 5"],
] as const;
type Zone = (typeof ZONES)[number][0];
const SPANS: readonly (readonly [Weeks, string])[] = [
  ["season", "Season"],
  ["4", "Last 4 weeks"],
  ["1", "Last week"],
];

export interface NearGoalAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

const chances = (zone: ZoneOut): number => zone.carries + zone.targets;

/** The players with a chance in that zone, most first. */
export function ranked(
  rows: readonly NearGoalRow[],
  zone: Zone,
  position: Position,
): readonly NearGoalRow[] {
  return rows
    .filter((row) => chances(row[zone]) > 0 && (position === "All" || row.position === position))
    .sort((a, b) => chances(b[zone]) - chances(a[zone]) || a.name.localeCompare(b.name));
}

export function NearGoalApp(props: NearGoalAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [weeks, setWeeks] = useState<Weeks>("season");
  const [attempt, setAttempt] = useState(0);
  const { loaded, kept } = useLast({
    storage,
    token,
    what: "near-the-goal",
    of: weeks,
    read: () => loadNearGoal(props.fetch, props.serverUrl, token, weeks),
    again: [attempt],
  });
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  const owners = useOwners(props, token);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
  };
  if (signedOut) {
    const wrongKey = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="near-the-goal" wrongKey={wrongKey} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader page={null} title={words.HEADING} line={words.LINE} />
        <div class="ots-page otng">
          <p class="otng-note">{words.EXPLAINED}</p>
          <Chips label="Weeks" choices={SPANS} chosen={weeks} onChoose={setWeeks} />
          <KeptLine shown={kept} what="these chances" onRetry={() => setAttempt((n) => n + 1)} />
          <Body loaded={loaded} owners={owners} onRetry={() => setAttempt((n) => n + 1)} />
        </div>
      </PlayerOpener>
      <SiteFooter current="/app/near-the-goal/" />
    </div>
  );
}

function Chips<T extends string>(props: {
  readonly label: string;
  readonly choices: readonly (readonly [T, string])[];
  readonly chosen: T;
  readonly onChoose: (choice: T) => void;
}): JSX.Element {
  return (
    <div class="ot-chips" role="group" aria-label={props.label}>
      {props.choices.map(([value, text]) => (
        <button
          key={value}
          type="button"
          aria-pressed={props.chosen === value}
          onClick={() => props.onChoose(value)}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

function Body(props: {
  readonly loaded: LoadedNearGoal | null;
  readonly owners: OwnerOf | null;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading>Reading this season's plays…</Loading>;
  if (loaded.kind !== "ok") {
    const message = "message" in loaded ? loaded.message : "Sign in again.";
    return <Problem page what="these chances" message={message} onRetry={props.onRetry} />;
  }
  if (loaded.found.season === null) return <p class="ots-card otng-note">{words.NOT_YET}</p>;
  return <List found={loaded.found} owners={props.owners} />;
}

function List(props: {
  readonly found: NearGoalOut;
  readonly owners: OwnerOf | null;
}): JSX.Element {
  const { found, owners } = props;
  const [zone, setZone] = useState<Zone>("inside20");
  const [position, setPosition] = useState<Position>("All");
  const [freeOnly, setFreeOnly] = useState(false);
  const [all, setAll] = useState(false);
  const rows = ranked(found.rows, zone, position).filter(
    (row) => !freeOnly || owners === null || owners(row).kind === "free",
  );
  const shown = all ? rows : rows.slice(0, SHOWN);
  return (
    <>
      <Chips label="Yards from the goal line" choices={ZONES} chosen={zone} onChoose={setZone} />
      <Chips
        label="Position"
        choices={POSITIONS.map((p) => [p, p] as const)}
        chosen={position}
        onChoose={setPosition}
      />
      {owners !== null && (
        <div class="ot-chips">
          <button type="button" aria-pressed={freeOnly} onClick={() => setFreeOnly(!freeOnly)}>
            Free only
          </button>
        </div>
      )}
      <p class="otng-note">
        {found.season} through week {found.through}. {words.SHARE}
        {position === "QB" ? ` ${words.QUARTERBACKS}` : ""}
      </p>
      <section class="ots-card otng-card">
        {shown.length === 0 ? (
          <p>{words.NOBODY}</p>
        ) : (
          <MoreRight scroll="otng-scroll" label="Chances table">
            <table class="otng-table" aria-label="Chances near the goal line">
              <thead>
                <tr>
                  <th scope="col">Player</th>
                  <th scope="col">
                    <abbr title="Carries">Car</abbr>
                  </th>
                  <th scope="col">
                    <abbr title="Targets">Tgt</abbr>
                  </th>
                  <th scope="col">TDs</th>
                  <th scope="col">Share</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((row) => (
                  <Line
                    key={row.playerId}
                    row={row}
                    zone={row[zone]}
                    owner={owners?.(row) ?? null}
                  />
                ))}
              </tbody>
            </table>
          </MoreRight>
        )}
        {rows.length > SHOWN && !all && (
          <button type="button" class="ot-btn" onClick={() => setAll(true)}>
            Show all {rows.length}
          </button>
        )}
      </section>
      <p class="otng-note">{words.CREDIT}</p>
    </>
  );
}

const ownerWords = (owner: Owner): string => {
  if (owner.kind === "free") return "Free";
  return owner.kind === "mine" ? "Yours" : owner.team;
};

function Line(props: {
  readonly row: NearGoalRow;
  readonly zone: ZoneOut;
  readonly owner: Owner | null;
}): JSX.Element {
  const { row, zone, owner } = props;
  const tap: TapPlayer = {
    playerId: row.playerId,
    name: row.name,
    position: row.position,
    team: row.team,
  };
  const share = zone.club === 0 ? 0 : Math.round((100 * chances(zone)) / zone.club);
  return (
    <tr>
      <th scope="row">
        <span class="otng-who">
          <span class="otng-pic">
            <PlayerPic player={tap} source="sleeper" size="s" />
          </span>
          <span class="otng-name">
            <TapName player={tap} />
            <PlayerMeta player={row} notes={[owner === null ? null : ownerWords(owner)]} />
          </span>
        </span>
      </th>
      <td>{zone.carries}</td>
      <td>{zone.targets}</td>
      <td>{zone.touchdowns}</td>
      <td>
        {share}%
        <span class="otng-bar" aria-hidden="true">
          <i style={{ width: `${Math.min(share, 100)}%` }} />
        </span>
      </td>
    </tr>
  );
}
