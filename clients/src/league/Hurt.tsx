/**
 * "Who is hurt" (issue #2078): everyone on a team of the league with an injury status, and
 * the free players good enough to matter, the person's own first. Under More. It only says
 * what the league's site says; no chance that anybody plays.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { HurtOut, HurtPlayerOut } from "../core/api.gen";
import { chosenLeague } from "./load";
import { Tap } from "../player/Tap";
import { CREDIT, dayWord, daysIn, MARKS } from "../core/practice-marks";
import { Problem } from "../site/Problem";
import { HURT_CSS } from "./hurt.styles";
import { loadHurt, type LoadedHurt } from "./hurt-load";
import { ageWords, handcuffWords, NOBODY, outStarter, tagOf, whenWords } from "./hurt-words";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { PicturesFrom } from "./pics";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";

const POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"];

function Practiced(props: { readonly player: HurtPlayerOut }): JSX.Element | null {
  const days = daysIn(props.player.practice);
  if (days.length === 0) return null;
  return (
    <small>
      Practice:{" "}
      {days.map(({ day, mark }, i) => (
        <span key={day}>
          {i > 0 ? ", " : ""}
          {dayWord(day)} <span aria-hidden="true">{MARKS[mark][0]} </span>
          {MARKS[mark][1]}
        </span>
      ))}
    </small>
  );
}

function Row(props: { readonly player: HurtPlayerOut; readonly now: number }): JSX.Element {
  const { player } = props;
  const facts = [player.team, player.position, player.bodyPart].filter(Boolean).join(" · ");
  const more = [player.owner, whenWords(player, props.now), handcuffWords(player)]
    .filter(Boolean)
    .join(" · ");
  return (
    <li class="ot-taps">
      <Tap player={player} />
      <span>
        <strong>{player.name}</strong>
        <span class="otl-tag">{tagOf(player)}</span>
        <small>{facts}</small>
        {more !== "" && <small>{more}</small>}
        <Practiced player={player} />
      </span>
    </li>
  );
}

function Groups(props: {
  readonly found: HurtOut;
  readonly players: readonly HurtPlayerOut[];
  readonly now: number;
}): JSX.Element {
  const { opponent } = props.found;
  const titles = [
    ["mine", "On your team"],
    ["opponent", opponent === null ? "Your opponent" : `This week's opponent: ${opponent}`],
    ["others", "On other teams"],
    ["free", "Free"],
  ] as const;
  return (
    <>
      {titles.map(([group, title]) => {
        const rows = props.players.filter((p) => p.group === group);
        if (rows.length === 0) return null;
        return (
          <div key={group}>
            <h2>{title}</h2>
            <ul>
              {rows.map((player) => (
                <Row key={player.playerId} player={player} now={props.now} />
              ))}
            </ul>
          </div>
        );
      })}
    </>
  );
}

export function HurtView(props: {
  readonly found: HurtOut;
  readonly now: number;
  readonly onLineup?: (() => void) | undefined;
}): JSX.Element {
  const { found, now, onLineup } = props;
  const [chosen, setChosen] = useState("All");
  const there = POSITIONS.filter((pos) => found.players.some((p) => p.position === pos));
  const shown = found.players.filter((p) => chosen === "All" || p.position === chosen);
  const out = found.players.filter(outStarter).length;
  return (
    <section class="ots-card otl-hurt" aria-label="Who is hurt" data-page-heading>
      {/* The page's own title, right above, is the one heading with these words. */}
      <p class="otl-note">{ageWords(found, now)}</p>
      {out > 0 && onLineup !== undefined && (
        <p>
          {out === 1 ? "A starter of yours is" : `${String(out)} of your starters are`} hurt and
          unlikely to play.{" "}
          <button type="button" class="ot-btn" onClick={onLineup}>
            Go to Lineup
          </button>
        </p>
      )}
      {there.length > 1 && (
        <div class="ot-seg" role="group" aria-label="Position">
          {["All", ...there].map((pos) => (
            <button
              key={pos}
              type="button"
              aria-pressed={pos === chosen}
              onClick={() => setChosen(pos)}
            >
              {pos}
            </button>
          ))}
        </div>
      )}
      {found.players.length === 0 ? (
        <p>{NOBODY}</p>
      ) : (
        <Groups found={found} players={shown} now={now} />
      )}
      {shown.some((p) => daysIn(p.practice).length > 0) && <p class="otl-note">{CREDIT}</p>}
      <p class="otl-note">
        <a href="/app/injuries/">Practice report: who practiced on which day, around the NFL</a>
      </p>
    </section>
  );
}

function Hurt(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, storage, onOpenTab } = props;
  const username = chosenLeague(storage, platform)?.username ?? null;
  const [loaded, setLoaded] = useState<LoadedHurt | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadHurt(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  const again = (): void => setAttempt((n) => n + 1);
  if (loaded === null) return <Loading shape="rows">Checking who is hurt…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") {
    return (
      <Stale message={loaded.message} leagueId={leagueId} over={loaded.over} onAgain={again} />
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="who is hurt" message={loaded.message} onRetry={again} />;
  }
  return (
    <HurtView
      found={loaded.found}
      now={(props.now ?? Date.now)()}
      onLineup={onOpenTab === undefined ? undefined : () => onOpenTab("lineup")}
    />
  );
}

function HurtPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return <NoLeague {...props} leagueId={leagueId} />;
  }
  return (
    <PicturesFrom platform={props.platform}>
      <Hurt {...props} leagueId={leagueId} />
    </PicturesFrom>
  );
}

export const hurtTab: LeagueTab = {
  ...meta("hurt"),
  panel: (props) => <HurtPanel {...props} />,
  css: HURT_CSS,
};
