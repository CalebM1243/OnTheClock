/** "Your bench against the free players" on Waivers (#3153): your bench, least first, each
 * beside the best free player at his position in the same number. It gives no advice: the
 * page's moves stay the only advice. */
import type { JSX } from "preact";

import type { FreePlayersAnswer } from "../core/api.gen";
import { Tap, useOpenPlayer } from "../player/Tap";
import { compareMore } from "../site/links-to";
import { PlayerMeta } from "../ui/PlayerMeta";
import { ifHePlays, sinceRead } from "./counted";
import type { FreeOrder } from "./free-groups";
import { Tag } from "./PlayerRow";
import { Figure } from "./TeamRow";
import { overWeeks } from "./weeks";
import { yourBench, type BenchRow } from "./your-bench";

export interface YourBenchProps {
  readonly answer: FreePlayersAnswer;
  /** This week's best lineup, as the page has it. */
  readonly starters: readonly string[];
  /** Whose game has started. */
  readonly played?: readonly string[] | undefined;
  /** The free list's switch. */
  readonly order: FreeOrder;
  readonly platform: "sleeper" | "espn";
}

/** "Best free RB: 37.8". On Sleeper it opens the two side by side; elsewhere the free
 * player, whose view compares. */
function Free(props: {
  readonly row: BenchRow;
  readonly platform: YourBenchProps["platform"];
}): JSX.Element | null {
  const open = useOpenPlayer();
  const { free, better, side } = props.row;
  if (free === null) return null;
  // Said after what is drawn, so a voice command for the words drawn still finds it.
  const words = (
    <>
      Best free {free.side.player.position}:{" "}
      <b data-better={better ? "" : undefined}>{free.points.toFixed(1)}</b>
      <span class="ot-sr">
        , {free.side.player.name} beside {side.player.name}
      </span>
    </>
  );
  if (props.platform === "sleeper") {
    const ids = [side.player.playerId, free.side.player.playerId];
    return (
      <a class="otl-bench-free" href={compareMore(ids)}>
        {words}
      </a>
    );
  }
  if (open === null) return <span class="otl-bench-free">{words}</span>;
  return (
    <button
      type="button"
      class="otl-bench-free"
      onClick={(e) => void open(free.side.player, e.currentTarget)}
    >
      {words}
    </button>
  );
}

function Rows(props: YourBenchProps & { readonly rows: readonly BenchRow[] }): JSX.Element {
  return (
    <ul class="otl-rows">
      {props.rows.map((row) => {
        const { player, state } = row.side;
        return (
          <li key={player.playerId} class="ot-taps">
            <Tap player={player} />
            <span class="otl-row-words">
              <strong>{player.name}</strong>{" "}
              <PlayerMeta
                player={player}
                notes={[
                  state === "bye" && "Bye",
                  ifHePlays(player),
                  sinceRead(player),
                  props.played?.includes(player.playerId) && (
                    <Tag short="Locked" full="his game has started" />
                  ),
                ]}
              />
              <Free row={row} platform={props.platform} />
            </span>{" "}
            {row.points === null ? (
              <span class="otl-team-sub">not rated</span>
            ) : (
              <Figure>{row.points.toFixed(1)}</Figure>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Folded(
  props: YourBenchProps & { readonly title: string; readonly rows: readonly BenchRow[] },
): JSX.Element | null {
  if (props.rows.length === 0) return null;
  return (
    <details class="otl-more">
      <summary>
        {props.title} ({props.rows.length})
      </summary>
      <Rows {...props} />
    </details>
  );
}

export function YourBench(props: YourBenchProps): JSX.Element | null {
  const { answer, order } = props;
  if ((answer.mine ?? []).length === 0) return null;
  const { bench, starters, reserve } = yourBench(answer, props.starters, order);
  const weeks = order === "week" ? 1 : answer.weeks;
  return (
    <section class="ots-card" aria-labelledby="otl-bench-title">
      <h2 id="otl-bench-title">Your bench against the free players</h2>
      <p class="otl-note">Points expected {overWeeks(weeks)}, least first.</p>
      {bench.length === 0 ? <p>Nobody is on your bench.</p> : <Rows {...props} rows={bench} />}
      <Folded {...props} title="Your starters" rows={starters} />
      <Folded {...props} title="In IR or taxi slots" rows={reserve} />
    </section>
  );
}
