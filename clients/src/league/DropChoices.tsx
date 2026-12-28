/**
 * "Drop someone else" under a free player: the person's roster, each player with what the
 * pickup is worth if he is the one dropped (the Waivers page's own numbers, from `/drops`),
 * the page's own drop marked, and those who can't go with the reason. It is read when
 * opened. Nothing is dropped: the move is made on ESPN or Sleeper.
 */
import { createContext, type JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DropChoiceOut, DropChoicesAnswer } from "../core/api.gen";
import { TapName } from "../player/Tap";
import { ProblemRow } from "../site/Problem";
import { loadDrops, type DropsRead } from "./drops-load";
import type { Asking } from "./find-player";
import { ShowAll } from "./ShowAll";
import { nextWeeks } from "./weeks";

/** The league to ask about, for a move row far from where the league is known. Null: the
 * page can't ask (Yahoo, or a page shown without a league). */
export const DropsLeague = createContext<Asking | null>(null);

/** How many choices stand there before "Show all". */
const FIRST = 5;
/** A change under this prints as 0.0. */
const NOTHING = 0.05;

/** "+0.3", "−10.2", "0.0": the pickup's worth with this player dropped. */
export function dropGain(gain: number): string {
  if (Math.abs(gain) < NOTHING) return "0.0";
  return `${gain > 0 ? "+" : "−"}${Math.abs(gain).toFixed(1)}`;
}

function toneOf(gain: number): "up" | "down" | "flat" {
  return Math.abs(gain) < NOTHING ? "flat" : gain > 0 ? "up" : "down";
}

/** The line over the choices: what the numbers are. */
export function dropsLead(answer: DropChoicesAnswer): string {
  const first = answer.reasons[0];
  if (first !== undefined) return first;
  if (answer.choices.length === 0) return "There is nobody on your roster to drop.";
  const when = answer.weeks <= 1 ? "this week" : `over the ${nextWeeks(answer.weeks)}`;
  return `What adding ${answer.add.name} is worth to your team ${when}, by who you drop:`;
}

function Choice(props: { readonly choice: DropChoiceOut }): JSX.Element {
  const { choice } = props;
  const { player, gain } = choice;
  const where = [player.position, player.team].filter((part) => part !== null).join(" ");
  return (
    <li class="otl-drop" data-cant={gain === null ? "" : undefined}>
      <span class="otl-drop-who">
        <strong>
          <TapName player={player} />
        </strong>
        <span class="otl-team-sub">
          {where}
          {choice.pages && <span class="otl-drop-ours"> · Our pick</span>}
        </span>
        {choice.reason !== null && <span class="otl-team-sub">{choice.reason}</span>}
      </span>
      {gain !== null && (
        <span class="otl-drop-gain" data-tone={toneOf(gain)}>
          {dropGain(gain)}
          <span class="otl-drop-unit"> pts</span>
        </span>
      )}
    </li>
  );
}

function Choices(props: { readonly answer: DropChoicesAnswer }): JSX.Element {
  const { answer } = props;
  return (
    <>
      <p class="otl-drops-lead">{dropsLead(answer)}</p>
      {answer.choices.length > 0 && (
        <ShowAll items={answer.choices} what="players" first={FIRST}>
          {(shown) => (
            <ol class="otl-drops">
              {shown.map((choice) => (
                <Choice key={choice.player.playerId} choice={choice} />
              ))}
            </ol>
          )}
        </ShowAll>
      )}
    </>
  );
}

/** The button's words, closed and open; fewer where it shares a line. */
const WORDS = {
  whole: ["Drop someone else", "Hide the other drops"],
  brief: ["Other drops", "Hide drops"],
} as const;

export function DropChoices(
  props: Asking & {
    /** The free player the choices are for. */
    readonly add: { readonly playerId: string; readonly name: string };
    /** Fewer words on the button, where it shares a line (the page's top move). */
    readonly brief?: boolean;
  },
): JSX.Element {
  const { add } = props;
  const [open, setOpen] = useState(false);
  const [read, setRead] = useState<DropsRead | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!open || read !== null) return;
    let live = true;
    void loadDrops(props, add.playerId).then((got) => {
      if (live) setRead(got);
    });
    return () => {
      live = false;
    };
    // The row's key is the player: another player is another list.
  }, [open, attempt]);
  const again = (): void => {
    setRead(null);
    setAttempt((n) => n + 1);
  };
  const id = `otl-drops-${add.playerId.replace(/\W+/g, "-")}`;
  // What the button says is how its name starts, for those who speak to press it.
  const says = WORDS[props.brief === true ? "brief" : "whole"][open ? 1 : 0];
  return (
    <div class="otl-drops-box">
      <button
        type="button"
        class="otl-drops-open"
        aria-expanded={open}
        aria-controls={id}
        aria-label={`${says} for ${add.name}`}
        onClick={() => setOpen(!open)}
      >
        {says}
      </button>
      <div id={id} hidden={!open} aria-live="polite" aria-busy={open && read === null}>
        {open && read === null && <p class="otl-drops-lead">Working out each drop…</p>}
        {open && read?.kind === "failed" && (
          <ProblemRow part="The other drops" message={read.message} onRetry={again} quiet />
        )}
        {open && read?.kind === "ok" && <Choices answer={read.answer} />}
      </div>
    </div>
  );
}
