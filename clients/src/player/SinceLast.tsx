/**
 * "Since last season" (#3121): what is different about him, in at most five lines, each with
 * the page it comes from, from the end of a season to week 1. The server picks them; this
 * only says them. Facts, never advice.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { SinceLastSeason, SinceLine } from "../core/api.gen";
import { LOAD_TIMEOUT_MS, request } from "../league/load";
import { loadSetup } from "../site/league-setup";
import { clubOf } from "../teams/clubs";
import { loadSeasons, type PastPlace } from "./EarlierSeasons";
import { keepSince } from "./since-season";

// Here, not with the sheet's styles: it comes with this script.
const CSS = `
.otv .otv-since h3 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; }
.otv .otv-since ul { margin: var(--ot-space-1) 0 0; padding: 0; list-style: none; }
.otv-since li { padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); font-size: var(--ot-text-base); line-height: 1.45; }
.otv .otv-since p { color: var(--ot-muted); font-size: var(--ot-text-xs); }
`;

const PAGE = {
  stats: { href: "/app/player-stats/", name: "Player stats" },
  board: { href: "/app/board/", name: "Board" },
  ages: { href: "/app/ages/", name: "Ages" },
  rookies: { href: "/app/rookies/", name: "Rookies" },
  injuries: { href: "/app/how-long-out/", name: "How long out" },
} as const;

const club = (code: string | null | undefined): string =>
  (code && clubOf(code)?.name) || (code ?? "");

function teamPage(code: string | null): { href: string; name: string } | null {
  return code === null || clubOf(code) === null
    ? null
    : { href: `/app/teams/#team/${clubOf(code)?.code}`, name: `${club(code)} page` };
}

const UNIT = { targets: "targets", carries: "carries", throws: "passes" } as const;
const unit = (what: SinceLine["what"]): string => (what ? UNIT[what] : "");

interface Said {
  readonly words: string;
  readonly link: { readonly href: string; readonly name: string } | null;
}

type Say = (line: SinceLine) => Said;

const SAY: Readonly<Record<SinceLine["kind"], Say>> = {
  last_season: (l) => ({
    words: `${l.position}${l.rank} in ${l.games} ${l.games === 1 ? "game" : "games"}, ${l.perGame} points a game`,
    link: PAGE.stats,
  }),
  rookie: (l) => ({
    words: `Picked in round ${l.round}, pick ${l.pick}, by the ${club(l.team)}, from ${l.college}`,
    link: PAGE.rookies,
  }),
  no_club: (l) => ({
    words: l.beforeTeam ? `No club now, was with the ${club(l.beforeTeam)}` : "No club now",
    link: teamPage(l.beforeTeam),
  }),
  new_club: (l) => ({
    words: `New club: ${club(l.team)}, was with the ${club(l.beforeTeam)}`,
    link: teamPage(l.team),
  }),
  new_quarterback: (l) => ({
    words: `${l.name}, who threw most for the ${club(l.team)} last season, has left`,
    link: teamPage(l.team),
  }),
  ending: (l) => ({
    words: `${l.now} ${unit(l.what)} a game in his last ${l.games} games, ${l.before} before`,
    link: PAGE.stats,
  }),
  average_pick: (l) => ({
    words: `Average pick ${l.now}, was ${l.before} ${l.days} days ago`,
    link: PAGE.board,
  }),
  work_left: (l) => ({
    words: `${Math.round((l.share ?? 0) * 100)}% of the ${club(l.team)}' ${unit(l.what)} went with players who left`,
    link: teamPage(l.team),
  }),
  added: (l) => ({
    words: `The ${club(l.team)} added ${l.name}, a ${l.position}, in round ${l.round}`,
    link: PAGE.rookies,
  }),
  missed: (l) => ({
    words: `Missed ${l.games} games hurt${l.injury ? `, ${l.injury.toLowerCase()}` : ""}`,
    link: PAGE.injuries,
  }),
  age: (l) => ({ words: `${l.age} when the season starts`, link: PAGE.ages }),
};

async function ask(at: PastPlace, playerId: string): Promise<SinceLastSeason | null> {
  // Only read: nothing is saved from here.
  const store = { getItem: (key: string) => at.storage.getItem(key), setItem: () => undefined };
  const { scoring, passTd, tePremium } = loadSetup(store);
  const whose = at.leagueId !== "" && at.platform === "espn" ? "platform=espn&" : "";
  const path = `/api/v1/players/${encodeURIComponent(playerId)}/since-last-season?${whose}scoring=${scoring}&passTd=${passTd}&tePremium=${tePremium}`;
  const got = await request<{ readonly body: SinceLastSeason | null }>(
    at.fetch,
    at.serverUrl,
    at.token,
    path,
    async (answer) => {
      const body = answer.status === 200 ? ((await answer.json()) as SinceLastSeason) : null;
      return { body: Array.isArray(body?.lines) ? body : null };
    },
    LOAD_TIMEOUT_MS,
  );
  return "kind" in got ? null : got.body;
}

/** In a league, last season is said as "Earlier seasons" says it, in the league's own
 * scoring, so the two places never differ. */
async function inLeagueWords(
  at: PastPlace,
  playerId: string,
  held: SinceLastSeason,
): Promise<SinceLastSeason> {
  const at0 = held.lines[0];
  if (at.leagueId === "" || at0?.kind !== "last_season") return held;
  const past = await loadSeasons(at, playerId);
  const year = "problem" in past ? undefined : past.seasons.find((s) => s.year === held.season);
  // Unread: the line is left out, never said in other scoring.
  if (year === undefined) return { ...held, lines: held.lines.slice(1) };
  const { rank, games, perGame } = year;
  return { ...held, lines: [{ ...at0, rank, games, perGame }, ...held.lines.slice(1)] };
}

export async function loadSince(at: PastPlace, playerId: string): Promise<SinceLastSeason | null> {
  const held = await ask(at, playerId);
  return held === null ? null : inLeagueWords(at, playerId, held);
}

export function SinceLast(props: {
  readonly at: PastPlace;
  readonly playerId: string;
}): JSX.Element | null {
  const [held, setHeld] = useState<SinceLastSeason | null>(null);
  useEffect(() => {
    let live = true;
    setHeld(null);
    // It adds to the view: without it, the rest is all there.
    void loadSince(props.at, props.playerId).then(
      (got) => {
        if (got !== null && props.at.leagueId === "") {
          const words = got.lines.map((line) => SAY[line.kind](line).words);
          keepSince(props.playerId, words);
        }
        if (live) setHeld(got);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [props.playerId, props.at.leagueId, props.at.platform]);
  if (held === null || held.lines.length === 0) return null;
  return (
    <section class="otv-since" aria-label="Since last season">
      <style>{CSS}</style>
      <h3>Since last season</h3>
      <ul>
        {held.lines.map((line) => {
          const { words, link } = SAY[line.kind](line);
          return (
            <li key={line.kind}>
              {words}{" "}
              {link !== null && (
                <a class="ots-asked" href={link.href}>
                  {link.name}
                </a>
              )}
            </li>
          );
        })}
      </ul>
      <p>Numbers from {held.season}.</p>
    </section>
  );
}
