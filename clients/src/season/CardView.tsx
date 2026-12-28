/** One card, full screen. A number counts up the first time it is seen, unless the device
 * asks for no motion; a screen reader is given the finished number from the start. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { lineText, type StoryCard } from "./cards";

const COUNT_MS = 700;
const NUMBER = /^(\d+(?:\.\d+)?)(.*)$/;

const still = (): boolean =>
  typeof matchMedia !== "function" || matchMedia("(prefers-reduced-motion: reduce)").matches;

/** `text` with its leading number counting up to it. */
function CountUp({ text }: { readonly text: string }): JSX.Element {
  const [, figure, rest] = NUMBER.exec(text) ?? [];
  const [share, setShare] = useState(() => (figure === undefined || still() ? 1 : 0));
  useEffect(() => {
    if (share === 1) return undefined;
    let frame = 0;
    let start: number | null = null;
    const step = (now: number): void => {
      start ??= now;
      const done = Math.min(1, (now - start) / COUNT_MS);
      setShare(done);
      if (done < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, []);
  if (figure === undefined || share === 1) return <>{text}</>;
  const places = figure.split(".")[1]?.length ?? 0;
  return (
    <>
      <span aria-hidden="true">
        {(Number(figure) * share).toFixed(places)}
        {rest}
      </span>
      <span class="ot-sr">{text}</span>
    </>
  );
}

export function CardView(props: {
  readonly card: StoryCard;
  /** Whether this card has been seen: its number doesn't count up again. */
  readonly seen: boolean;
}): JSX.Element {
  const { card, seen } = props;
  return (
    <div class="otss-card" data-card={card.id}>
      <p class="otss-title" id="otss-title">
        {card.title}
      </p>
      <p class="otss-big" data-long={card.big.length > 7 ? "" : undefined}>
        {seen ? card.big : <CountUp text={card.big} />}
      </p>
      <ul class="otss-lines">
        {card.lines.map((line) => (
          <li key={line.text}>{lineText(line, false)}</li>
        ))}
      </ul>
    </div>
  );
}
