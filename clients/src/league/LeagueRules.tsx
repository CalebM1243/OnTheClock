/**
 * The "League rules" page (issue #2038): the league's lineup, scoring, pickups, trades and
 * season in plain words, what is unusual on top. The words come from the server.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { LeagueRulesAnswer, RuleGroup } from "../core/api.gen";
import { Empty } from "../site/Empty";
import { Problem } from "../site/Problem";
import { keepDates } from "./season-line";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { leaguePage, siteName } from "./platform-link";
import type { LeagueFetch, Platform } from "./load";
import { loadRules, type LoadedRules } from "./rules-load";
import { SeasonDates } from "./SeasonDates";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";

export const PARTIAL = "ESPN doesn't send every rule here, so this page may not have them all.";
export const BEST_BALL = "Best ball: your best lineup counts on its own each week.";

function Rows({ group }: { readonly group: RuleGroup }): JSX.Element {
  return (
    <table class="otl-rules-table" aria-label={group.title}>
      <tbody>
        {group.rows.map((row) => (
          <tr key={row.label}>
            <th scope="row">{row.label}</th>
            <td>{row.value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Group({ group }: { readonly group: RuleGroup }): JSX.Element {
  if (group.closed) {
    return (
      <details class="ots-card otl-rules-group">
        <summary>
          <h2>{group.title}</h2>
        </summary>
        <Rows group={group} />
      </details>
    );
  }
  return (
    <section class="ots-card otl-rules-group">
      <h2>{group.title}</h2>
      <Rows group={group} />
    </section>
  );
}

const day = (iso: string): string =>
  new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });

/** The heading of the card on top: what is unusual, or that nothing is. */
const heading = (rules: LeagueRulesAnswer): string =>
  rules.different.length > 0 ? "Different from most leagues" : "Your league's rules";

export function RulesView(props: {
  readonly rules: LeagueRulesAnswer;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly now?: number;
}): JSX.Element {
  const { rules, platform, leagueId, now = Date.now() } = props;
  const href = leaguePage(platform, leagueId);
  if (rules.groups.length === 0) {
    return (
      <Empty heading="No rules to show" headingId="otl-rules-none">
        {siteName(platform)} didn't send this league's rules.
      </Empty>
    );
  }
  return (
    <div class="otl-rules">
      <SeasonDates rules={rules} platform={platform} leagueId={leagueId} now={now} />
      <section class="ots-card">
        <h2 data-page-heading={rules.dates.length === 0 ? true : undefined}>{heading(rules)}</h2>
        {rules.different.length > 0 && (
          <ul class="otl-rules-odd">
            {rules.different.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        )}
        {rules.bestBall && <p class="otl-note">{BEST_BALL}</p>}
        {rules.partial && <p class="otl-note">{PARTIAL}</p>}
        {rules.readAt !== null && <p class="otl-note">Read from ESPN {day(rules.readAt)}.</p>}
        {href !== null && (
          <a class="otl-rules-go" href={href} target="_blank" rel="noopener noreferrer">
            Open the league on {siteName(platform)}
          </a>
        )}
      </section>
      {rules.groups.map((group) => (
        <Group key={group.title} group={group} />
      ))}
    </div>
  );
}

interface PageProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly reader: TabProps;
}

function LeagueRules(props: PageProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, reader } = props;
  const [loaded, setLoaded] = useState<LoadedRules | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadRules(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (!live) return;
      setLoaded(result);
      if (result.kind === "ok") keepDates(reader, leagueId, result.rules.dates);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  const again = (): void => setAttempt((n) => n + 1);
  if (loaded === null) return <Loading shape="rows">Reading your league's rules…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return (
      <Stale message={loaded.message} leagueId={leagueId} over={loaded.over} onAgain={again} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="the league's rules" message={loaded.message} onRetry={again} />;
  }
  const now = reader.now();
  return <RulesView rules={loaded.rules} platform={platform} leagueId={leagueId} now={now} />;
}

function RulesPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return <NoLeague {...props} leagueId={leagueId} />;
  }
  return (
    <LeagueRules
      serverUrl={props.serverUrl}
      fetch={props.fetch}
      token={props.token}
      platform={props.platform}
      leagueId={leagueId}
      reader={props}
    />
  );
}

export const rulesTab: LeagueTab = {
  ...meta("rules"),
  panel: (props) => <RulesPanel {...props} />,
};
