/** A team holding more players than its league allows (Sleeper): nothing else on the page
 * can be done until one is dropped, so this stands above it, on This week, Lineup and
 * Waivers. The server says how many and names who; the words are here. */
import type { JSX } from "preact";
import { Tap } from "../player/Tap";

import type { OverPlayerOut, OverRosterOut } from "../core/api.gen";
import { PlayerMeta } from "../ui/PlayerMeta";
import { GoLink, type Go } from "./GoLink";

export const tooMany = (count: number): string =>
  `You have ${count} player${count === 1 ? "" : "s"} too many.`;

function locked(over: OverRosterOut): string {
  const what = over.pickupsOnly ? "pickups" : "lineup and pickups";
  const until = over.count === 1 ? "one" : String(over.count);
  return `Sleeper locks your ${what} until you drop ${until}.`;
}

function Row(props: { readonly say: string; readonly player: OverPlayerOut }): JSX.Element {
  const { say, player } = props;
  return (
    <li class="otl-over-row ot-taps">
      <Tap player={player} />
      <span class="otl-over-words">
        <strong>{say}</strong>
        <PlayerMeta player={player} />
      </span>
    </li>
  );
}

/** Each name with what to do with him: the drops first, then who may move instead. */
function rows(over: OverRosterOut): readonly (readonly [string, string, OverPlayerOut])[] {
  const lists = [
    ["drop", (name: string) => `Drop ${name}`, over.drop],
    ["ir", (name: string) => `Or move ${name} to injured reserve`, over.ir],
    ["taxi", (name: string) => `Or move ${name} to your taxi squad`, over.taxi],
  ] as const;
  return lists.flatMap(([key, say, players]) =>
    players.map((p) => [`${key}-${p.playerId}`, say(p.name), p] as const),
  );
}

export function OverRosterCard(props: {
  readonly over: OverRosterOut | null | undefined;
  /** For the button to the league on its site. */
  readonly go: Go | undefined;
}): JSX.Element | null {
  const { over } = props;
  if (!over) return null;
  return (
    <section class="ots-card otl-over" aria-labelledby="otl-over-title">
      <h2 id="otl-over-title">{tooMany(over.count)}</h2>
      <p>{locked(over)}</p>
      <ul class="otl-over-list">
        {rows(over).map(([key, say, player]) => (
          <Row key={key} say={say} player={player} />
        ))}
      </ul>
      <GoLink go={props.go} />
    </section>
  );
}

/** Over what waits until the drop is made. */
export const AFTER = "After that";

/** The button to the site for what stands under the card: none, since the card has it. */
export const goUnder = (
  over: OverRosterOut | null | undefined,
  go: Go | undefined,
): { readonly go?: Go } => (over || !go ? {} : { go });

/** A tab under the card, with "After that" over what it lists (where no card of the tab
 * says so itself); the tab as it was when
 * the team is within the limit. */
export function AfterDrop(props: {
  readonly over: OverRosterOut | null | undefined;
  readonly go: Go | undefined;
  /** The tab lists something to do, and needs the heading. */
  readonly more: boolean;
  readonly children: JSX.Element;
}): JSX.Element {
  if (!props.over) return props.children;
  return (
    <div class="otl-overpage">
      <OverRosterCard over={props.over} go={props.go} />
      {props.more && <h2 class="otl-after">{AFTER}</h2>}
      {props.children}
    </div>
  );
}
