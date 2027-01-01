/**
 * The all-league team (#2312): the best starter at every spot of your league's lineup this
 * regular season, each with the team that started him, then a second team from the rest.
 */
import type { JSX } from "preact";

import type { AllLeagueOut, AllPlayerOut, TransactionCard } from "../core/api.gen";
import { Tap, TapName } from "../player/Tap";
import { Empty } from "../site/Empty";
import { TeamDisc } from "../site/TeamDisc";
import { CopyText } from "./CopyText";
import { markMine, teamLabel, type TeamNames } from "./names";
import { SlotName, shortSlot } from "./slot-name";

/** Weeks of the season before a season's best means something. */
export const ENOUGH_WEEKS = 4;

const shown = (p: AllPlayerOut) => ({
  playerId: p.playerId,
  name: p.name,
  position: p.position,
  team: p.team,
});

const started = (weeks: number): string => `${weeks} ${weeks === 1 ? "start" : "starts"}`;

function Row(props: {
  readonly player: AllPlayerOut;
  readonly names: TeamNames;
  readonly mine: number | null | undefined;
  readonly kicker: JSX.Element | string;
  readonly under: string;
}): JSX.Element {
  const { player, names, mine } = props;
  const team = teamLabel(names, player.fantasyTeam);
  return (
    // ot-taps: without it each picture's button covers the whole page.
    <li class="ot-taps" data-mine={player.fantasyTeam === mine ? "" : undefined}>
      <span class="otl-avatar">
        <Tap player={shown(player)} />
      </span>
      <span class="otl-team-words">
        <span class="otl-kicker">{props.kicker}</span>
        <strong class="otl-team-name">
          <TapName player={shown(player)}>{player.name}</TapName>
        </strong>
        <span class="otl-team-sub ota-by">
          <TeamDisc team={player.fantasyTeam} name={team} size="s" />
          {team}
        </span>
      </span>
      <span class="ota-figure">
        <strong>{player.points.toFixed(1)}</strong>
        <span class="otl-team-sub">{props.under}</span>
      </span>
    </li>
  );
}

function Lineup(props: {
  readonly title: string;
  readonly players: readonly AllPlayerOut[];
  readonly names: TeamNames;
  readonly mine: number | null | undefined;
  readonly second?: boolean;
}): JSX.Element | null {
  if (props.players.length === 0) return null;
  return (
    <section>
      <h3>{props.title}</h3>
      <ul class={props.second === true ? "otl-teams ota-second" : "otl-teams"}>
        {props.players.map((p) => (
          <Row
            key={`${p.fantasyTeam}-${p.playerId}`}
            player={p}
            names={props.names}
            mine={props.mine}
            kicker={<SlotName slot={p.slot ?? ""} />}
            under={started(p.weeks)}
          />
        ))}
      </ul>
    </section>
  );
}

/** The two teams as lines for a group chat. */
export function allLeagueText(found: AllLeagueOut, names: TeamNames): string {
  const lines = (title: string, players: readonly AllPlayerOut[]): string[] =>
    players.length === 0
      ? []
      : [
          title,
          ...players.map(
            (p) =>
              `${shortSlot(p.slot ?? "")} ${p.name} (${teamLabel(names, p.fantasyTeam)}) ${p.points.toFixed(1)}`,
          ),
        ];
  const soFar = found.over ? "" : " so far";
  return [
    ...lines(`All-league team${soFar}, regular season`, found.first),
    ...lines("Second team", found.second),
  ].join("\n");
}

function Also(props: {
  readonly found: AllLeagueOut;
  readonly names: TeamNames;
  readonly mine: number | null | undefined;
  readonly bestBall: boolean;
}): JSX.Element | null {
  const { pickup, benched } = props.found;
  if (pickup === null && benched === null) return null;
  return (
    <section>
      <h3>Also worth a mention</h3>
      <ul class="otl-teams">
        {pickup !== null && (
          <Row {...props} player={pickup} kicker="Best pickup" under={started(pickup.weeks)} />
        )}
        {benched !== null && (
          <Row
            {...props}
            player={benched}
            // In best ball nobody sits a player: his week just didn't make the lineup.
            kicker={props.bestBall ? "Best not counted" : "Best left on a bench"}
            under={`${benched.weeks} ${benched.weeks === 1 ? "week" : "weeks"} ${props.bestBall ? "not counted" : "sat"}`}
          />
        )}
      </ul>
    </section>
  );
}

/** "You have 3 of 9 on the first team." */
function yours(found: AllLeagueOut, mine: number | null | undefined): string | null {
  if (mine === null || mine === undefined) return null;
  const count = found.first.filter((p) => p.fantasyTeam === mine).length;
  return `You have ${count} of ${found.first.length} on the first team.`;
}

export function AllLeague({ card }: { readonly card: TransactionCard }): JSX.Element {
  const found = card.allLeague ?? null;
  if (found === null || found.weeks < ENOUGH_WEEKS || found.first.length === 0) {
    return (
      <Empty
        heading="Too early for an all-league team"
        action={{ label: "See this week", href: "#week" }}
      >
        It's named once {ENOUGH_WEEKS} weeks have been played.
      </Empty>
    );
  }
  const names = markMine(card.teamNames, card.mine);
  const count = yours(found, card.mine);
  const bestBall = card.regret?.bestBall === true;
  return (
    <div class="otl-page ota">
      <div class="otl-headline">
        <h2 data-page-heading>{found.over ? "Regular season" : "So far this season"}</h2>
        <CopyText
          label="Copy as text"
          name="The all-league team as text"
          text={allLeagueText(found, card.teamNames)}
        />
      </div>
      {count !== null && <p>{count}</p>}
      <div class="ota-pair">
        <Lineup title="First team" players={found.first} names={names} mine={card.mine} />
        <Lineup title="Second team" players={found.second} names={names} mine={card.mine} second />
      </div>
      <Also found={found} names={names} mine={card.mine} bestBall={bestBall} />
      <p class="otl-note">
        {bestBall
          ? "Regular season only. A player counts for the team whose best lineup he made, with the points of those weeks."
          : "Regular season only. A player counts for the team that started him, with the points of those weeks. Points left on a bench count for no team."}
      </p>
    </div>
  );
}
