/**
 * "What defenses give up" (issue #2074): for each position, what every NFL defense has
 * given up a game so far, in the league's scoring. Under More. It only describes.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AllowedOut, DefenseOut, LineupPlayerOut } from "../core/api.gen";
import { TapName } from "../player/Tap";
import { Problem } from "../site/Problem";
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
import { MORE } from "./more-meta";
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
        <ClubLink code={row.team}>{clubName(row.team)}</ClubLink>
        <br />
        <small>
          {lastFour(row)}
          {opponent === undefined ? props.idle : ` · Plays ${opponent}`}
        </small>
      </span>
      <span class="otl-allowed-figure">
        <b>{aGame(row)}</b> <small>{placeWords(row.place)}</small>
      </span>
      {props.facing.length > 0 && (
        <span class="otl-allowed-mine">
          Your starters here:{" "}
          {props.facing.map((player, i) => (
            <span key={player.playerId}>
              {i > 0 ? ", " : ""}
              <TapName player={player} />
            </span>
          ))}
        </span>
      )}
    </li>
  );
}

export function AllowedView(props: {
  readonly found: AllowedOut;
  readonly starters: readonly LineupPlayerOut[];
}): JSX.Element {
  const { found } = props;
  const [chosen, setChosen] = useState("QB");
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
  return (
    <section class="ots-card otl-allowed" aria-label="What defenses give up">
      <h2 data-page-heading>{POSITION_NAMES[shown?.position ?? "QB"]}: points given up</h2>
      <div class="ot-seg" role="group" aria-label="Position">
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
  ...MORE.allowed,
  panel: (props) => <AllowedPanel {...props} />,
  css: ALLOWED_CSS,
};
