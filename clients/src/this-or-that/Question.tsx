/** The two cards and the buttons under them. */
import { Fragment, type JSX, type RefObject } from "preact";
import { useContext, useEffect, useRef } from "preact/hooks";

import type { BoardPlayer } from "../core/api.gen";
import { Tap } from "../player/Tap";
import { likely, PricesContext } from "../site/use-prices";
import { Pic } from "../ui/pics";
import { teamWash } from "../ui/team-colors";
import { Bar } from "./Bar";
import type { Answer, Pair } from "./model";

interface Props {
  readonly pair: Pair;
  readonly players: ReadonlyMap<string, BoardPlayer>;
  readonly points: ReadonlyMap<string, string>;
  readonly answered: number;
  readonly reached: number;
  readonly total: number;
  readonly onAnswer: (answer: Answer) => void;
  readonly onUndo: () => void;
  readonly onDone: () => void;
  readonly title: RefObject<HTMLHeadingElement | null>;
}

const about = (p: BoardPlayer): string =>
  [p.position, p.team ?? "No team", p.bye === null ? "" : `bye ${p.bye}`]
    .filter(Boolean)
    .join(" · ");

function Card(props: {
  readonly player: BoardPlayer;
  readonly points: string;
  readonly onPick: () => void;
  readonly button: (element: HTMLButtonElement | null) => void;
}): JSX.Element {
  const { player } = props;
  const price = likely(useContext(PricesContext), player.playerId);
  return (
    <div class="ott-side" style={{ "--team": teamWash(player.team) }}>
      <button type="button" class="ott-card" ref={props.button} onClick={props.onPick}>
        <Pic player={player} size="l" />
        <strong>{player.name}</strong>
        <small>{about(player)}</small>
        {price !== null && <small class="ott-price">likely price {price}</small>}
        <small class="ott-points">{props.points}</small>
      </button>
      <Tap player={player} alone pic={<span class="ott-more">Details</span>} />
    </div>
  );
}

/** Arrow keys move between the two cards; Enter is the button's own. */
function useArrows() {
  const cards = useRef<(HTMLButtonElement | null)[]>([null, null]);
  useEffect(() => {
    const press = (e: KeyboardEvent): void => {
      const at = ["ArrowLeft", "ArrowUp"].includes(e.key)
        ? 0
        : ["ArrowRight", "ArrowDown"].includes(e.key)
          ? 1
          : null;
      if (at === null || document.querySelector("dialog[open]") !== null) return;
      e.preventDefault();
      cards.current[at]?.focus();
    };
    window.addEventListener("keydown", press);
    return () => window.removeEventListener("keydown", press);
  }, []);
  return (at: number) => (element: HTMLButtonElement | null) => void (cards.current[at] = element);
}

export function Question(props: Props): JSX.Element {
  const { pair, players, points } = props;
  const card = useArrows();
  const both = [pair.upper, pair.lower].map((id) => players.get(id) as BoardPlayer);
  return (
    <section class="ott-ask" aria-labelledby="ott-ask">
      <h2 id="ott-ask" ref={props.title}>
        Which would you rather have?
      </h2>
      <Bar reached={props.reached} total={props.total} />
      <div class="ott-cards ot-taps-each">
        {both.map((player, at) => (
          // By side, not by player: the focus stays where the thumb or the keys left it.
          <Fragment key={at}>
            {at === 1 && (
              <span class="ott-or" aria-hidden="true">
                or
              </span>
            )}
            <Card
              player={player}
              points={points.get(player.playerId) ?? ""}
              button={card(at)}
              onPick={() => props.onAnswer(at === 0 ? "keep" : "up")}
            />
          </Fragment>
        ))}
      </div>
      <p class="ot-sr" role="status">
        {both.map((p) => p.name).join(" or ")}
      </p>
      <div class="ott-row">
        <button type="button" class="ot-btn" onClick={() => props.onAnswer("skip")}>
          Can't choose
        </button>
        <button type="button" class="ot-btn" disabled={props.answered === 0} onClick={props.onUndo}>
          Undo
        </button>
        <button type="button" class="ot-btn" onClick={props.onDone}>
          Finish here
        </button>
      </div>
      <p class="ott-count">{`${props.answered} answered`}</p>
      <p class="ott-count ott-keys" aria-hidden="true">
        ← → then Enter
      </p>
    </section>
  );
}
