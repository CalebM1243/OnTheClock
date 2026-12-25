/**
 * The auction's block card, kept in sight (#1497): once its name and time have left the
 * view (the person is looking someone else up), the header says who is being sold, the
 * bid, the person's limit and the seconds left, in the place of the last sale.
 */
import { createContext, type JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { clockText } from "../core/format";
import type { OnBlockView, PanelView } from "../core/view";
import { BEAT, useMove } from "./motion";

/** In place of the name of a player the sheet does not have. */
export const NOT_LISTED = "A player not on our list";

/** Where the block card says which of its parts has to stay in view. */
export const BlockCardRef = createContext<(part: Element | null) => void>(() => undefined);

/** True while the block card is out of view (or not drawn: another tab). Always false
 * with nobody on the block, and where the browser can't watch: the header stays as it is. */
export function useOutOfView(part: Element | null, onBlock: boolean): boolean {
  const [seen, setSeen] = useState(true);
  useEffect(() => {
    if (part === null || typeof IntersectionObserver === "undefined") return undefined;
    const observer = new IntersectionObserver(
      (entries) => {
        const last = entries.at(-1);
        if (last !== undefined) setSeen(last.intersectionRatio >= 0.5);
      },
      { threshold: [0, 0.5] },
    );
    observer.observe(part);
    return () => observer.disconnect();
  }, [part]);
  if (!onBlock || typeof IntersectionObserver === "undefined") return false;
  return part === null || !seen;
}

/** "bid up to $45", "you lead", "let go": the card's own word, mid-sentence. */
function cardWords(block: OnBlockView): string {
  if (block.verdict === "lead") return "you lead";
  return block.headline.charAt(0).toLowerCase() + block.headline.slice(1);
}

/** The header's line for the sale under way. A tap goes back to the card. Not a live
 * region: the card already speaks. */
export function BlockNow(props: {
  readonly block: OnBlockView;
  readonly onBack: () => void;
}): JSX.Element {
  const { block } = props;
  const price = useMove<HTMLSpanElement>(block.playerId, BEAT);
  const left = block.secondsLeft;
  const name = block.name ?? NOT_LISTED;
  return (
    <button
      type="button"
      class="otc-now"
      onClick={(event) => {
        // Puts a keyboard away; what was typed stays.
        const root = event.currentTarget.getRootNode() as Document | ShadowRoot;
        if (root.activeElement instanceof HTMLInputElement) root.activeElement.blur();
        props.onBack();
      }}
    >
      <span class="otc-now-name display" title={name}>
        {name}
      </span>
      <span class="otc-now-facts num">
        <span ref={price}>${block.bid}</span>
        <span>· {cardWords(block)}</span>
        {left === null ? null : (
          <span class="otc-now-time" data-low={String(left <= 10)}>
            {clockText(left)}
          </span>
        )}
      </span>
    </button>
  );
}

/** What the panel needs for all of it: the line for the header (null while the card is in
 * view, with nobody on the block, or on the person's own turn to nominate, which has the
 * header to itself) and where the card reports in. `show` puts the card's tab in front. */
export function useBlockNow(
  view: PanelView,
  show: () => void,
): { readonly watch: (part: Element | null) => void; readonly line: JSX.Element | null } {
  const block = view.advice?.auction?.onBlock ?? null;
  const [part, setPart] = useState<Element | null>(null);
  const out = useOutOfView(part, block !== null);
  const [asked, setAsked] = useState(0);
  // After the draw that puts the card back, when another tab or the team sheet was open.
  useEffect(() => {
    if (asked > 0) part?.scrollIntoView?.({ block: "nearest" });
  }, [asked, part]);
  const back = (): void => {
    show();
    setAsked(asked + 1);
  };
  const mine = view.clock?.mode === "mine";
  return {
    watch: setPart,
    line: block === null || !out || mine ? null : <BlockNow block={block} onBack={back} />,
  };
}
