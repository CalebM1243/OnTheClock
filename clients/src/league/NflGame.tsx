/**
 * One NFL game, over "NFL games" (issue #2198): the score, then both clubs player by player,
 * side by side on a computer and one at a time on a phone. Before kickoff, who is expected to
 * start. Yours and your opponent's carry the marks the list gives them. Read-only.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { BoxClubOut, BoxPlayerOut, NflBoxOut } from "../core/api.gen";
import { TapName } from "../player/Tap";
import { ClubLink } from "../site/ClubLink";
import { Icon } from "../site/Icon";
import { showDialog, useOverPage } from "../site/over-page";
import { ProblemRow } from "../site/Problem";
import { Freshness, useLiveRead } from "./keep-current";
import { Loading } from "./Loading";
import { loadNflBox, type LoadedBox } from "./nfl-load";
import type { Sides } from "./nfl-mine";
import { kickoffHeading, stateWords } from "./nfl-words";
import type { GameAsked } from "./game-wish";
import type { TabProps } from "./types";

const GROUPS: Readonly<Record<BoxClubOut["groups"][number]["key"], string>> = {
  passing: "Passing",
  rushing: "Running",
  receiving: "Receiving",
  kicking: "Kicking",
  defense: "Defense",
  others: "Others",
  starters: "Expected to start",
};

type Mark = "Yours" | "Theirs" | null;

/** By id where the league's ids match, else by name and club. */
export function markOf(sides: Sides, player: BoxPlayerOut, team: string): Mark {
  const same = (other: { playerId: string; name: string; team: string | null }): boolean =>
    (player.playerId !== "" && other.playerId === player.playerId) ||
    (other.team === team && other.name === player.name);
  if (sides.mine.some(same) || sides.bench.some(same)) return "Yours";
  return sides.theirs.some(same) ? "Theirs" : null;
}

function Row(props: {
  readonly player: BoxPlayerOut;
  readonly team: string;
  readonly sides: Sides;
}): JSX.Element {
  const { player, team } = props;
  const mark = markOf(props.sides, player, team);
  return (
    <tr data-mark={mark ?? undefined}>
      <th scope="row">
        <TapName player={{ ...player, team }} />{" "}
        {mark !== null && <b class="otl-box-mark">{mark}</b>}
        {player.line !== null && <small>{player.line}</small>}
      </th>
      <td>
        {player.points === null ? (
          <>
            <span aria-hidden="true">–</span>
            <span class="ot-sr">none</span>
          </>
        ) : (
          player.points.toFixed(1)
        )}
      </td>
    </tr>
  );
}

function Club(props: {
  readonly club: BoxClubOut;
  readonly sides: Sides;
  readonly shown: boolean;
}): JSX.Element {
  const { club } = props;
  return (
    <section class="otl-box-club" data-shown={props.shown} aria-label={club.team}>
      <h3>{club.team}</h3>
      {club.groups.length === 0 && <p class="otl-note">Nothing to show for {club.team} yet.</p>}
      {club.groups.map((group) => (
        <table key={group.key}>
          <caption>{GROUPS[group.key]}</caption>
          <thead>
            <tr>
              <th scope="col">Player</th>
              <th scope="col">Points</th>
            </tr>
          </thead>
          <tbody>
            {group.players.map((player) => (
              <Row
                key={`${player.playerId} ${player.name}`}
                player={player}
                team={club.team}
                sides={props.sides}
              />
            ))}
          </tbody>
        </table>
      ))}
    </section>
  );
}

const time = (at: string): string =>
  new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" }).format(Date.parse(at));

/** What the numbers are, in one line. */
export function noteOf(box: NflBoxOut): string {
  const scoring =
    box.scoring === "league" ? "in your league's scoring" : "with 1 point for each catch";
  if (box.kind === "expected") return `Sleeper's expected points, ${scoring}.`;
  const at = box.game.state === "on" && box.asOf !== null ? ` As of ${time(box.asOf)}.` : "";
  return `Points ${scoring}.${at}`;
}

function Score(props: { readonly box: NflBoxOut }): JSX.Element {
  const { game } = props.box;
  const before = game.state === "before";
  return (
    <p class="otl-box-score">
      <strong>
        <ClubLink code={game.away}>{game.away}</ClubLink> {game.awayScore ?? ""} at{" "}
        <ClubLink code={game.home}>{game.home}</ClubLink> {game.homeScore ?? ""}
      </strong>
      <span>{before ? kickoffHeading(game.kickoff) : stateWords(game, true)}</span>
    </p>
  );
}

function Clubs(props: { readonly box: NflBoxOut; readonly sides: Sides }): JSX.Element {
  const { box } = props;
  const [team, setTeam] = useState(box.game.away);
  if (box.kind === "none") {
    return <p class="ots-status">This game is {box.game.state}.</p>;
  }
  return (
    <>
      <p class="otl-note">{noteOf(box)}</p>
      {!box.read && <p class="ots-status">The players' numbers aren't available right now.</p>}
      <div class="otl-box-switch" role="group" aria-label="Club">
        {box.clubs.map((club) => (
          <button
            key={club.team}
            type="button"
            aria-pressed={team === club.team}
            onClick={() => setTeam(club.team)}
          >
            {club.team}
          </button>
        ))}
      </div>
      <div class="otl-box-clubs">
        {box.clubs.map((club) => (
          <Club key={club.team} club={club} sides={props.sides} shown={team === club.team} />
        ))}
      </div>
    </>
  );
}

/** How long until the numbers are asked for again: half a minute while the game is on. */
function pace(shown: LoadedBox): number | null {
  if (shown.kind !== "ok") return null;
  const { state } = shown.box.game;
  if (state === "on") return 30_000;
  return state === "before" ? 300_000 : null;
}

function Body(
  props: TabProps & {
    readonly game: GameAsked;
    readonly leagueId: string;
    readonly sides: Sides;
    readonly onStep: (home: string) => void;
  },
): JSX.Element {
  const { fetch, serverUrl, token, platform, leagueId, game, now } = props;
  const league = leagueId === "" || platform === "yahoo" ? null : { platform, id: leagueId };
  const read = useLiveRead<LoadedBox>({
    key: [serverUrl, token, game.week, game.home, league?.id ?? ""].join("\u0000"),
    read: () => loadNflBox(fetch, serverUrl, token, game, league),
    now,
    pace,
  });
  const answer = read.loaded;
  if (answer === null) return <Loading>Reading the game…</Loading>;
  if (answer.kind !== "ok") {
    const message = "message" in answer ? answer.message : undefined;
    return <ProblemRow part="NFL games" message={message} onRetry={read.refresh} />;
  }
  const { box } = answer;
  // The week has moved on: only "your" players of this week are marked.
  return (
    <>
      <Freshness read={read} what="newer numbers" />
      <Score box={box} />
      <Clubs box={box} sides={props.sides} />
      <p class="otl-box-step">
        {box.previous !== null && (
          <button type="button" onClick={() => props.onStep(box.previous ?? "")}>
            ← Previous game
          </button>
        )}
        {box.following !== null && (
          <button type="button" onClick={() => props.onStep(box.following ?? "")}>
            Next game →
          </button>
        )}
      </p>
    </>
  );
}

export function NflGameSheet(
  props: TabProps & {
    readonly game: GameAsked;
    readonly leagueId: string;
    readonly sides: Sides;
    readonly from: HTMLElement | null;
    readonly onStep: (home: string) => void;
    readonly onClose: () => void;
  },
): JSX.Element {
  const { box, close } = useOverPage({
    tabHistory: props.tabHistory,
    from: props.from,
    onClose: props.onClose,
    show: (dialog) => {
      showDialog(dialog);
      dialog?.focus({ preventScroll: true });
    },
  });
  return (
    <dialog
      ref={box}
      class="otl-box"
      tabIndex={-1}
      aria-labelledby="otl-box-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === box.current) close(); // the page around it
      }}
    >
      <div class="otl-box-head">
        <h2 id="otl-box-title">Week {props.game.week}</h2>
        <button type="button" class="otl-box-close" aria-label="Close" onClick={() => close()}>
          <Icon name="x" />
        </button>
      </div>
      <div class="otl-box-body">
        <Body key={`${props.game.week} ${props.game.home}`} {...props} />
      </div>
    </dialog>
  );
}
