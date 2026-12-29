/**
 * The "Weeks ahead" page (issue #1978): every week left after this one, with who is on a bye,
 * which spots nobody can fill and the best lineup (docs/WAIVERS.md, "Weeks ahead").
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AheadSeat, AheadWeek, WaiverPlayer, WeeksAheadAnswer } from "../core/api.gen";
import { Tap, TapName, withNames } from "../player/Tap";
import { Empty } from "../site/Empty";
import { Problem } from "../site/Problem";
import { PlayerMeta } from "../ui/PlayerMeta";
import { knownNoMoves } from "./kind";
import { usernameFor, type LeagueFetch, type Platform } from "./load";
import { Loading } from "./Loading";
import { MORE } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { PicturesFrom } from "./pics";
import { SlotName } from "./slot-name";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";
import { loadWeeksAhead, type LoadedWeeks } from "./weeks-ahead-load";
import { openTags, weeksSentence } from "./weeks-ahead-words";
import { WHY_WEEKS_AHEAD } from "../site/why-differ";

export const BYES_UNKNOWN = "Byes aren't known right now, so none are shown.";
export const USUAL_GAME =
  "Later weeks are each player's usual game, with byes and injuries counted.";

interface PageProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | undefined;
  /** Opens the Waivers tab; absent where there are no pickups. */
  readonly toWaivers: (() => void) | undefined;
}

function Seat({ seat }: { readonly seat: AheadSeat }): JSX.Element {
  return (
    <li class="ot-taps">
      <span class="otl-wk-slot">
        <SlotName slot={seat.slot} />
      </span>
      <Tap player={seat.player} />
      <span class="otl-wk-who">
        <span>
          <TapName player={seat.player} beside />
        </span>
        <PlayerMeta player={seat.player} />
      </span>
      <b>{seat.points.toFixed(1)}</b>
    </li>
  );
}

const names = (players: readonly WaiverPlayer[]): string => players.map((p) => p.name).join(", ");

/** Under the week and outside its summary: each picture is a button of its own. */
function Byes({ byes }: { readonly byes: readonly WaiverPlayer[] }): JSX.Element | null {
  if (byes.length === 0) return null;
  return (
    <p class="otl-wk-faces">
      <span>Bye</span>
      {byes.map((player) => (
        <Tap key={player.playerId} alone size="s" player={player} />
      ))}
    </p>
  );
}

function Week(props: {
  readonly week: AheadWeek;
  /** The most points of any week shown: the bars share one scale. */
  readonly most: number;
  readonly toWaivers: (() => void) | undefined;
}): JSX.Element {
  const { week, most, toWaivers } = props;
  const share = most > 0 ? Math.min(100, (week.points / most) * 100) : 0;
  return (
    <li>
      <details>
        <summary>
          <span class="otl-wk-head">
            <strong>Week {week.week}</strong>{" "}
            {openTags(week.open).map((tag) => (
              <span key={tag} class="otl-wk-open">
                {tag}
              </span>
            ))}
          </span>
          <span class="otl-wk-points">
            {week.points.toFixed(1)} <span class="ot-sr">points</span>
          </span>
          <span class="otl-wk-bar" aria-hidden="true">
            <i style={{ width: `${share.toFixed(1)}%` }} />
          </span>
        </summary>
        <ul class="otl-wk-seats" aria-label={`Week ${week.week} best lineup`}>
          {week.lineup.map((seat) => (
            <Seat key={seat.player.playerId} seat={seat} />
          ))}
        </ul>
        {week.byes.length > 0 && (
          <p class="otl-note">{withNames(`On a bye: ${names(week.byes)}.`, week.byes)}</p>
        )}
      </details>
      <Byes byes={week.byes} />
      {week.open.length > 0 && toWaivers !== undefined && (
        <button type="button" class="otl-wk-go" onClick={toWaivers}>
          Look on Waivers
          <span class="ot-sr"> for week {week.week}</span>
        </button>
      )}
    </li>
  );
}

export function WeeksView(props: {
  readonly ahead: WeeksAheadAnswer;
  readonly toWaivers: (() => void) | undefined;
}): JSX.Element {
  const { ahead, toWaivers } = props;
  if (ahead.out !== null) {
    return (
      <Empty heading="No weeks to plan" headingId="otl-wk-none">
        {ahead.out}
      </Empty>
    );
  }
  if (ahead.weeks.length === 0) {
    return (
      <Empty heading="No weeks to plan" headingId="otl-wk-none">
        There's nothing to show after this week.
      </Empty>
    );
  }
  const most = Math.max(...ahead.weeks.map((week) => week.points));
  return (
    <section class="ots-card" aria-label={MORE.weeks.label}>
      <h2 class="otl-wk-answer" data-page-heading>
        {weeksSentence(ahead.weeks, ahead.byesKnown)}
      </h2>
      {!ahead.byesKnown && <p class="otl-note">{BYES_UNKNOWN}</p>}
      <ul class="otl-wk-list">
        {ahead.weeks.map((week) => (
          <Week key={week.week} week={week} most={most} toWaivers={toWaivers} />
        ))}
      </ul>
      <p class="otl-note">
        {USUAL_GAME} {WHY_WEEKS_AHEAD}
      </p>
    </section>
  );
}

function WeeksAhead(props: PageProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [loaded, setLoaded] = useState<LoadedWeeks | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadWeeksAhead(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  const again = (): void => setAttempt((n) => n + 1);
  if (loaded === null) return <Loading shape="rows">Looking at the weeks to come…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return (
      <Stale message={loaded.message} leagueId={leagueId} over={loaded.over} onAgain={again} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="the weeks ahead" message={loaded.message} onRetry={again} />;
  }
  return <WeeksView ahead={loaded.ahead} toWaivers={props.toWaivers} />;
}

function WeeksPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return <NoLeague {...props} leagueId={leagueId} />;
  }
  const { onOpenTab } = props;
  const pickups = !knownNoMoves(props).pickups;
  return (
    <PicturesFrom platform={props.platform}>
      <WeeksAhead
        serverUrl={props.serverUrl}
        fetch={props.fetch}
        token={props.token}
        platform={props.platform}
        leagueId={leagueId}
        username={usernameFor(props.storage, leagueId)}
        toWaivers={pickups && onOpenTab !== undefined ? () => onOpenTab("waivers") : undefined}
      />
    </PicturesFrom>
  );
}

export const weeksTab: LeagueTab = {
  ...MORE.weeks,
  panel: (props) => <WeeksPanel {...props} />,
};
