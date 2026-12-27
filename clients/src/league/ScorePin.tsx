/**
 * The score and your chance, held under the League tabs once the matchup card has scrolled
 * away (issue #1965). It goes right after the card, which it watches. A phone only, by its
 * styles; with very large text the tabs scroll off (`data-loose`) and there is no bar.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { chance } from "./lineup-words";
import { barChances, oldScores, ourCount, stageOf } from "./MatchupCard";

/** What the bar says at its right end, or `null` when there is nothing to say it of. */
function verdict(lineup: LineupOut): { words: string; rest: string } | null {
  if (stageOf(lineup) === "final") return { words: "Final", rest: "" };
  if (oldScores(lineup) !== null) return { words: "Older scores", rest: "" };
  const bar = barChances(lineup);
  return bar === null ? null : { words: chance(bar.now), rest: " to win" };
}

/** Both scores, once the games have them: `null` before, and with no opponent. */
function scores(lineup: LineupOut): { mine: number; theirs: number } | null {
  const { live, opponent } = lineup;
  const stage = stageOf(lineup);
  // Two weeks in one matchup read as "scores so far": nothing there is older or decided.
  if (stage === "before" || (stage === "read" && oldScores(lineup) === null)) return null;
  if (opponent === null || !live?.known || live.opponentPoints === null) return null;
  return { mine: live.points, theirs: live.opponentPoints };
}

/** True while the card above the anchor has left the screen under the stuck tabs. */
function useGone(anchor: { readonly current: HTMLElement | null }, wanted: boolean): boolean {
  const [gone, setGone] = useState(false);
  useEffect(() => {
    const card = anchor.current?.previousElementSibling;
    if (!wanted || !card || typeof IntersectionObserver === "undefined") return undefined;
    const tabs = document.querySelector<HTMLElement>(".otl-stick");
    const under = tabs ? (parseFloat(getComputedStyle(tabs).top) || 0) + tabs.offsetHeight : 0;
    const watch = new IntersectionObserver(
      (entries) => {
        const seen = entries.at(-1);
        if (seen === undefined) return;
        const box = seen.boundingClientRect;
        // Above the screen, not below it, and not merely hidden with its page.
        setGone(
          !seen.isIntersecting &&
            box.height > 0 &&
            box.top < under &&
            !tabs?.hasAttribute("data-loose"),
        );
      },
      { rootMargin: `-${under}px 0px 0px 0px` },
    );
    watch.observe(card);
    return () => {
      watch.disconnect();
      setGone(false);
    };
  }, [wanted]);
  return gone;
}

/** To the card, with focus, since the bar that had it goes away. */
function backTo(card: Element | null | undefined): void {
  if (!(card instanceof HTMLElement)) return;
  const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
  card.scrollIntoView({ block: "start", behavior: still ? "auto" : "smooth" });
  card.tabIndex = -1;
  card.focus({ preventScroll: true });
}

function Disc(props: {
  readonly id: string | undefined;
  readonly name: string;
  readonly mine?: boolean;
}): JSX.Element {
  return (
    <TeamDisc
      team={Number(props.id ?? 0)}
      name={props.name}
      mine={props.mine}
      size="s"
      plain={props.id === undefined}
    />
  );
}

export function ScorePin({ lineup }: { readonly lineup: LineupOut }): JSX.Element {
  const anchor = useRef<HTMLDivElement>(null);
  const got = scores(lineup);
  const gone = useGone(anchor, got !== null);
  const shown = gone ? got : null;
  const said = verdict(lineup);
  // Between the scores as shown, as the card has it: 60.04 and 59.96 are a tie.
  const by = shown === null ? 0 : Number(shown.mine.toFixed(1)) - Number(shown.theirs.toFixed(1));
  return (
    <div ref={anchor} class="otl-pin">
      {shown !== null && (
        <button
          type="button"
          class="otl-pinbar"
          onClick={() => backTo(anchor.current?.previousElementSibling)}
        >
          <Disc id={lineup.teamId} name={lineup.team} mine />
          <Disc id={lineup.opponentId} name={lineup.opponent ?? ""} mine={false} />
          <span class="otl-pin-score">
            <span data-behind={by < -0.05 || undefined}>{shown.mine.toFixed(1)}</span>
            <span class="otl-pin-to"> to </span>
            <span data-behind={by > 0.05 || undefined}>{shown.theirs.toFixed(1)}</span>
          </span>
          {ourCount(lineup) !== null && <span class="otl-pin-ours">Our count</span>}
          {said !== null && (
            <span class="otl-pin-said">
              {said.words}
              {said.rest !== "" && <span class="otl-pin-rest">{said.rest}</span>}
            </span>
          )}
          <span class="ot-sr">, go to your matchup</span>
        </button>
      )}
    </div>
  );
}
