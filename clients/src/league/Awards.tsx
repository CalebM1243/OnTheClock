/**
 * The awards shelf (issue #2277): what each team has won over the season's week recaps,
 * yours first. A badge opens the weeks it was won, each a way to that week's recap.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { AwardsOut, ShelfOut } from "../core/api.gen";
import { ShareButton } from "../share/ShareButton";
import { Problem } from "../site/Problem";
import { askForWeek } from "./asked-week";
import { AWARD_KINDS, finding, totalSaid, weeksSaid } from "./award-words";
import { loadAwards, type LoadedAwards } from "./awards-load";
import { TeamTap } from "./TeamTap";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { usernameFor } from "./load";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { Stale } from "./Stale";
import { twoColumns } from "./split-cards";
import type { LeagueTab, TabProps } from "./types";

function useAwards(props: TabProps, leagueId: string) {
  const { serverUrl, fetch, token, platform, storage } = props;
  const [loaded, setLoaded] = useState<LoadedAwards | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    const username = usernameFor(storage, leagueId);
    void loadAwards(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  return { loaded, retry: () => setAttempt((n) => n + 1) };
}

function Shelf(props: { readonly shelf: ShelfOut; readonly mine: boolean }): JSX.Element {
  const { shelf, mine } = props;
  const [open, setOpen] = useState<string | null>(null);
  const shown = shelf.badges.find((b) => b.kind === open);
  return (
    <section class="ots-card" aria-labelledby={`otla-${shelf.team}`}>
      {/* ot-taps: without it the disc's button covers the whole page. */}
      <div class="otl-half-team ot-taps">
        <TeamTap team={shelf.team} name={shelf.name} mine={mine} size={mine ? "l" : "m"} />
        <span class="otl-team-words">
          <span class="otl-kicker">{mine ? "Your shelf" : totalSaid(shelf)}</span>
          <h3 id={`otla-${shelf.team}`} class="otla-name">
            {shelf.name}
          </h3>
        </span>
      </div>
      {shelf.badges.length === 0 && <p class="otl-note">No awards yet.</p>}
      <ul class="otla-badges">
        {shelf.badges.map((b) => (
          <li key={b.kind}>
            <button
              type="button"
              class="ot-btn otla-badge"
              aria-expanded={open === b.kind}
              onClick={() => setOpen(open === b.kind ? null : b.kind)}
            >
              <b>{b.weeks.length}</b> {AWARD_KINDS[b.kind]?.title ?? b.kind}
            </button>
          </li>
        ))}
      </ul>
      {shown !== undefined && (
        <p class="otla-weeks">
          {AWARD_KINDS[shown.kind]?.title}: {weeksSaid(shown.weeks)}. Recaps:
          {shown.weeks.map((week) => (
            <a
              key={week}
              href="#week-recap"
              aria-label={`Recap of week ${week}`}
              onClick={() => askForWeek(week)}
            >
              {week}
            </a>
          ))}
        </p>
      )}
    </section>
  );
}

export function AwardsView({ awards }: { readonly awards: AwardsOut }): JSX.Element {
  const mine = awards.teams.find((t) => t.team === awards.mine);
  const others = awards.teams.filter((t) => t !== mine);
  const said = finding(awards);
  const missing = awards.missingWeeks;
  return (
    <div class="otl-page otla" data-cols="">
      <section class="ots-card otl-leadcard otla-wide" aria-labelledby="otla-title">
        <h2 id="otla-title" data-page-heading>
          This season
        </h2>
        <p>{said ?? "Each week's awards, counted up."}</p>
        {missing.length > 0 && <p class="otl-note">Not counted: {weeksSaid(missing)}.</p>}
        {mine !== undefined && mine.total > 0 && (
          <ShareButton
            label="Share your shelf"
            load={() => import("../share/sheets").then((m) => m.ShelfSheet)}
            sheet={{ shelf: mine, season: awards.season }}
          />
        )}
      </section>
      {mine !== undefined && (
        <div class="otla-wide">
          <Shelf shelf={mine} mine />
        </div>
      )}
      <div class="otl-twocols">
        {twoColumns(others, (shelf) => 3 + shelf.badges.length).map((part) => (
          <div class="otl-col" key={part[0]?.team}>
            {part.map((shelf) => (
              <Shelf key={shelf.team} shelf={shelf} mine={false} />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

function AwardsBody(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { loaded, retry } = useAwards(props, props.leagueId);
  if (loaded === null) return <Loading>Counting your league's awards…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="awards" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="the awards" message={loaded.message} onRetry={retry} />;
  }
  return <AwardsView awards={loaded.awards} />;
}

function AwardsPanel(props: TabProps): JSX.Element {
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
  return <AwardsBody {...props} leagueId={leagueId} />;
}

export const awardsTab: LeagueTab = {
  ...meta("awards"),
  panel: (props) => <AwardsPanel {...props} />,
};
