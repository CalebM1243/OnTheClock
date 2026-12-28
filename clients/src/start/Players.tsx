/** The players asked about, in the answer's order once there is one, and the box that adds
 * one by name (the keeper page's search). */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { FoundPlayer } from "../core/api.gen";
import { findPlayers, type Failure, type KeepersFetch } from "../keepers/load";
import { PlayerCell } from "../ui/PlayerPic";
import { teamWash } from "../ui/team-colors";
import { MOST, type Choice, type StartPlayer } from "./load";
import { expected, gameLine, WHY } from "./words";

const when = (iso: string): string =>
  new Date(iso).toLocaleString("en-US", { weekday: "short", hour: "numeric", minute: "2-digit" });

interface Props {
  readonly choice: Choice;
  /** The answer's rows; none while there is no answer. */
  readonly rows: readonly StartPlayer[];
  /** What the search said about the players picked here. */
  readonly picked: Readonly<Record<string, FoundPlayer>>;
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: KeepersFetch;
  readonly onKeyProblem: (failure: Failure) => void;
  readonly onAdd: (found: FoundPlayer) => void;
  readonly onRemove: (id: string) => void;
}

export function Players(props: Props): JSX.Element {
  const { choice, rows } = props;
  const answered = rows.map((r) => r.playerId);
  const ids = [...answered, ...choice.players.filter((id) => !answered.includes(id))];
  const count = choice.players.length;
  return (
    <section class="ots-card ot-start-players" aria-labelledby="ot-start-players">
      <h2 id="ot-start-players">Players</h2>
      {count > 0 && (
        <ul class="ot-start-list ot-keeps">
          {ids.map((id) => (
            <Row
              key={id}
              id={id}
              row={rows.find((r) => r.playerId === id)}
              found={props.picked[id]}
              onRemove={props.onRemove}
            />
          ))}
        </ul>
      )}
      {count < MOST ? (
        <Search {...props} label={`Player ${count + 1} (type a name)`} />
      ) : (
        <p class="otl-note">Four is the most. Remove one to add another.</p>
      )}
      {count === 1 && <p class="otl-note">Add one more to compare.</p>}
    </section>
  );
}

function Row(props: {
  readonly id: string;
  readonly row: StartPlayer | undefined;
  readonly found: FoundPlayer | undefined;
  readonly onRemove: (id: string) => void;
}): JSX.Element {
  const { row } = props;
  const who = {
    playerId: props.id,
    name: row?.name ?? props.found?.name ?? "A player",
    position: row?.position ?? props.found?.position ?? null,
    team: row?.team ?? props.found?.team ?? null,
  };
  return (
    <li style={{ "--team": teamWash(who.team) }}>
      <PlayerCell source="sleeper" player={who} />
      {row !== undefined && <Figure row={row} />}
      <button
        type="button"
        class="ot-start-remove"
        aria-label={`Remove ${who.name}`}
        onClick={() => props.onRemove(props.id)}
      >
        <span aria-hidden="true">×</span>
      </button>
      {row !== undefined && <Notes row={row} />}
    </li>
  );
}

function Figure({ row }: { readonly row: StartPlayer }): JSX.Element {
  if (row.why !== null) return <span class="ot-start-why">{WHY[row.why]}</span>;
  return (
    <span class="ot-start-points">
      {expected(row).toFixed(1)}
      <small>expected</small>
    </span>
  );
}

/** His game, his injury, rain, and the platform's own number where he counts for less. */
function Notes({ row }: { readonly row: StartPlayer }): JSX.Element | null {
  const notes = [
    gameLine(row, when),
    row.injury ?? "",
    row.rain === null ? "" : `Rain forecast in ${row.rain}`,
    row.counted === null ? "" : `Projected ${(row.projected ?? 0).toFixed(1)}, counted for less`,
  ].filter((note) => note !== "");
  return notes.length === 0 ? null : <p class="ot-start-notes">{notes.join(" · ")}</p>;
}

type Found = { readonly players: readonly FoundPlayer[] } | { readonly problem: string } | null;

function Search(props: Props & { readonly label: string }): JSX.Element {
  const { serverUrl, fetch, token, choice } = props;
  const [text, setText] = useState("");
  const [found, setFound] = useState<Found>(null);
  const latest = useRef(0);
  useEffect(() => {
    const mine = ++latest.current;
    if (text.trim().length < 2) {
      setFound(null);
      return undefined;
    }
    const timer = setTimeout(() => {
      void findPlayers(fetch, serverUrl, token, text).then((result) => {
        if (mine !== latest.current) return;
        if (result.kind === "ok") setFound({ players: result.value });
        else if (result.kind === "needs-key") props.onKeyProblem(result);
        else setFound({ problem: result.message });
      });
    }, 250);
    return () => clearTimeout(timer);
  }, [text, fetch, serverUrl, token]);
  const names = found !== null && "players" in found ? found.players : null;
  const shown = names?.filter((p) => !choice.players.includes(p.playerId));
  return (
    <div class="ot-start-search">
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
      {found !== null && "problem" in found && (
        <p class="otd-problem" role="alert">
          {found.problem}
        </p>
      )}
      {shown?.length === 0 && <p class="otl-note">Nobody by that name.</p>}
      {shown !== undefined && shown.length > 0 && (
        <ul class="ot-start-found ot-keeps">
          {shown.map((p) => (
            <li key={p.playerId}>
              <button
                type="button"
                onClick={() => {
                  props.onAdd(p);
                  setText("");
                  setFound(null);
                }}
              >
                <PlayerCell source="sleeper" player={p} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
