/** "Still on: the NFL playoffs" (#3175), on a finished league's page until the Super Bowl is
 * over: the round's games as the bracket page reads them, and the way to it and to the pool. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { PlayoffGameOut } from "../core/api.gen";
import { loadBracket, type LoadedBracket } from "../nflplayoffs/load";
import { askAgainIn, QUIET_MS } from "../nflplayoffs/words";
import { ClubLink } from "../site/ClubLink";
import { logoUrl } from "../ui/PlayerPic";
import { useLiveRead } from "./keep-current";
import {
  beforeField,
  gamesDue,
  gameState,
  isStillOn,
  lastSunday,
  roundNow,
  undecided,
} from "./still-on";
import type { TabProps } from "./types";

type Props = Pick<TabProps, "fetch" | "serverUrl" | "token" | "now">;

function Club(props: { readonly game: PlayoffGameOut; readonly side: "away" | "home" }) {
  const { game, side } = props;
  const [failed, setFailed] = useState(false);
  const team = game[side];
  const score = side === "away" ? game.awayScore : game.homeScore;
  const logo = logoUrl(team);
  return (
    <span
      class="otl-still-club"
      data-lost={(game.winner !== null && game.winner !== team) || undefined}
    >
      <ClubLink code={team}>
        {logo === "" || failed ? (
          <span class="otl-still-nologo" aria-hidden="true" />
        ) : (
          <img
            {...{ alt: "", loading: "lazy", decoding: "async", referrerPolicy: "no-referrer" }}
            {...{ width: 24, height: 24, src: logo }}
            onError={() => setFailed(true)}
          />
        )}
        <strong>{team}</strong>
      </ClubLink>
      {game.winner === team && <span class="otl-sr"> won</span>}
      {score !== null && <b>{score}</b>}
    </span>
  );
}

function Games({ loaded, now }: { loaded: LoadedBracket; now: number }): JSX.Element {
  if (loaded.kind !== "ok") return <p>The games couldn't be read just now.</p>;
  const round = roundNow(loaded.playoffs);
  if (round === null) return <p>{beforeField(now)}</p>;
  return (
    <>
      <h3>{round.name}</h3>
      <ul>
        {round.games.map((game) => (
          <li key={`${game.away}-${game.home}`}>
            <Club game={game} side="away" /> <span class="otl-still-at">at</span>{" "}
            <Club game={game} side="home" />{" "}
            <span class="otl-still-state">{gameState(game, now)}</span>
          </li>
        ))}
      </ul>
      {round.toBeDecided > 0 && <p>{undecided(round.toBeDecided)}</p>}
    </>
  );
}

function Card(props: Props): JSX.Element | null {
  const { fetch, serverUrl, token } = props;
  const now = props.now();
  // Until the last Sunday there is nothing to ask: the card says when there will be.
  const early = now < lastSunday(now);
  const read = useLiveRead<LoadedBracket>({
    key: early ? null : [serverUrl, token, "nfl-playoffs"].join("\u0000"),
    read: () => loadBracket(fetch, serverUrl, token),
    now: props.now,
    pace: (shown) => (shown.kind === "ok" ? askAgainIn(shown.playoffs, props.now()) : QUIET_MS),
  });
  const { loaded } = read;
  if (loaded?.kind === "ok" && loaded.playoffs.status === "over") return null;
  // Until the clubs are known both pages are empty (issue #3217). A read that failed says
  // nothing of that: they stay.
  const empty = early || (loaded?.kind === "ok" && roundNow(loaded.playoffs) === null);
  return (
    <section class="ots-card otl-still" aria-labelledby="otl-still-title">
      <h2 id="otl-still-title">Still on: the NFL playoffs</h2>
      {early ? (
        <p>{beforeField(now)}</p>
      ) : loaded === null ? (
        <p class="otl-still-wait" style={{ "--games": gamesDue(now) }} role="status">
          Reading the games…
        </p>
      ) : (
        <Games loaded={loaded} now={now} />
      )}
      {!empty && (
        <div class="otl-gap-links">
          <a class="ot-btn" href="/app/nfl-playoffs/">
            Playoff bracket
          </a>
          <a class="ot-btn" href="/app/playoff-pool/">
            Playoff pool
          </a>
        </div>
      )}
    </section>
  );
}

export function StillOn(props: Props): JSX.Element | null {
  return isStillOn(props.now()) ? <Card {...props} /> : null;
}
