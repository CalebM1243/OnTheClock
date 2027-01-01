/**
 * "Practice report" (issue #2197): the week's games in order of kickoff, each hurt player with
 * what he did at practice day by day and his status for the game. With a league chosen,
 * your own players are listed first. Read-only, and no advice.
 */
import type { JSX } from "preact";
import { useHold } from "../ui/hold";
import { Loading } from "../league/Loading";
import { KeptLine, useLast } from "../site/use-kept";
import { useEffect, useState } from "preact/hooks";

import type { InjuredPlayer, Injuries, InjuryGame } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { PlayerOpener, Tap } from "../player/Tap";
import { ClubLink } from "../site/ClubLink";
import { PageHeader } from "../site/PageHeader";
import { OUR_SIDE, Problem } from "../site/Problem";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { PlayerMeta } from "../ui/PlayerMeta";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { loadInjuries } from "./load";
import { useRoster } from "./mine";
import {
  dayWord,
  MARKS,
  notYet,
  passes,
  POSITIONS,
  timeWords,
  yourRows,
  type Filters,
} from "./words";

export interface InjuriesProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
  readonly now?: () => number;
}

/** His picture, which opens his player view, where Sleeper's list holds him. */
function Face({ player }: { readonly player: InjuredPlayer }): JSX.Element {
  // nflverse's number is no site's picture id: without Sleeper's, his letters and his club.
  // An older kept answer can lack the id.
  if (!player.sleeperId) return <PlayerPic player={{ ...player, playerId: "" }} source="sleeper" />;
  const man = { ...player, playerId: player.sleeperId };
  return (
    <Tap player={{ ...man, bySleeperId: true }} pic={<PlayerPic player={man} source="sleeper" />} />
  );
}

function Man(props: { readonly player: InjuredPlayer; readonly game: InjuryGame }): JSX.Element {
  const { player, game } = props;
  return (
    <li class="oti-man">
      <p class="oti-who">
        <Face player={player} />
        <span class="oti-name">
          <b>{player.name}</b>
          <span class="oti-meta">
            <PlayerMeta player={{ position: player.position }} />
            <ClubLink code={player.team}>{player.team}</ClubLink>
          </span>
        </span>
      </p>
      {player.injury !== "" && <p class="oti-part">{player.injury}</p>}
      <ul class="oti-days" aria-label="Practice">
        {player.practice.map((mark, i) => (
          <li key={game.days[i]} data-mark={mark}>
            <span class="oti-day">{dayWord(game.days[i] ?? "")}</span>{" "}
            <span aria-hidden="true">{MARKS[mark][0]} </span>
            {MARKS[mark][1]}
          </li>
        ))}
      </ul>
      {player.status !== "" && (
        <p class="oti-status">
          For the game: <b>{player.status}</b>
        </p>
      )}
      {player.tag !== null && player.tagAt !== null && (
        <p class="oti-tag">
          Sleeper now says <b>{player.tag}</b> (its news of {timeWords(player.tagAt)}).
        </p>
      )}
    </li>
  );
}

function Game(props: { readonly game: InjuryGame; readonly filters: Filters }) {
  const { game } = props;
  const players = game.players.filter((p) => passes(p, props.filters));
  if (players.length === 0) return null;
  return (
    <li class="ots-card" data-clubs={`${game.away} ${game.home}`}>
      <h3>
        <ClubLink code={game.away}>{game.away}</ClubLink> at{" "}
        <ClubLink code={game.home}>{game.home}</ClubLink>
      </h3>
      <p class="oti-when">{timeWords(game.kickoff)}</p>
      <ul class="oti-men">
        {players.map((player) => (
          <Man key={player.playerId} player={player} game={game} />
        ))}
      </ul>
    </li>
  );
}

function Yours(props: {
  readonly report: Injuries;
  readonly mine: ReadonlySet<string>;
  readonly filters: Filters;
}): JSX.Element {
  const rows = yourRows(props.report.games, props.mine, props.filters);
  return (
    <section class="ots-card" aria-labelledby="oti-yours">
      <h2 id="oti-yours">Your players</h2>
      {rows.length === 0 ? (
        <p>None of your players is on this list.</p>
      ) : (
        <ul class="oti-men">
          {rows.map(({ game, player }) => (
            <Man key={player.playerId} player={player} game={game} />
          ))}
        </ul>
      )}
    </section>
  );
}

function Choose(props: {
  readonly filters: Filters;
  readonly onChange: (filters: Filters) => void;
}): JSX.Element {
  const { filters, onChange } = props;
  return (
    <div class="oti-filters">
      <div class="ot-seg oti-positions" role="group" aria-label="Position">
        {POSITIONS.map((position) => (
          <button
            key={position}
            type="button"
            aria-pressed={filters.position === position}
            onClick={() => onChange({ ...filters, position })}
          >
            {position}
          </button>
        ))}
      </div>
      <label class="oti-missed">
        <input
          type="checkbox"
          checked={filters.missed}
          onChange={(e) => onChange({ ...filters, missed: e.currentTarget.checked })}
        />
        Missed the latest practice
      </label>
    </div>
  );
}

/** `#club-PHI` (a player's view links it): that club's game is brought into view. */
function useAtClub(shown: boolean): void {
  useEffect(() => {
    const club = /^#club-([A-Z]{2,3})$/.exec(location.hash)?.[1];
    if (!shown || club === undefined) return;
    document.querySelector(`[data-clubs~="${club}"]`)?.scrollIntoView();
  }, [shown]);
}

function Report(props: {
  readonly report: Injuries;
  readonly mine: ReadonlySet<string> | null;
  readonly now: number;
}): JSX.Element {
  const { report, mine } = props;
  const [filters, setFilters] = useState<Filters>({ position: "All", missed: false });
  useAtClub(report.published !== null);
  if (report.week === null) return <p class="ots-status">The regular season is over.</p>;
  if (report.published === null) {
    return <p class="ots-status">{notYet(report.week, props.now)}</p>;
  }
  const any = report.games.some((g) => g.players.some((p) => passes(p, filters)));
  return (
    <div class="oti">
      <Choose filters={filters} onChange={setFilters} />
      {mine !== null && <Yours report={report} mine={mine} filters={filters} />}
      <section aria-labelledby="oti-week">
        <h2 id="oti-week" data-page-heading>
          Week {report.week}
        </h2>
        {!any && <p class="ots-status">Nobody on the report matches.</p>}
        <ul class="oti-games">
          {report.games.map((game) => (
            <Game key={game.home} game={game} filters={filters} />
          ))}
        </ul>
      </section>
      <p class="oti-note">
        From nflverse's injury reports (CC BY 4.0), newest file of {timeWords(report.published)}.
        "Not known" is a day we didn't read, not a missed practice.
      </p>
      <p class="oti-note">
        <a class="oti-across" href="/app/league/#who-is-hurt">
          Who is hurt in your league, and who has them
        </a>
      </p>
    </div>
  );
}

export function InjuriesApp(props: InjuriesProps): JSX.Element {
  const { storage, serverUrl, fetch } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [attempt, setAttempt] = useState(0);
  const { loaded, kept } = useLast({
    storage,
    token,
    what: "injuries",
    read: () => loadInjuries(fetch, serverUrl, token),
    again: [fetch, serverUrl, attempt],
  });
  const mine = useRoster(fetch, serverUrl, token, storage);
  // My players stand above the week: drawn without them, it would then move a screen down.
  const hold = useHold(loaded?.kind === "ok", mine !== undefined);
  const shown = hold ? null : loaded;
  const signedOut = useSignedOut(token, loaded?.kind === "needs-key");
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
    };
    const wrong = loaded?.kind === "needs-key" && loaded.wrongKey;
    return <SignInPage page="injuries" wrongKey={wrong} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading="Practice report"
        help="injuries"
        line="Who practiced on which day, and who plays."
      />
      {shown === null && <Loading shape="rows">Reading the practice report…</Loading>}
      <KeptLine shown={kept} what="the practice report" onRetry={() => setAttempt((n) => n + 1)} />
      {shown?.kind === "ok" && (
        <PlayerOpener platform="sleeper">
          <Report report={shown.report} mine={mine ?? null} now={(props.now ?? Date.now)()} />
        </PlayerOpener>
      )}
      {loaded !== null && loaded.kind !== "ok" && (
        <Problem
          page
          what="the practice report"
          message={"message" in loaded ? loaded.message : OUR_SIDE}
          onRetry={() => setAttempt((n) => n + 1)}
        />
      )}
      <SiteFooter from="injuries" />
    </div>
  );
}
