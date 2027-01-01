/** Lineup, Waivers and Trades after the league's season: one sentence on when they open,
 * the pages that have something from the season, and the way to Off-season. Any other page
 * closed by the season, and a Yahoo league, keeps the one card. */
import type { JSX } from "preact";

import { Empty } from "../site/Empty";
import { part } from "../site/later";
import { ClosedFind } from "./ClosedFind";
import type { ClosedTabId } from "./closed-rows";
import { stillTrades } from "./kind";
import { toKickoff } from "./kickoff";
import { Loading } from "./Loading";
import { OFF_SEASON, SEASON_OVER, useOffSeason } from "./off-season";
import type { TabProps } from "./types";

const OPENS: Readonly<Record<ClosedTabId, string>> = {
  lineup: "Lineups open",
  waivers: "Waivers open",
  trade: "Trades open",
};

const rows = part(
  "closed-rows",
  () => import("./closed-rows"),
  (module) => module.CLOSED_ROWS_CSS,
  <Loading shape="rows">Finding your season…</Loading>,
);

const isTab = (tab: string): tab is ClosedTabId => Object.hasOwn(OPENS, tab);

type Props = TabProps & {
  readonly tab: string;
  readonly message: string;
  readonly leagueId?: string | null;
};

/** A dynasty league trades on: its players are kept, whatever the season says. */
const tradesOn = (props: Props): boolean => props.tab === "trade" && stillTrades(props);

function Words(props: Props): JSX.Element {
  const { message, tab, now } = props;
  if (tradesOn(props)) {
    return (
      <>
        Your dynasty league can still trade. Check an offer with values that look past this season.
      </>
    );
  }
  const opens = isTab(tab) ? OPENS[tab] : "This page opens";
  return (
    <>
      <span>{message === SEASON_OVER ? `${opens} again with week 1.` : message}</span>{" "}
      {toKickoff(now())}.
    </>
  );
}

function Lead(props: Props & { readonly tab: ClosedTabId }): JSX.Element {
  const { onOpenTab, leagueId = null } = props;
  const it = rows.useIt("your season");
  return (
    <div class="otl-page otl-off">
      <section class="ots-card otl-menu otl-closed" aria-labelledby="otl-draft-title">
        <h2 id="otl-draft-title" data-page-heading>
          {SEASON_OVER}
        </h2>
        <p class="otl-off-text">
          <Words {...props} />
        </p>
        {tradesOn(props) && (
          <a class="ot-btn" data-kind="primary" href="/app/dynasty/#trade">
            Check a trade
          </a>
        )}
        {it.here === null ? it.wait : <it.here.ClosedRows {...props} leagueId={leagueId} />}
        {onOpenTab !== undefined && (
          <button type="button" class="ot-btn" onClick={() => onOpenTab("week")}>
            Go to {OFF_SEASON}
          </button>
        )}
      </section>
    </div>
  );
}

export function ClosedTab(props: Props): JSX.Element {
  const { tab, onOpenTab } = props;
  useOffSeason(props);
  const go = `Go to ${OFF_SEASON}`;
  const home = onOpenTab === undefined ? null : { label: go, onClick: () => onOpenTab("week") };
  const closed =
    isTab(tab) && props.platform !== "yahoo" ? (
      <Lead {...props} tab={tab} />
    ) : (
      <Empty
        heading={SEASON_OVER}
        headingId="otl-draft-title"
        {...(home === null ? {} : { action: home })}
      >
        <Words {...props} />
      </Empty>
    );
  if (tab !== "waivers" || props.platform === "yahoo") return closed;
  return (
    <>
      {closed}
      <ClosedFind fetch={props.fetch} serverUrl={props.serverUrl} token={props.token} />
    </>
  );
}
