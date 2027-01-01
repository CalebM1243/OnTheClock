/**
 * "Look up a player" on Waivers (issue #1604): a name from the group chat, and who he is and
 * where he is in this league. It asks only when the name is sent, and suggests nobody.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { PlayerAnswer } from "../core/api.gen";
import { Tap, type TapPlayer } from "../player/Tap";
import { ProblemRow } from "../site/Problem";
import { PlayerMeta } from "../ui/PlayerMeta";
import { shownPoints } from "./counted";
import { findPlayer, type Asking, type Choice, type Found } from "./find-player";
import { onFindWish, takeFindWish } from "./find-wish";
import { howToAdd } from "./move-row";

/** As many as the server names when a name fits more. */
const MOST = 8;

type Shown = Found | { readonly kind: "looking" } | null;

/** Give it the league as its `key`: another league starts with an empty card. */
export function FindPlayer(
  props: Asking & {
    readonly defenders?: boolean;
    /** Inside the free players card: the field alone, with no card or heading of its own. */
    readonly inside?: boolean;
  },
): JSX.Element {
  const inside = props.inside === true;
  const [name, setName] = useState("");
  const [shown, setShown] = useState<Shown>(null);
  // Only the last name asked for is shown, however late an earlier answer comes.
  const asked = useRef({ count: 0, name: "" });
  const look = (query: string): void => {
    const count = asked.current.count + 1;
    asked.current = { count, name: query };
    setShown({ kind: "looking" });
    void findPlayer(props, query).then((found) => {
      if (asked.current.count === count) setShown(found);
    });
  };
  // A name from site search: looked up at once, and the one player it finds is opened.
  const card = useRef<HTMLElement & HTMLDivElement>(null);
  const opens = useRef(false);
  const looker = useRef(look);
  looker.current = look;
  useEffect(() => {
    const take = (): void => {
      const wished = takeFindWish();
      if (wished === null) return;
      setName(wished);
      opens.current = true;
      looker.current(wished);
      card.current?.scrollIntoView?.({ block: "nearest" });
    };
    take();
    return onFindWish(take);
  }, []);
  useEffect(() => {
    if (shown === null || shown.kind === "looking" || !opens.current) return;
    opens.current = false;
    // Again now the answer is here: the tab's own scroll came after the first one, and an
    // answer below the screen reads as nothing having happened.
    card.current?.scrollIntoView?.({ block: "nearest" });
    if (shown.kind === "one") card.current?.querySelector<HTMLElement>(".ot-tap")?.click();
  }, [shown]);
  const send = (event: Event): void => {
    event.preventDefault();
    const query = name.trim();
    opens.current = false;
    if (query !== "") look(query);
  };
  const said = (
    <FindAnswer
      name={name}
      onName={setName}
      onSend={send}
      shown={shown}
      inside={inside}
      unrated={props.defenders === true && props.platform !== "espn"}
      onRetry={() => look(asked.current.name)}
    />
  );
  if (inside) {
    return (
      <div ref={card} class="otl-find otl-find-in">
        <span class="otl-find-sr" id="otl-find-title">
          Look up a player
        </span>
        {said}
      </div>
    );
  }
  return (
    <section ref={card} class="ots-card otl-find" aria-labelledby="otl-find-title">
      <h2 id="otl-find-title">Look up a player</h2>
      {said}
    </section>
  );
}

/** The field and what it found. */
function FindAnswer(props: {
  readonly name: string;
  readonly onName: (name: string) => void;
  readonly onSend: (event: Event) => void;
  readonly shown: Shown;
  readonly inside: boolean;
  readonly unrated: boolean;
  readonly onRetry: () => void;
}): JSX.Element {
  const { shown } = props;
  return (
    <>
      <form class="otl-find-form" role="search" onSubmit={props.onSend}>
        <input
          aria-labelledby="otl-find-title"
          placeholder={props.inside ? "Look up any player" : undefined}
          type="search"
          enterKeyHint="search"
          autoComplete="off"
          autoCapitalize="words"
          spellcheck={false}
          maxLength={80}
          value={props.name}
          onInput={(event) => props.onName(event.currentTarget.value)}
        />
        <button type="submit" class="ot-btn" aria-busy={shown?.kind === "looking"}>
          Look up
        </button>
      </form>
      {shown?.kind === "looking" && <p class="otl-find-wait">Looking…</p>}
      <div class="otl-find-said" role="status">
        <Said shown={shown} unrated={props.unrated} />
      </div>
      {shown?.kind === "one" && <One answer={shown.answer} />}
      {shown?.kind === "several" && <Several choices={shown.choices} />}
      {shown?.kind === "failed" && (
        <ProblemRow part="That player" message={shown.message} onRetry={props.onRetry} />
      )}
    </>
  );
}

/** How many were found, said once by a screen reader. */
function Said(props: {
  readonly shown: Shown;
  /** The league starts defenders, and we don't rate them on its site. */
  readonly unrated: boolean;
}): JSX.Element | null {
  const { shown } = props;
  if (shown?.kind === "one") return <span class="otl-find-sr">1 player found.</span>;
  if (shown?.kind === "nobody") {
    return (
      <p>
        {props.unrated
          ? "Nobody by that name among the players we rate. We don't rate defenders."
          : "No player by that name in your league's numbers."}
      </p>
    );
  }
  if (shown?.kind !== "several") return null;
  const count = withClubs(shown.choices).length;
  return (
    <p>
      {count === 1 ? "1 player fits. Tap him." : `${count} players fit. Tap yours.`}
      {shown.choices.length >= MOST && " Add his first name to see fewer."}
    </p>
  );
}

/** Those with no club are left out while others have one. */
function withClubs(choices: readonly Choice[]): readonly Choice[] {
  const playing = choices.filter((choice) => Boolean(choice.team));
  return playing.length > 0 ? playing : choices;
}

/** Where he is in this league. */
function whereIs(answer: PlayerAnswer): string {
  if (answer.status === "yours") return "On your team";
  if (answer.status === "taken")
    return answer.owner === null ? "On another team" : `On ${answer.owner}`;
  const [how] = howToAdd(answer.addable, answer.player.name);
  return how?.short ?? "Free in your league";
}

/** This week's number as the other pages print it; 0 when he is out or on a bye. */
function thisWeek(answer: PlayerAnswer): number | undefined {
  const { shown } = answer.player;
  if (shown !== undefined) return shownPoints({ ...answer.player, ...shown });
  return answer.weeks.find((week) => week.week === answer.week)?.points;
}

function One(props: { readonly answer: PlayerAnswer }): JSX.Element {
  const { answer } = props;
  const points = thisWeek(answer);
  return (
    <ul class="otl-rows">
      <Row
        player={answer.player}
        notes={[
          points === undefined ? null : `${points.toFixed(1)} pts this week`,
          <span class="otl-find-state">{whereIs(answer)}</span>,
        ]}
      />
    </ul>
  );
}

function Several(props: { readonly choices: readonly Choice[] }): JSX.Element {
  return (
    <ul class="otl-rows">
      {withClubs(props.choices).map((choice) => (
        <Row key={choice.playerId} player={choice} />
      ))}
    </ul>
  );
}

/** A row that opens his player view. */
function Row(props: {
  readonly player: TapPlayer;
  readonly notes?: readonly (string | JSX.Element | null)[];
}): JSX.Element {
  const { player, notes } = props;
  return (
    <li class="ot-taps">
      <Tap player={player} />
      <span class="otl-row-words">
        <strong>{player.name}</strong>{" "}
        <PlayerMeta player={player} {...(notes === undefined ? {} : { notes })} />
      </span>
    </li>
  );
}
