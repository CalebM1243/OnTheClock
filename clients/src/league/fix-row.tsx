/** One problem and its answer in one row (#2740): a spot whose player won't score, an arrow,
 * and who could come in. The free player named is the one still-free.ts finds: who is free
 * and still plays, never a gain and never "Suggested". */
import type { JSX } from "preact";

import type { LineupHoleOut } from "../core/api.gen";
import { Tap, TapName } from "../player/Tap";
import { Icon } from "../site/Icon";
import { PlayerMeta } from "../ui/PlayerMeta";
import type { Asking } from "./find-player";
import { dayAndTime, holeMove, type Goal } from "./move-row";
import { askFree, slotPosition, stillFreeLine, type StillFreeLine } from "./still-free";
import { useFreeAt } from "./StillFree";

export const DROP_LOCKED = "Your usual drops are locked. Drop someone on a bye.";

/** What a lock on drops means for this spot: the player leaving it may be the one on a bye. */
export function lockedLine(hole: LineupHoleOut): string {
  const { player } = hole;
  if (hole.onBye !== true || player === null || player.locked === true) return DROP_LOCKED;
  return `${player.name} is on a bye, so he can still be dropped.`;
}

/** The row in To do of a spot whose player won't score. */
export const holeRowId = (playerId: string): string => `otl-hole-${playerId}`;

/** Why the player in the spot won't score, in a word or two. */
export function outWord(hole: LineupHoleOut): string | null {
  // An older answer kept on the device may lack the reason.
  const why: string | undefined = hole.reason;
  if (hole.player === null || !why) return null;
  const word = why === "no game or no points projected" ? "No points" : why;
  return word.charAt(0).toUpperCase() + word.slice(1);
}

/** The word for why, where his status tag doesn't already say it. */
function reasonTag(hole: LineupHoleOut): JSX.Element | null {
  const word = hole.player?.injury ? null : outWord(hole);
  return word === null ? null : <span class="otl-tag">{word}</span>;
}

export interface FixRowProps {
  readonly hole: LineupHoleOut;
  readonly goal: Goal;
  /** What is said where nobody is named: "No one on your bench fits." and what follows. */
  readonly words: string;
  /** Where the free players' list is asked for; without it the words stand alone. */
  readonly asking?: Asking | undefined;
  /** The league site keeps the usual drops locked. */
  readonly locked?: boolean;
  /** Opens the Waivers tab. */
  readonly onMore?: (() => void) | undefined;
}

/** His name; what to do with the spot is read out before it. An empty spot says it all. */
function Name({ hole, goal }: Pick<FixRowProps, "hole" | "goal">): JSX.Element {
  const title = holeMove(hole, goal).first.text;
  if (hole.player === null) return <strong>{title}</strong>;
  return (
    <strong>
      <span class="ot-sr">{title.slice(0, title.indexOf(":") + 2)}</span>
      <TapName player={hole.player} beside />
    </strong>
  );
}

function Out({ hole, goal }: Pick<FixRowProps, "hole" | "goal">): JSX.Element {
  const tag = reasonTag(hole);
  return (
    <span class="otl-fix-side">
      {hole.player === null ? (
        <span class="otl-nobody" aria-hidden="true" />
      ) : (
        <Tap player={hole.player} alone />
      )}
      <span class="otl-fix-words">
        <Name hole={hole} goal={goal} />
        {hole.player !== null && <PlayerMeta player={hole.player} marks={tag} />}
      </span>
    </span>
  );
}

function Free({ line }: { readonly line: StillFreeLine & { readonly best: object } }) {
  const { player, kickoff, thisWeek } = line.best;
  const notes = [kickoff === null ? null : dayAndTime(kickoff), `${thisWeek.toFixed(1)} pts`];
  return (
    <span class="otl-fix-side">
      <Tap player={player} alone />
      <span class="otl-fix-words">
        <strong>
          <TapName player={player} beside />
        </strong>
        <PlayerMeta player={player} marks={<span class="otl-tag">Free</span>} />
        <span>{notes.filter(Boolean).join(" · ")}</span>
      </span>
    </span>
  );
}

export function FixRow(props: FixRowProps): JSX.Element {
  const { hole, asking, onMore } = props;
  const answer = useFreeAt(asking, hole.slot);
  const line = answer === null ? null : stillFreeLine(answer, hole.slot);
  const best = line?.best ?? null;
  const more = (): void => {
    askFree(slotPosition(hole.slot) ?? null);
    onMore?.();
  };
  return (
    <div class="otl-fix" data-asks={asking === undefined ? undefined : ""}>
      <div class="otl-fix-pair">
        <Out hole={hole} goal={props.goal} />
        <span class="otl-fix-arrow" aria-hidden="true">
          <Icon name="chevron-right" size={16} />
        </span>
        {line !== null && best !== null ? (
          <Free line={{ ...line, best }} />
        ) : (
          <span class="otl-fix-words">
            <span>{props.words}</span>
            {line !== null && <span>{line.text}</span>}
          </span>
        )}
      </div>
      {line !== null && (
        <div class="otl-fix-tail">
          {best !== null && props.locked === true && <p class="otl-note">{lockedLine(hole)}</p>}
          {onMore !== undefined && (
            <button type="button" class="otl-fix-more" onClick={more}>
              {line.link}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
