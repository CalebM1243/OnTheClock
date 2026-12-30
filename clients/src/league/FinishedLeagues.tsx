/**
 * The finished leagues of "Your leagues" (issue #1540). While a league is still being
 * played they are folded away. Once none is, each has a card that says how it ended, from
 * the answer its own finished page reads (finish.ts). A league that was renewed gives its
 * place to this year's and stays in the fold.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import { Icon } from "../site/Icon";
import { TeamDisc } from "../site/TeamDisc";
import type { AllLeaguesProps } from "./AllLeagues";
import { leagueKey, MAX_READ, renewedIn, type MyLeague } from "./all-leagues";
import { useOrder } from "./card-order";
import { finishOf as endOf, type Finish } from "./finish";
import { loadPlayoffOdds } from "./oddsLoad";
import { SITES } from "./guillotine-week";

type Server = Pick<AllLeaguesProps, "serverUrl" | "fetch" | "token">;

const DAY_MS = 24 * 3600 * 1000;

/** How leagues ended, kept while the site is open: it doesn't change. `finish` is `null` for a league that has no end to tell. */
const kept = new Map<string, { readonly finish: Finish | null; readonly at: number }>();

export function forgetFinishes(): void {
  kept.clear();
}

/** `undefined`: it couldn't be read, so the next visit asks again. */
async function readFinish(at: Server, league: MyLeague): Promise<Finish | null | undefined> {
  const { fetch, serverUrl, token } = at;
  const { platform, leagueId } = league;
  const username = league.username ?? "";
  const odds = await loadPlayoffOdds(fetch, serverUrl, token, { platform, leagueId, username });
  if (odds.kind !== "ok" && odds.kind !== "stale") return undefined;
  return odds.kind === "ok" ? endOf(odds.odds) : null;
}

interface Finishes {
  readonly finishOf: (league: MyLeague) => Finish | null;
  /** It is still to be read. */
  readonly waiting: (league: MyLeague) => boolean;
}

/** How these leagues ended, read one after another, once a visit. */
function useFinishes(
  props: Server & Pick<AllLeaguesProps, "now">,
  all: readonly MyLeague[],
): Finishes {
  const { serverUrl, fetch, token, now } = props;
  const leagues = all.slice(0, MAX_READ);
  const id = (league: MyLeague): string =>
    [serverUrl, token, league.username ?? "", leagueKey(league)].join(" ");
  const [failed, setFailed] = useState<ReadonlySet<string>>(new Set());
  const [, draw] = useState(0);
  const isKept = (league: MyLeague): boolean =>
    now() - (kept.get(id(league))?.at ?? -Infinity) < DAY_MS;
  useEffect(() => {
    let live = true;
    void (async () => {
      for (const league of leagues) {
        if (isKept(league) || failed.has(id(league))) continue;
        const finish = await readFinish({ serverUrl, fetch, token }, league);
        if (finish !== undefined) kept.set(id(league), { finish, at: now() });
        if (!live) return;
        if (finish === undefined) setFailed((was) => new Set(was).add(id(league)));
        else draw((n) => n + 1);
      }
    })();
    return () => {
      live = false;
    };
  }, [leagues.map(id).join()]);
  return {
    finishOf: (league) => kept.get(id(league))?.finish ?? null,
    waiting: (league) =>
      leagues.includes(league) && !kept.has(id(league)) && !failed.has(id(league)),
  };
}

const wonIt = (finish: Finish | null): boolean =>
  finish !== null && finish.mine?.team === finish.champion.team;

function End(props: { readonly finish: Finish }): JSX.Element {
  const { finish } = props;
  const { champion, mine } = finish;
  const won = wonIt(finish);
  const text = won ? "You won the title" : (mine?.state ?? null);
  const winner = won ? null : champion.name;
  const shown = mine ?? champion;
  return (
    <div class="ola-match ola-end">
      <TeamDisc team={shown.team} name={shown.name} mine={mine !== null} plain />
      <span class="ola-words">
        {text !== null && <strong>{text}</strong>}
        {winner !== null &&
          (text === null ? (
            <strong>{winner} won</strong>
          ) : (
            <span class="ola-line">
              <span>{winner} won</span>
            </span>
          ))}
      </span>
      {won && <Icon name="award" size={28} />}
    </div>
  );
}

function FinishedCard(props: {
  readonly league: MyLeague;
  readonly finish?: Finish | null;
  readonly waiting?: boolean;
  readonly onOpen: AllLeaguesProps["onOpen"];
}): JSX.Element {
  const { league, finish } = props;
  return (
    <li class="ots-card ola-card">
      <div class="ola-head">
        <h2>
          <button type="button" class="ola-open ot-cover" onClick={() => props.onOpen(league)}>
            {league.name}
          </button>
        </h2>
        <span class="ola-site">{SITES[league.platform]}</span>
      </div>
      {finish ? <End finish={finish} /> : props.waiting && <div class="ola-end" />}
      {finish && (
        // Opening the league first makes it the one the book is of.
        <a class="ot-btn" href="/app/yearbook/" onClick={() => props.onOpen(league)}>
          Yearbook
        </a>
      )}
    </li>
  );
}

function Fold(props: {
  readonly leagues: readonly MyLeague[];
  readonly onOpen: AllLeaguesProps["onOpen"];
}): JSX.Element | null {
  const n = props.leagues.length;
  if (n === 0) return null;
  return (
    <details class="otl-more ola-ended">
      <summary>{n === 1 ? "1 finished league" : `${n} finished leagues`}</summary>
      <ul class="ola-list">
        {props.leagues.map((league) => (
          <FinishedCard key={leagueKey(league)} league={league} onOpen={props.onOpen} />
        ))}
      </ul>
    </details>
  );
}

/** This year's league of the same name is listed too: this one is last season's. */
function renewed(league: MyLeague, active: readonly MyLeague[]): boolean {
  return active.some((other) => other.platform === league.platform && other.name === league.name);
}

function OpenCards(
  props: Server &
    Pick<AllLeaguesProps, "now" | "onOpen" | "storage"> & {
      readonly leagues: readonly MyLeague[];
      /** No other league to look at: a line above says so. */
      readonly alone: boolean;
    },
): JSX.Element {
  const key = props.leagues.map(leagueKey).join();
  const byName = useMemo(
    () => [...props.leagues].sort((a, b) => a.name.localeCompare(b.name)),
    [key],
  );
  const { finishOf, waiting } = useFinishes(props, byName);
  const titles = byName.filter((league) => wonIt(finishOf(league)));
  const best = [...titles, ...byName.filter((league) => !titles.includes(league))];
  const settled = !byName.some(waiting);
  const { shown } = useOrder(byName, best, settled, props.storage, "finished");
  return (
    <>
      {props.alone && <p class="ola-sum">{aloneText(shown)}</p>}
      <ul class="ola-list">
        {shown.map((league) => (
          <FinishedCard
            key={leagueKey(league)}
            league={league}
            finish={finishOf(league)}
            waiting={waiting(league)}
            onOpen={props.onOpen}
          />
        ))}
      </ul>
    </>
  );
}

/** What stands over the finished leagues when there is no other. In spring they are last
 * season's, as the chooser says too. */
function aloneText(leagues: readonly MyLeague[]): string {
  const last = leagues.find((league) => league.lastSeason);
  if (last !== undefined) {
    const next = Number(last.season ?? NaN) + 1;
    return `Not renewed${next > 0 ? ` for ${next}` : ""} yet. Here is last season.`;
  }
  return leagues.length === 1
    ? "Your season is over. See how it ended."
    : "Your seasons are over. See how each one ended.";
}

export function Finished(
  props: AllLeaguesProps & {
    readonly ended: readonly MyLeague[];
    readonly active: readonly MyLeague[];
    /** A league is still being played. */
    readonly playing: boolean;
  },
): JSX.Element {
  const { ended, active, playing, onOpen } = props;
  // Last season's gives its place to this season's leagues (issue #1617).
  const folded = (league: MyLeague): boolean =>
    renewed(league, active) ||
    // Yahoo gives every season's league a new number: an older one of the same name folds.
    (league.platform === "yahoo" && renewedIn(league, ended)) ||
    (league.lastSeason === true && active.length > 0);
  const open = playing ? [] : ended.filter((league) => !folded(league));
  return (
    <>
      {open.length > 0 && <OpenCards {...props} leagues={open} alone={active.length === 0} />}
      <Fold leagues={ended.filter((league) => !open.includes(league))} onOpen={onOpen} />
    </>
  );
}
