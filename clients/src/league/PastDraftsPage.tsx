/**
 * Our drafts (issue #2715): every finished season's draft as a board colored by how the
 * picks turned out, with the best and latest finds, the first round, and how your own
 * picks have done by round. Sleeper leagues only.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PastDraft, PastDrafts, PastPick } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { Empty } from "../site/Empty";
import { Problem } from "../site/Problem";
import { usernameFor } from "./load";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import type { TeamNames } from "./names";
import { markMine } from "./names";
import { NeedsKey } from "./NeedsKey";
import { useWide } from "./OneRival";
import { loadPastDrafts, type LoadedPastDrafts } from "./past-drafts-load";
import {
  bestPick,
  boardPick,
  boardReport,
  firstRound,
  lateFind,
  TOP,
  youByRound,
} from "./past-drafts";
import { PicturesFrom } from "./pics";
import { Grid } from "./ResultBoard";
import { resultBoard, step, widest } from "./result-board";
import type { LeagueTab, TabProps } from "./types";

/** Every column's name; one with nobody now is a former manager's. */
export function columnNames(draft: PastDraft): TeamNames {
  const names: Record<string, string> = {};
  for (const pick of draft.picks) {
    names[String(pick.team)] = draft.teamNames?.[String(pick.team)] ?? "A former manager";
  }
  return markMine(names, draft.myTeam);
}

function said(pick: PastPick): string {
  if (pick.keeper) return "kept";
  if (pick.unrated) return "not rated";
  const where = pick.rank === null ? "didn't play" : `${pick.position ?? ""}${pick.rank}`;
  const over = Math.round(pick.over);
  return `${where}, ${over > 0 ? "+" : ""}${over}`;
}

function PickRow(props: {
  readonly pick: PastPick;
  readonly names: TeamNames;
  readonly word?: string;
  /** How it turned out, for the row's color: 0 a clear loss to 4 a clear gain. */
  readonly color?: number | null;
}): JSX.Element {
  const { pick, names, word, color } = props;
  const player = {
    playerId: pick.playerId,
    name: pick.name,
    position: pick.position,
    team: pick.club,
  };
  return (
    <li class="ot-taps" data-step={color ?? undefined}>
      <Tap player={player} />
      <span class="otl-team-words">
        <strong class="otl-team-name">{pick.name}</strong>{" "}
        <span class="otl-team-sub">
          {word ?? `Pick ${pick.pickNo}`}, {names?.[String(pick.team)]}: {said(pick)}
        </span>
      </span>
    </li>
  );
}

function Finds({ draft, names }: { draft: PastDraft; names: TeamNames }): JSX.Element | null {
  const best = bestPick(draft);
  const late = lateFind(draft);
  if (best === null && late === null) return null;
  const spot = (pick: PastPick): string =>
    draft.kind === "auction" ? `$${pick.amount ?? 0}` : `Pick ${pick.pickNo}`;
  return (
    <section class="ots-card" aria-labelledby="otpd-finds">
      <h2 id="otpd-finds">The finds</h2>
      <ol class="otl-teams">
        {best !== null && <PickRow pick={best} names={names} word={`Best, ${spot(best)}`} />}
        {late !== null && (
          <PickRow pick={late} names={names} word={`Latest top ${TOP}, ${spot(late)}`} />
        )}
      </ol>
    </section>
  );
}

function FirstRound({ draft, names }: { draft: PastDraft; names: TeamNames }): JSX.Element {
  return (
    <section class="ots-card otl-wide" aria-labelledby="otpd-first">
      <h2 id="otpd-first">The first round, then and after</h2>
      <p class="otl-note">Where each finished at his position, and points over his draft spot.</p>
      <ol class="otl-teams otpd-first">
        {firstRound(draft).map((pick) => (
          <PickRow key={pick.pickNo} pick={pick} names={names} />
        ))}
      </ol>
    </section>
  );
}

function YouByRound({ drafts }: { drafts: readonly PastDraft[] }): JSX.Element | null {
  const mine = drafts.filter((d) => d.myTeam !== null);
  const bands = youByRound(mine);
  if (bands.length === 0) return null;
  return (
    <section class="ots-card" aria-labelledby="otpd-you">
      <h2 id="otpd-you">You by round</h2>
      <p class="otl-note">
        {mine.length === 1 ? "One season so far." : `Over ${mine.length} seasons.`} Your picks
        against where you took them.
      </p>
      <div class="otpd-fit">
        <table class="otpd-you">
          <thead>
            <tr>
              <th scope="col">Where</th>
              <th scope="col">Beat</th>
              <th scope="col">Matched</th>
              <th scope="col">Missed</th>
            </tr>
          </thead>
          <tbody>
            {bands.map((band) => (
              <tr key={band.label}>
                <th scope="row">{band.label}</th>
                <td data-said="Beat">{band.beat}</td>
                <td data-said="Matched">{band.matched}</td>
                <td data-said="Missed">{band.missed}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** A board where there is room, else the picks round by round. */
function Board({ draft, names }: { draft: PastDraft; names: TeamNames }): JSX.Element {
  const wide = useWide();
  const scale = widest(draft.picks.map(boardPick));
  const rounds = [...new Set(draft.picks.map((p) => p.round))].sort((a, b) => a - b);
  return (
    <section class="ots-card otl-wide otrb" aria-labelledby="otpd-board">
      <h2 id="otpd-board">The {draft.season} draft</h2>
      <p class="otl-note">
        Each pick's points against what that{" "}
        {draft.kind === "auction" ? "price rank" : "draft spot"} returned in your league: green did
        better, red worse.
      </p>
      {wide ? (
        <Grid
          board={resultBoard(boardReport(draft))}
          names={names}
          auction={draft.kind === "auction"}
          shown={draft.picks.length}
        />
      ) : (
        <ol class="otpd-rounds">
          {rounds.map((round) => (
            <li key={round}>
              <h3>Round {round}</h3>
              <ol class="otl-teams">
                {draft.picks
                  .filter((p) => p.round === round)
                  .map((pick) => (
                    <PickRow
                      key={pick.pickNo}
                      pick={pick}
                      names={names}
                      color={step(boardPick(pick), scale)}
                    />
                  ))}
              </ol>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

export function PastDraftsView({ past }: { readonly past: PastDrafts }): JSX.Element {
  const [chosen, setChosen] = useState<string | null>(null);
  const draft = past.seasons.find((d) => d.season === chosen) ?? past.seasons[0];
  if (draft === undefined) {
    return (
      <Empty heading="No past drafts to show yet.">
        {past.closed ?? "This page fills once your league has finished a season on Sleeper."}
      </Empty>
    );
  }
  const names = columnNames(draft);
  return (
    <div class="otl-page" data-cols="">
      <section class="ots-card otl-wide" aria-labelledby="otpd-title">
        <h2 id="otpd-title" class="ot-sr" tabIndex={-1} data-page-heading>
          Our drafts
        </h2>
        <div class="ot-chips" role="group" aria-label="Season">
          {past.seasons.map((d) => (
            <button
              key={d.season}
              type="button"
              aria-pressed={d === draft}
              onClick={() => setChosen(d.season)}
            >
              {d.season}
            </button>
          ))}
        </div>
        {past.notes.map((note) => (
          <p key={note} class="otl-note">
            {note}
          </p>
        ))}
      </section>
      <Finds draft={draft} names={names} />
      <YouByRound drafts={past.seasons} />
      <Board draft={draft} names={names} />
      <FirstRound draft={draft} names={names} />
    </div>
  );
}

function PastDraftsRead(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { fetch, serverUrl, token, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedPastDrafts | null>(null);
  const [attempt, setAttempt] = useState(0);
  const username = usernameFor(props.storage, leagueId);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadPastDrafts(fetch, serverUrl, token, leagueId, username).then((got) => {
      if (live) setLoaded(got);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId, username, attempt]);
  const again = (): void => setAttempt((n) => n + 1);
  if (loaded === null) return <Loading onAgain={again}>Reading your past drafts…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind !== "ok") {
    return <Problem page what="your past drafts" message={loaded.message} onRetry={again} />;
  }
  return (
    <PicturesFrom platform="sleeper">
      <PastDraftsView past={loaded.past} />
    </PicturesFrom>
  );
}

function PastDraftsPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={props.platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  if (props.platform !== "sleeper") {
    return (
      <Empty heading="This page is for Sleeper leagues.">
        Past boards for other leagues aren't shown yet.
      </Empty>
    );
  }
  return <PastDraftsRead key={leagueId} {...props} leagueId={leagueId} />;
}

export const pastDraftsTab: LeagueTab = {
  ...meta("past-drafts"),
  panel: (props) => <PastDraftsPanel {...props} />,
};
