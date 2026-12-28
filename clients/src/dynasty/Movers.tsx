/** Who gained and lost most: ten up, ten down, each with his line one tap away. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { DynastyTradeValues, DynastyValuedPlayer } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { PlayerCell, PlayerPic } from "../ui/PlayerPic";
import { tappedDynasty } from "./facts";
import { LEAST_PLACES, Move } from "./Move";
import { dayText, type Server, ValueLine } from "./ValueLine";

export const EACH_WAY = 10;
const WEEK = 7;

/** The biggest movers one way, by value gained or lost (then places). */
export function movers(
  players: readonly DynastyValuedPlayer[],
  way: 1 | -1,
): DynastyValuedPlayer[] {
  const of = (p: DynastyValuedPlayer): [number, number] => [
    way * (p.change?.value ?? 0),
    way * (p.change?.places ?? 0),
  ];
  return players
    .filter((p) => way * (p.change?.places ?? 0) >= LEAST_PLACES)
    .sort((a, b) => of(b)[0] - of(a)[0] || of(b)[1] - of(a)[1])
    .slice(0, EACH_WAY);
}

/** What the view says until a week of days is kept. */
export function countingText(since: string | undefined): string {
  if (since === undefined) return "We aren't counting moves yet.";
  const first = new Date(`${since}T00:00:00Z`);
  first.setUTCDate(first.getUTCDate() + WEEK);
  return `We started counting on ${dayText(since)}. The first moves show on ${dayText(
    first.toISOString().slice(0, 10),
  )}.`;
}

export function Movers(props: {
  readonly values: DynastyTradeValues;
  readonly server: Server;
}): JSX.Element {
  const { values } = props;
  if (values.changeDays === undefined) {
    return (
      <section class="ots-card" aria-labelledby="otdy-movers">
        <h2 id="otdy-movers">Movers</h2>
        <p class="ots-meaning">{countingText(values.countingSince)}</p>
      </section>
    );
  }
  return (
    <div class="otdy-movers">
      <List way={1} title="Rising" sign="▲ " empty="Nobody moved up much." {...props} />
      <List way={-1} title="Falling" sign="▼ " empty="Nobody moved down much." {...props} />
    </div>
  );
}

function List(props: {
  readonly values: DynastyTradeValues;
  readonly server: Server;
  readonly way: 1 | -1;
  readonly title: string;
  readonly sign: string;
  readonly empty: string;
}): JSX.Element {
  const id = `otdy-${props.title.toLowerCase()}`;
  const shown = movers(props.values.players, props.way);
  return (
    <section class="ots-card" aria-labelledby={id}>
      <h2 id={id}>
        <span aria-hidden="true">{props.sign}</span>
        {props.title}
      </h2>
      <p class="ots-meaning">Over the last {props.values.changeDays} days, biggest value first.</p>
      {shown.length === 0 ? <p class="ots-meaning">{props.empty}</p> : null}
      <ul class="otdy-moved">
        {shown.map((p) => (
          <Row key={p.playerId} player={p} values={props.values} server={props.server} />
        ))}
      </ul>
    </section>
  );
}

function Row(props: {
  readonly player: DynastyValuedPlayer;
  readonly values: DynastyTradeValues;
  readonly server: Server;
}): JSX.Element {
  const p = props.player;
  const [open, setOpen] = useState(false);
  const team = p.team ?? "FA";
  return (
    <li>
      <div class="otdy-movedrow">
        <PlayerCell
          class="ot-taps"
          player={{ playerId: p.playerId, name: p.name, position: p.position, team }}
          source="sleeper"
          pic={
            <Tap
              player={tappedDynasty(p, props.values.players)}
              pic={<PlayerPic source="sleeper" player={{ ...p, team }} />}
            />
          }
        />
        <Move player={p} />
        <strong>{p.value.toFixed(0)}</strong>
        <button
          type="button"
          class="ot-btn otdy-open"
          aria-expanded={open}
          aria-label={`Line for ${p.name}`}
          onClick={() => setOpen((was) => !was)}
        >
          Line
        </button>
      </div>
      {open && (
        <ValueLine playerId={p.playerId} format={props.values.format} server={props.server} />
      )}
    </li>
  );
}
