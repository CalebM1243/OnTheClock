/**
 * Every team's waiver money and claim place, with the season's biggest winning bids
 * (issue #2075): a sheet over the Waivers tab. It asks the server once, when opened.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { BigBid, TeamMoney, WaiverMoney } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { Icon } from "../site/Icon";
import { showDialog, useOverPage } from "../site/over-page";
import { Problem } from "../site/Problem";
import { TeamDisc } from "../site/TeamDisc";
import { ageText, failure, request, type Failure, type LeagueFetch } from "./load";
import { NFL_GAME_CSS } from "./nfl-game.styles";
import type { TabHistory } from "./tab-history";

export interface MoneyPlace {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly platform: "sleeper" | "espn";
  readonly leagueId: string;
  /** The Sleeper username; null for ESPN. */
  readonly username: string | null;
  readonly now: () => number;
  readonly tabHistory?: TabHistory | undefined;
}

export interface WaiverMoneyProps extends MoneyPlace {
  readonly from: HTMLElement;
  readonly onClose: () => void;
}

type Got = { readonly kind: "ok"; readonly money: WaiverMoney } | Failure;

const LOAD_MS = 15_000;
const NONE = "This league has no waiver money and no claim order.";

function load(place: MoneyPlace): Promise<Got> {
  const { fetch, serverUrl, token, platform, leagueId, username } = place;
  const who = username === null ? "" : `?user=${encodeURIComponent(username)}`;
  return request<Got>(
    fetch,
    serverUrl,
    token,
    `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/waiver-money${who}`,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NONE);
      const money = (await answer.json().catch(() => null)) as WaiverMoney | null;
      return Array.isArray(money?.teams)
        ? { kind: "ok", money }
        : { kind: "problem", message: NONE, retry: true };
    },
    LOAD_MS,
  );
}

export function WaiverMoneySheet(props: WaiverMoneyProps): JSX.Element {
  const [got, setGot] = useState<Got | null>(null);
  const [attempt, setAttempt] = useState(0);
  const { box, close } = useOverPage({
    tabHistory: props.tabHistory,
    from: props.from,
    onClose: props.onClose,
    show: (dialog) => {
      showDialog(dialog);
      dialog?.focus({ preventScroll: true });
    },
  });
  useEffect(() => {
    let live = true;
    setGot(null);
    void load(props).then((answer) => {
      if (live) setGot(answer);
    });
    return () => {
      live = false;
    };
  }, [attempt]);
  const money = got?.kind === "ok" ? got.money : null;
  return (
    <dialog
      ref={box}
      class="otl-box otl-money"
      tabIndex={-1}
      aria-labelledby="otl-money-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === box.current) close(); // the page around it
      }}
    >
      <style>{NFL_GAME_CSS + MONEY_CSS}</style>
      <div class="otl-box-head">
        <h2 id="otl-money-title">
          {money !== null && money.budget === null ? "Claim order" : "Waiver money"}
        </h2>
        <button type="button" class="otl-box-close" aria-label="Close" onClick={() => close()}>
          <Icon name="x" />
        </button>
      </div>
      <div class="otl-box-body">
        {got === null && <p role="status">Reading your league…</p>}
        {got !== null && got.kind !== "ok" && (
          <Problem
            what="the waiver list"
            message={got.kind === "needs-key" ? "Your sign-in has run out." : got.message}
            onRetry={() => setAttempt((n) => n + 1)}
          />
        )}
        {money !== null && <Teams money={money} now={props.now()} />}
      </div>
    </dialog>
  );
}

/** Your place in one sentence. */
export function yourPlace(money: WaiverMoney): string {
  const mine = money.teams.find((t) => t.team === money.mine);
  if (money.budget === null) {
    if (mine === undefined || mine.place === null)
      return "Your place in the claim order isn't known.";
    return `You claim ${ordinal(mine.place)}.`;
  }
  if (mine === undefined || mine.left === null) return "How much you have left isn't known.";
  const more = money.teams.filter((t) => t.left !== null && t.left > (mine.left as number)).length;
  const others =
    more === 0 ? "No team has more" : more === 1 ? "1 team has more" : `${more} teams have more`;
  return `You have $${mine.left} of $${money.budget} left. ${others} than you.`;
}

const RULES = {
  rolling: "A team that wins a claim moves to the back of the order.",
  standings: "The order follows the standings: the worst team claims first.",
} as const;

function Row(props: { readonly team: TeamMoney; readonly money: WaiverMoney }): JSX.Element {
  const { team, money } = props;
  const mine = team.team === money.mine;
  const name = mine ? `${team.name} (you)` : team.name;
  const place = team.place === null ? null : `Claims ${ordinal(team.place)}`;
  return (
    <li class="otl-money-row">
      <TeamDisc team={team.team} name={name} mine={mine} size="s" />
      <span class="otl-money-name">{name}</span>
      {money.budget === null ? (
        <strong>{team.place === null ? "Not known" : ordinal(team.place)}</strong>
      ) : (
        <span class="otl-money-left">
          <strong>{team.left === null ? "Not known" : `$${team.left}`}</strong>
          {place !== null && <span class="otl-money-place">{place}</span>}
        </span>
      )}
    </li>
  );
}

function Bid(props: { readonly bid: BigBid; readonly money: WaiverMoney }): JSX.Element {
  const { bid, money } = props;
  const team = money.teams.find((t) => t.team === bid.team)?.name ?? `Team ${bid.team}`;
  return (
    <li class="otl-money-row">
      <span class="otl-money-name">
        <b>{bid.player.name}</b>
        <span class="otl-money-place">
          Week {bid.week} · {team}
        </span>
      </span>
      <strong>${bid.amount}</strong>
    </li>
  );
}

function Teams(props: { readonly money: WaiverMoney; readonly now: number }): JSX.Element {
  const { money, now } = props;
  const age = ageText(money.readAt, now).replace(" old", " ago");
  return (
    <>
      <p class="otl-money-you">{yourPlace(money)}</p>
      {money.order !== null && <p class="otl-note">{RULES[money.order]}</p>}
      <ol class="otl-money-list">
        {money.teams.map((team) => (
          <Row key={team.team} team={team} money={money} />
        ))}
      </ol>
      {money.biggest.length > 0 && (
        <>
          <h3>Biggest bids this season</h3>
          <ol class="otl-money-list">
            {money.biggest.map((bid) => (
              <Bid key={`${bid.week} ${bid.player.playerId}`} bid={bid} money={money} />
            ))}
          </ol>
        </>
      )}
      {age !== "" && <p class="otl-note">Read on ESPN {age}.</p>}
    </>
  );
}

const MONEY_CSS = `
@media (min-width: 700px) { .otl-money { width: min(480px, 100vw - 2 * var(--ot-space-4)); } }
.otl-money-list { display: grid; gap: var(--ot-space-2); margin: 0; padding: 0; list-style: none; }
.otl-money-row { display: flex; align-items: center; gap: var(--ot-space-3); min-width: 0; }
.otl-money-name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.otl-money-name b, .otl-money-name .otl-money-place { display: block; }
.otl-money-left { display: grid; justify-items: end; font-variant-numeric: tabular-nums; }
.otl-money-place { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-money-you { font-weight: 600; }
`;
