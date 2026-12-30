/** One list of players in the trade, with the box that finds them by name. */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { FoundPlayer } from "../core/api.gen";
import { findPlayers, type Failure, type KeepersFetch } from "../keepers/ask";
import { Icon } from "../site/Icon";
import { PlayerCell } from "../ui/PlayerPic";

export interface Finder {
  readonly serverUrl: string;
  readonly fetch: KeepersFetch;
  readonly token: string;
  readonly onKeyProblem: (failure: Failure | null) => void;
}

type Found = { readonly players: readonly FoundPlayer[] } | { readonly problem: string } | null;

/** The players whose names have the typed words in them, asked a moment after typing stops. */
function useFound(finder: Finder, text: string): [Found, () => void] {
  const [found, setFound] = useState<Found>(null);
  const latest = useRef(0);
  const { fetch, serverUrl, token } = finder;
  useEffect(() => {
    const mine = ++latest.current;
    if (text.trim().length < 2) {
      setFound(null);
      return undefined;
    }
    const timer = setTimeout(() => {
      void findPlayers(fetch, serverUrl, token, text).then((result) => {
        if (mine !== latest.current) return;
        if (result.kind === "ok") {
          setFound({ players: result.value });
          finder.onKeyProblem(null);
        } else if (result.kind === "needs-key") {
          finder.onKeyProblem(result);
        } else {
          setFound({ problem: result.message });
        }
      });
    }, 250);
    return () => clearTimeout(timer);
  }, [text, fetch, serverUrl, token]);
  return [found, () => setFound(null)];
}

function Results(props: {
  readonly found: Found;
  readonly onPick: (player: FoundPlayer) => void;
}): JSX.Element | null {
  const { found } = props;
  if (found === null) return null;
  if ("problem" in found) {
    return (
      <p class="otd-problem" role="alert">
        {found.problem}
      </p>
    );
  }
  if (found.players.length === 0) return <p class="otl-note">Nobody by that name.</p>;
  return (
    <ul class="otk-found">
      {found.players.map((p) => (
        <li key={p.playerId}>
          <button type="button" onClick={() => props.onPick(p)}>
            <PlayerCell source="sleeper" player={p} />
            <span class="otk-plus" aria-hidden="true">
              +
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

export function Picker(props: {
  readonly finder: Finder;
  readonly title: string;
  readonly label: string;
  readonly picked: readonly FoundPlayer[];
  readonly most: number;
  readonly onChange: (picked: readonly FoundPlayer[]) => void;
  /** A smaller heading, where the two lists stand under one of their own. */
  readonly heading?: "h2" | "h3";
  /** What a picked player's row holds, where it is more than his picture and name. */
  readonly row?: (player: FoundPlayer) => ComponentChildren;
  /** Said while the list is empty. */
  readonly empty?: string;
}): JSX.Element {
  const Heading = props.heading ?? "h2";
  const [text, setText] = useState("");
  const [found, clear] = useFound(props.finder, text);
  const add = (player: FoundPlayer): void => {
    if (!props.picked.some((p) => p.playerId === player.playerId)) {
      props.onChange([...props.picked, player]);
    }
    setText("");
    clear();
  };
  return (
    <div class="ottc-side">
      <Heading>{props.title}</Heading>
      <ul class="ottc-picked ot-keeps" aria-live={props.row === undefined ? undefined : "polite"}>
        {props.picked.map((p) => (
          <li key={p.playerId}>
            {props.row?.(p) ?? <PlayerCell source="sleeper" player={p} />}
            <button
              type="button"
              class="otk-remove"
              aria-label={`Remove ${p.name}`}
              onClick={() => props.onChange(props.picked.filter((x) => x !== p))}
            >
              <Icon name="x" />
            </button>
          </li>
        ))}
      </ul>
      {props.picked.length === 0 && props.empty !== undefined && (
        <p class="otl-note">{props.empty}</p>
      )}
      {props.picked.length < props.most && (
        <div class="otk-search">
          <label>
            {props.label}
            <input
              type="search"
              autocomplete="off"
              maxLength={40}
              value={text}
              onInput={(event) => setText((event.target as HTMLInputElement).value)}
            />
          </label>
          <Results found={found} onPick={add} />
        </div>
      )}
    </div>
  );
}
