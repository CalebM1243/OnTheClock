/** The playing time page (`/app/roles/`): whose snaps, targets and carries changed. */
import type { ComponentChildren, JSX } from "preact";
import { KeptLine, useLast } from "../site/use-kept";
import { useState } from "preact/hooks";

import type { NewTeamOut, NflRolesOut, RoleOut } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { Loading } from "../league/Loading";
import { PlayerOpener, TapName, type TapPlayer } from "../player/Tap";
import { LeagueLine } from "../site/LeagueLine";
import { PageHeader } from "../site/PageHeader";
import { Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { loadRoles, type LoadedRoles } from "./load";
import type { Owner } from "./owners";
import { useOwners, type OwnerOf } from "./use-owners";
import * as words from "./words";

export const SHOWN = 20;
const POSITIONS = ["All", "RB", "WR", "TE"] as const;
type Position = (typeof POSITIONS)[number];

export interface RolesAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

export function RolesApp(props: RolesAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [attempt, setAttempt] = useState(0);
  const { loaded, kept } = useLast({
    storage,
    token,
    what: "roles",
    read: () => loadRoles(props.fetch, props.serverUrl, token),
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
    return <SignInPage page="roles" wrongKey={wrongKey} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PlayerOpener platform="sleeper">
        <PageHeader page={null} back title={words.HEADING} help="roles" line={words.LINE} />
        <LeagueLine storage={props.storage} />
        <div class="ots-page otro">
          <KeptLine shown={kept} what="playing time" onRetry={() => setAttempt((n) => n + 1)} />
          <Body loaded={loaded} owners={owners} onRetry={() => setAttempt((n) => n + 1)} />
        </div>
      </PlayerOpener>
      <SiteFooter current="/app/roles/" />
    </div>
  );
}

function Body(props: {
  readonly loaded: LoadedRoles | null;
  readonly owners: OwnerOf | null;
  readonly onRetry: () => void;
}): JSX.Element {
  const { loaded } = props;
  if (loaded === null) return <Loading>Reading this season's games…</Loading>;
  if (loaded.kind !== "ok") {
    const message = "message" in loaded ? loaded.message : "Sign in again.";
    return <Problem page what="playing time" message={message} onRetry={props.onRetry} />;
  }
  const { roles } = loaded;
  if (roles.through === null) return <p class="ots-card otro-note">{words.NO_SEASON}</p>;
  if (!roles.enough) return <p class="ots-card otro-note">{words.TOO_EARLY}</p>;
  return <Lists roles={roles} owners={props.owners} />;
}

function Lists(props: {
  readonly roles: NflRolesOut;
  readonly owners: OwnerOf | null;
}): JSX.Element {
  const { roles, owners } = props;
  const [position, setPosition] = useState<Position>("All");
  const [freeOnly, setFreeOnly] = useState(false);
  const wanted = <T extends RoleOut | NewTeamOut>(players: readonly T[]): readonly T[] =>
    players.filter(
      (p) =>
        (position === "All" || p.position === position) &&
        (!freeOnly || owners === null || owners(p).kind === "free"),
    );
  const way = (which: RoleOut["way"]): readonly RoleOut[] =>
    wanted(roles.rows.filter((row) => row.way === which));
  return (
    <>
      <p class="otro-note">
        {words.NOT_ADVICE} Read through week {roles.through}.
        {roles.startersRest ? ` ${words.RESTING}` : ""}
      </p>
      <div class="ot-chips" role="group" aria-label="Position">
        {POSITIONS.map((p) => (
          <button
            key={p}
            type="button"
            aria-pressed={position === p}
            onClick={() => setPosition(p)}
          >
            {p}
          </button>
        ))}
        {owners !== null && (
          <button type="button" aria-pressed={freeOnly} onClick={() => setFreeOnly(!freeOnly)}>
            Free only
          </button>
        )}
      </div>
      {/* A filter changes both lists: a screen reader is told how many each holds now. */}
      <p class="otro-said" role="status">
        {way("up").length} playing more, {way("down").length} playing less
      </p>
      <Section id="otro-more" heading="Playing more" rows={way("up")} owners={owners} />
      <Section id="otro-less" heading="Playing less" rows={way("down")} owners={owners} />
      <Moved players={wanted(roles.newTeam)} owners={owners} />
    </>
  );
}

function Section(props: {
  readonly id: string;
  readonly heading: string;
  readonly rows: readonly RoleOut[];
  readonly owners: OwnerOf | null;
}): JSX.Element {
  const [all, setAll] = useState(false);
  const shown = all ? props.rows : props.rows.slice(0, SHOWN);
  return (
    <section class="ots-card otro-card" aria-labelledby={props.id}>
      <h2 id={props.id}>{props.heading}</h2>
      {shown.length === 0 ? (
        <p>{words.NOBODY}</p>
      ) : (
        <ul class="otro-list">
          {shown.map((row) => (
            <Row key={row.playerId} player={row} owner={props.owners?.(row) ?? null}>
              <span>{words.figures(row)}</span>
              <span class="otro-when">{words.when(row)}</span>
            </Row>
          ))}
        </ul>
      )}
      {props.rows.length > SHOWN && !all && (
        <button type="button" class="ot-btn" onClick={() => setAll(true)}>
          Show all {props.rows.length}
        </button>
      )}
    </section>
  );
}

function Moved(props: {
  readonly players: readonly NewTeamOut[];
  readonly owners: OwnerOf | null;
}): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <section class="ots-card otro-card" aria-labelledby="otro-moved">
      <h2 id="otro-moved">New team</h2>
      <p>Too few games with their new team to compare.</p>
      <ul class="otro-list">
        {props.players.map((player) => (
          <Row key={player.playerId} player={player} owner={props.owners?.(player) ?? null}>
            <span>{player.games === 1 ? "1 game" : `${player.games} games`} there</span>
          </Row>
        ))}
      </ul>
    </section>
  );
}

function Row(props: {
  readonly player: RoleOut | NewTeamOut;
  readonly owner: Owner | null;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { player, owner } = props;
  const tap: TapPlayer = {
    playerId: player.playerId,
    name: player.name,
    position: player.position,
    team: player.team,
  };
  return (
    <li class="otro-row">
      <PlayerPic player={tap} source="sleeper" size="s" />
      <span class="otro-who">
        <b class="ot-keep">
          <TapName player={tap} />
        </b>
        <span class="otro-club ot-cut">
          <span class="op-pos" data-pos={player.position}>
            {player.position}
          </span>{" "}
          {player.team}
          {owner === null ? "" : ` · ${words.ownerWords(owner)}`}
        </span>
        {props.children}
      </span>
    </li>
  );
}
