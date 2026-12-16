/**
 * Sell high / buy low: your players whose points so far run well ahead of what their
 * role supports (likely to cool off), and rivals' players running well behind it
 * (likely to pick up). Each shows both numbers and what the flags gained when tested
 * on two past seasons. Sleeper leagues for now.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { RegressionCardOut, RegressionFlagOut } from "../core/api.gen";
import { loadChoice, type LeagueFetch } from "./load";
import { loadRegression, type LoadedRegression } from "./regression-load";
import type { LeagueTab, TabProps } from "./types";

export interface SellHighProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly leagueId: string;
  readonly username: string;
}

export function SellHigh(props: SellHighProps): JSX.Element {
  const { serverUrl, fetch, token, leagueId, username } = props;
  const [loaded, setLoaded] = useState<LoadedRegression | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadRegression(fetch, serverUrl, token, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId, username, attempt]);
  if (loaded === null) return <p class="ots-status">Checking who is running hot and cold…</p>;
  if (loaded.kind === "needs-key") {
    return (
      <p class="otd-problem" role="alert">
        Enter your access key on the Waivers tab first.
      </p>
    );
  }
  if (loaded.kind === "not-yet") return <p class="ots-status">{loaded.message}</p>;
  if (loaded.kind === "problem") {
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {loaded.message}
        </p>
        <button type="button" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </div>
    );
  }
  return <SellHighView card={loaded.card} />;
}

/** "8 in 10": a share as the nearest whole number out of ten. */
export function inTen(share: number): string {
  return `${Math.round(Math.min(1, Math.max(0, share)) * 10)} in 10`;
}

/** "about 24 points over the 8 weeks left" (one week: "this week"). */
export function restWords(points: number, weeksLeft: number): string {
  const amount = Math.round(Math.abs(points));
  if (weeksLeft <= 0) return "no regular-season weeks left";
  const span = weeksLeft === 1 ? "this week" : `the ${weeksLeft} weeks left`;
  return `about ${amount} points over ${span}`;
}

function SellHighView(props: { readonly card: RegressionCardOut }): JSX.Element {
  const { card } = props;
  const sell = card.measured.sell;
  const buy = card.measured.buy;
  return (
    <section class="ots-card" aria-labelledby="otl-sellhigh-title">
      <h2 id="otl-sellhigh-title">Sell high, buy low · week {card.week}</h2>
      {card.pastDeadline ? (
        <p class="otl-sellhigh-warn" role="note">
          Your league's trade deadline (week {card.tradeDeadline}) has passed: these are for
          lineup and waiver decisions now.
        </p>
      ) : null}
      {card.prior === "current" ? (
        <p class="otl-sellhigh-warn" role="note">
          No preseason projection was kept this season, so Sleeper's current one stands in. The
          numbers below were tested with the preseason one.
        </p>
      ) : null}
      <h3 class="otl-sellhigh-head">Sell high: your players likely to cool off</h3>
      <FlagList
        flags={card.sell}
        weeksLeft={card.weeksLeft}
        empty="None of your players is running more than 2 points a game ahead of his role."
      />
      {sell ? (
        <p class="otl-note">
          Tested on 2025 and 2026: about {inTen(sell.hit)} flagged players scored less the rest of
          the way, and trading one for a player priced the same gained {sell.edgeLow.toFixed(1)} to{" "}
          {sell.edgeHigh.toFixed(1)} points a game.
        </p>
      ) : null}
      <h3 class="otl-sellhigh-head">Buy low: rivals' players likely to pick up</h3>
      <FlagList
        flags={card.buy}
        weeksLeft={card.weeksLeft}
        empty="No rival's player is running more than 2 points a game behind his role."
      />
      {buy ? (
        <p class="otl-note">
          Less sure than sell-high: about {inTen(buy.hit)} flagged players scored more the rest of
          the way; the gain was {buy.edgeHigh.toFixed(1)} points a game in one season and{" "}
          {buy.edgeLow.toFixed(1)} (not clearly above zero) in the other.
        </p>
      ) : null}
      <p class="otl-note">
        "Likely", not certain. Points so far is what most managers price a player on. The estimate
        also weighs his preseason projection and how much of his scoring came from targets,
        carries and passes rather than touchdowns, which repeat less. A flag needs at least 4
        games and a gap of {card.gap.toFixed(0)} points a game.
      </p>
    </section>
  );
}

function FlagList(props: {
  readonly flags: readonly RegressionFlagOut[];
  readonly weeksLeft: number;
  readonly empty: string;
}): JSX.Element {
  const { flags, weeksLeft, empty } = props;
  if (flags.length === 0) return <p class="ots-status">{empty}</p>;
  return (
    <ul class="otl-sellhigh">
      {flags.map((f) => (
        <li key={`${f.team}-${f.playerId}`} class={`otl-sellhigh-row otl-sellhigh-${f.kind}`}>
          <div class="otl-sellhigh-main">
            <strong>{f.name}</strong>
            <span class="otl-sellhigh-meta">
              {f.position}
              {f.nflTeam ? ` · ${f.nflTeam}` : ""}
              {f.kind === "buy" ? ` · ${f.teamName}` : ""}
            </span>
          </div>
          <div class="otl-sellhigh-nums">
            <span>
              {f.pointsPerGame.toFixed(1)} so far ({f.games} games) → likely{" "}
              <b>{f.formPerGame.toFixed(1)}</b> a game
            </span>
            <span class="otl-sellhigh-rest">
              {f.kind === "sell" ? "May give back " : "May add "}
              {restWords(f.restOfSeason, weeksLeft)}
            </span>
          </div>
        </li>
      ))}
    </ul>
  );
}

/** The tab: Sleeper leagues chosen on the Waivers tab. */
function SellHighPanel(props: TabProps): JSX.Element {
  if (props.platform !== "sleeper") {
    return (
      <p class="ots-status">Sell high, buy low works on Sleeper leagues for now; ESPN is next.</p>
    );
  }
  const choice = loadChoice(props.storage);
  if (choice === null) {
    return <p class="ots-status">Pick your Sleeper league on the Waivers tab first.</p>;
  }
  return (
    <SellHigh
      serverUrl={props.serverUrl}
      fetch={props.fetch}
      token={props.token}
      leagueId={choice.leagueId}
      username={choice.username}
    />
  );
}

export const SELLHIGH_CSS = `
.otl-sellhigh-head { font-size: 16px; margin: 16px 0 8px; }
.otl-sellhigh-warn { background: #2a2210; border: 1px solid #6b5212; color: #ffd98a; border-radius: 10px; padding: 8px 12px; font-size: 14px; }
.otl-sellhigh { list-style: none; margin: 0 0 4px; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.otl-sellhigh-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 4px 12px; padding: 12px 14px; border-radius: 12px; background: #0f1318; border: 1px solid #2a323d; border-left-width: 4px; }
.otl-sellhigh-sell { border-left-color: #ff8a7a; }
.otl-sellhigh-buy { border-left-color: #5fd38d; }
.otl-sellhigh-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.otl-sellhigh-main strong { font-size: 16px; overflow-wrap: anywhere; }
.otl-sellhigh-meta { color: #a7b1bf; font-size: 13px; }
.otl-sellhigh-nums { display: flex; flex-direction: column; gap: 2px; text-align: right; color: #cfd6df; font-size: 14px; font-variant-numeric: tabular-nums; }
.otl-sellhigh-rest { color: #a7b1bf; font-size: 13px; }
@media (max-width: 640px) {
  .otl-sellhigh-row { grid-template-columns: 1fr; }
  .otl-sellhigh-nums { text-align: left; }
}
`;

export const sellHighTab: LeagueTab = {
  id: "sellhigh",
  label: "Sell high / buy low",
  panel: (props) => <SellHighPanel {...props} />,
  css: SELLHIGH_CSS,
};
