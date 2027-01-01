/**
 * The rest of the Draft page before a draft (#3152), under what is left to do: the first
 * rounds played out, who usually goes around the person's picks, and their own plan in one
 * line. Its own script and styles: the page's first draw doesn't wait for any of it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { planRows } from "../board/plan/model";
import { useOwnPicks } from "../board/plan/use-own-picks";
import { usePlan } from "../board/plan/use-plan";
import { AroundPickCard } from "../league/AroundPick";
import type { DraftDay } from "../league/draft-day";
import { FirstRounds } from "../league/FirstRounds";
import type { Asked } from "../league/first-rounds";
import { START_CSS } from "../league/start.styles";
import type { PracticeFetch } from "../practice/load";
import type { LoadDay, NextLeague } from "./lobby-read";
import type { TextStore } from "./remembered";

export interface DraftPrepProps {
  readonly league: NextLeague;
  readonly leagueUser: string | null;
  readonly loadDay: LoadDay;
  readonly storage: TextStore;
  readonly token: string;
}

/** Whose first rounds can be played out: a redraft snake or linear draft of a Sleeper or
 * ESPN league; with no order set, the person's spot comes from what they chose, or none. */
export function playable(league: NextLeague, day: DraftDay, user: string | null): Asked | null {
  const { setup } = day;
  const { platform, leagueId } = league;
  if (platform === "yahoo") return null;
  if (setup.auction || setup.formatName === "dynasty" || setup.rookie !== undefined) return null;
  const teams = setup.leagueTeams ?? setup.teams;
  return { platform, leagueId, user: user ?? "", spot: setup.slot, teams };
}

const server = (
  token: string,
): { fetch: PracticeFetch; baseUrl: string; serverUrl: string; token: string } => ({
  fetch: (url, init) => window.fetch(url, init),
  baseUrl: window.location.origin,
  serverUrl: window.location.origin,
  token,
});

/** "4 of 15 rounds planned", once one is, and the way to the plan. An auction is planned in dollars. */
function PlanShort(props: { readonly day: DraftDay } & DraftPrepProps): JSX.Element | null {
  const { day, league, storage, token } = props;
  const at = server(token);
  const plan = usePlan(at, `${league.platform}:${league.leagueId}`);
  const own = useOwnPicks(day.setup, at, storage);
  if (day.setup.auction || plan.rounds === null) return null;
  const rounds = planRows(day.setup, own).length;
  const planned = plan.rounds.filter((r) => (r.players?.length ?? 0) > 0).length;
  // An empty plan is the list's "Plan your picks": not said twice (#3197).
  if (planned === 0) return null;
  return (
    <section class="ots-card otd-plan" aria-labelledby="otd-plan-title">
      <h2 id="otd-plan-title">My plan</h2>
      <p>
        {planned} of {rounds} rounds planned.{" "}
        <a class="ots-asked" href="/app/board/#my-plan">
          Open my plan
        </a>
      </p>
    </section>
  );
}

/** The league's draft day, read once. */
function useDay(props: DraftPrepProps): DraftDay | null {
  const { league, leagueUser, loadDay, token } = props;
  const [day, setDay] = useState<DraftDay | null>(null);
  useEffect(() => {
    const { platform, leagueId: id } = league;
    if (platform === "yahoo" || (platform === "sleeper" && leagueUser === null)) return undefined;
    let live = true;
    const asked =
      platform === "espn"
        ? { kind: "espn" as const, id }
        : { kind: "sleeper" as const, id, user: leagueUser ?? "" };
    void loadDay(asked, token).then((found) => {
      if (live) setDay(found);
    });
    return () => void (live = false);
  }, [league.platform, league.leagueId, leagueUser, token]);
  return day;
}

export function DraftPrep(props: DraftPrepProps): JSX.Element | null {
  const day = useDay(props);
  if (day === null) return null;
  const at = server(props.token);
  const asked = playable(props.league, day, props.leagueUser);
  return (
    <div class="otd-prep">
      <style>{`.otd-prep { display: contents; }${START_CSS}`}</style>
      {asked === null ? null : (
        <FirstRounds
          key={`${asked.platform}:${asked.leagueId}`}
          client={at}
          asked={asked}
          setup={day.setup}
        />
      )}
      <AroundPickCard fetch={at.fetch} serverUrl={at.serverUrl} token={props.token} day={day} />
      <PlanShort {...props} day={day} />
    </div>
  );
}
