/**
 * The games he missed hurt in earlier seasons (issue #2718): one line until it is opened,
 * then a square a week for each season with the same said in words. It is what clubs
 * reported; it scores nothing and gives no advice.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { InjuryHistory, InjurySeason } from "../core/api.gen";
import { bareId } from "../core/player-id";
import { LOAD_TIMEOUT_MS, request, type LeagueFetch, type Platform } from "../league/load";

// Here, not with the sheet's styles: it comes with this script.
const CSS = `
.otv .otv-missed ul { margin: 0; padding: 0; list-style: none; }
.otv-missed li { padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); font-size: var(--ot-text-sm); line-height: 1.45; }
.otv-missed-weeks { display: flex; gap: 2px; margin: var(--ot-space-1) 0; }
.otv-missed i { flex: 1; max-width: 12px; aspect-ratio: 1; border: 1px solid var(--ot-muted); border-radius: 2px; }
.otv-missed i[data-week="P"] { background: var(--ot-line); }
.otv-missed i[data-week="H"] { border-color: var(--ot-text); background: var(--ot-text); }
.otv-missed i[data-week="O"], .otv-missed i[data-week="D"] { background: linear-gradient(135deg, transparent 42%, var(--ot-muted) 42% 58%, transparent 58%); }
.otv-missed i[data-week="B"] { border-color: transparent; background: linear-gradient(var(--ot-muted), var(--ot-muted)) center / 100% 1px no-repeat; }
.otv-missed i[data-week="-"] { border: 1px dotted var(--ot-line); }
.otv-missed-key { display: flex; flex-wrap: wrap; gap: var(--ot-space-1) var(--ot-space-3); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otv-missed-key span { display: inline-flex; align-items: center; gap: var(--ot-space-1); }
.otv-missed-key i { flex: none; width: 10px; }
.otv .otv-missed p:not(.otv-missed-key) { margin-top: var(--ot-space-2); color: var(--ot-muted); font-size: var(--ot-text-xs); }
`;

export interface HurtPlace {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly platform: Platform;
  /** `""`: no league; ids are then Sleeper's. */
  readonly leagueId: string;
}

export function historyPath(place: HurtPlace, playerId: string): string {
  const whose = place.leagueId !== "" && place.platform === "espn" ? "?platform=espn" : "";
  return `/api/v1/players/${encodeURIComponent(bareId(playerId))}/injury-history${whose}`;
}

/** `null` when nothing is known, or it couldn't be read: the view says nothing then. */
export async function loadHistory(
  place: HurtPlace,
  playerId: string,
): Promise<InjuryHistory | null> {
  if (place.platform === "yahoo") return null;
  const got = await request<{ readonly body: InjuryHistory | null }>(
    place.fetch,
    place.serverUrl,
    place.token,
    historyPath(place, playerId),
    async (answer) => {
      const body = answer.status === 200 ? ((await answer.json()) as InjuryHistory) : null;
      return { body: Array.isArray(body?.seasons) ? body : null };
    },
    LOAD_TIMEOUT_MS,
  );
  if ("kind" in got) return null;
  const { body } = got;
  return body !== null && (body.newPlayer || body.seasons.length > 0) ? body : null;
}

const COUNT = ["no", "one", "two", "three", "four", "five"];
const NEW = "No NFL seasons yet.";

/** The one line: how many of his games he missed hurt. */
export function historyLine(history: InjuryHistory): string {
  if (history.newPlayer) return NEW;
  const games = history.seasons.reduce((sum, season) => sum + season.games, 0);
  const hurt = history.seasons.reduce((sum, season) => sum + season.hurt, 0);
  const count = history.seasons.length;
  const span = `in ${COUNT[count] ?? count} ${count === 1 ? "season" : "seasons"}`;
  const missed = hurt === 0 ? "none" : hurt;
  return `Missed ${missed} of ${games} games hurt ${span}`;
}

/** A season in words. */
export function seasonWords(season: InjurySeason): string {
  const said = season.injuries.map(({ injury, firstWeek, lastWeek }) => {
    const name = injury === "Not named" ? "injury not named" : injury.toLowerCase();
    const weeks = firstWeek === lastWeek ? `week ${firstWeek}` : `weeks ${firstWeek}-${lastWeek}`;
    return `${name}, ${weeks}`;
  });
  const parts = season.hurt > 0 ? [`missed ${season.hurt} hurt (${said.join("; ")})`] : [];
  if (season.other > 0) parts.push(`missed ${season.other}, reason not known`);
  if (parts.length === 0) parts.push("missed none");
  return parts.join(". ");
}

const KEY = [
  ["P", "Played"],
  ["H", "Missed hurt"],
  ["O", "Didn't play, no injury reported"],
  ["B", "Bye"],
] as const;

function Season({ season }: { readonly season: InjurySeason }): JSX.Element {
  return (
    <li>
      <strong>{season.year}</strong>: {seasonWords(season)}
      <span class="otv-missed-weeks" aria-hidden="true">
        {season.weeks.split("").map((letter, week) => (
          <i key={week} data-week={letter} />
        ))}
      </span>
    </li>
  );
}

function Block({ history }: { readonly history: InjuryHistory }): JSX.Element {
  return (
    <details class="otv-past-box otv-missed">
      <summary>
        Injuries <small>{historyLine(history)}</small>
      </summary>
      <ul>
        {history.seasons.map((season) => (
          <Season key={season.year} season={season} />
        ))}
      </ul>
      <p class="otv-missed-key" aria-hidden="true">
        {KEY.map(([letter, words]) => (
          <span key={letter}>
            <i data-week={letter} />
            {words}
          </span>
        ))}
      </p>
      <p>
        Past injuries say little about next season. Only what clubs reported, from{" "}
        <a class="ots-asked" href="https://github.com/nflverse/nflverse-data">
          nflverse
        </a>{" "}
        (CC BY 4.0).
      </p>
    </details>
  );
}

function useHistories(place: HurtPlace, ids: readonly string[]): readonly (InjuryHistory | null)[] {
  const [got, setGot] = useState<{ key: string; list: (InjuryHistory | null)[] } | null>(null);
  const key = [place.platform, place.leagueId, ...ids].join(" ");
  useEffect(() => {
    let live = true;
    void Promise.all(ids.map((id) => loadHistory(place, id))).then((list) => {
      if (live) setGot({ key, list });
    });
    return () => {
      live = false;
    };
  }, [key]);
  return got?.key === key ? got.list : [];
}

/** In the player view. */
export function InjuryPast(props: {
  readonly at: HurtPlace;
  readonly playerId: string;
}): JSX.Element | null {
  const [history] = useHistories(props.at, [props.playerId]);
  // A rookie has none to tell of: his earlier seasons say it is his first.
  if (!history || history.newPlayer) return null;
  return (
    <>
      <style>{CSS}</style>
      <Block history={history} />
    </>
  );
}

/** Under a comparison: the same one line for each of the two. */
export function InjuryBoth(props: {
  readonly at: HurtPlace;
  readonly ids: readonly [string, string];
  readonly names: readonly [string, string];
}): JSX.Element | null {
  const found = useHistories(props.at, props.ids);
  if (!found.some(Boolean)) return null;
  return (
    <div class="otv-missed">
      <style>{CSS}</style>
      <h3>Earlier injuries</h3>
      <ul>
        {props.names.map((name, at) => {
          const history = found[at];
          return history ? (
            <li key={name}>
              <strong>{name}</strong>: {historyLine(history)}
            </li>
          ) : null;
        })}
      </ul>
      <p>Past injuries say little about next season.</p>
    </div>
  );
}
