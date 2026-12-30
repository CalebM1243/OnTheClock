/**
 * The question a league that keeps players has in winter (#3196), under how its season ended:
 * whom to keep in a keeper league, what the roster is worth in a dynasty one. Nothing is
 * worked out here: the Keepers page's last answer and the roster page's own read are shown.
 * A league whose kind isn't known gets neither.
 */
import type { JSX } from "preact";

import type { DynastyRosterOut } from "../core/api.gen";
import { mineFor, type KeeperPick } from "../site/keepers-mine";
import { espnKindKey, isDynasty, keepsPlayers } from "../site/league-kind";
import { place, useDynastyRoster } from "./DynastyRoster";
import { meta } from "./more-meta";
import { PicturesFrom } from "./pics";
import { Half, PlayerRow } from "./PlayerRow";
import { Figure } from "./TeamRow";
import type { TabProps } from "./types";

type Props = TabProps & { readonly leagueId: string | null };

/** Players named on the dynasty card. */
const BEST = 3;

/** "A", "A and B", "A, B and C". */
function listed(picks: readonly KeeperPick[]): string {
  const names = picks.map((pick) => pick.name);
  const last = names.pop() ?? "";
  return names.length === 0 ? last : `${names.join(", ")} and ${last}`;
}

function WhoToKeep(props: { readonly league: string }): JSX.Element {
  const picks = mineFor(props.league);
  const known = picks.length > 0;
  return (
    <section class="ots-card otl-winter" aria-labelledby="otl-winter-title">
      <h2 id="otl-winter-title">Who to keep</h2>
      <p>
        {known
          ? `Your last answer from Keepers: ${listed(picks)}.`
          : "See which of your players are worth keeping next season."}
      </p>
      <div class="otl-gap-links">
        <a class="ot-btn" href="/app/keepers/#fill">
          {known ? "Look again" : "Choose my keepers"}
        </a>
      </div>
    </section>
  );
}

const TITLE = "Your dynasty roster";

function Worth(props: {
  readonly roster: DynastyRosterOut;
  readonly onAll: (() => void) | null;
}): JSX.Element {
  const { roster, onAll } = props;
  const best = roster.players
    .filter((player) => player.value !== null)
    .sort((a, b) => (b.value ?? 0) - (a.value ?? 0))
    .slice(0, BEST);
  return (
    <section class="ots-card otl-winter otl-winter-worth" aria-labelledby="otl-winter-title">
      <h2 id="otl-winter-title">{TITLE}</h2>
      <p class="otl-winter-sum">
        <Figure under="total value">{roster.total.toLocaleString("en-US")}</Figure>{" "}
        <Figure under={`of ${roster.teams} teams`}>{place(roster.rank)}</Figure>
      </p>
      <PicturesFrom platform="sleeper">
        <ul>
          {best.map((player) => {
            const name = player.name ?? "Unknown player";
            return (
              <li class="otl-advice otl-row" key={player.playerId}>
                <PlayerRow
                  first={
                    <Half player={{ ...player, name, team: player.team ?? "FA" }} text={name} />
                  }
                  points={(player.value ?? 0).toFixed(0)}
                />
              </li>
            );
          })}
        </ul>
      </PicturesFrom>
      <div class="otl-gap-links">
        {onAll !== null && (
          <button type="button" class="ot-btn" onClick={onAll}>
            See the whole roster
          </button>
        )}
        <a class="ot-btn" href="/app/dynasty/">
          Dynasty values
        </a>
      </div>
    </section>
  );
}

/** The card's place while its answer is on the way, so nothing under it moves. */
function Waiting(): JSX.Element {
  return (
    <section class="ots-card otl-winter otl-winter-worth" aria-labelledby="otl-winter-title">
      <h2 id="otl-winter-title">{TITLE}</h2>
      <p role="status">Adding up your roster…</p>
    </section>
  );
}

function Dynasty(props: Props): JSX.Element | null {
  const { onOpenTab } = props;
  const { read } = useDynastyRoster(props);
  if (read === undefined) return <Waiting />;
  // Nothing to show, or a failed read: the page is as in any other league.
  if (read.kind !== "ok") return null;
  const all = onOpenTab === undefined ? null : (): void => onOpenTab(meta("roster").id);
  return <Worth roster={read.roster} onAll={all} />;
}

/** `wait`: how the season ended is still being read, which goes first. */
export function WinterCard(props: Props & { readonly wait: boolean }): JSX.Element | null {
  const { storage, platform, leagueId, wait } = props;
  if (leagueId === null || platform === "yahoo") return null;
  if (platform === "sleeper" && isDynasty(storage, leagueId)) {
    return wait ? <Waiting /> : <Dynasty {...props} />;
  }
  if (!keepsPlayers(storage, platform === "espn" ? espnKindKey(leagueId) : leagueId)) return null;
  return <WhoToKeep league={`${platform}:${leagueId}`} />;
}
