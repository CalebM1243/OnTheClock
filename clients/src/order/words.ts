/** What the drawn order says of itself: on the page, in the copied text and the picture. */
import type { Drawn } from "./keep";

export const COMMISSIONER =
  "This doesn't set the order on ESPN or Sleeper. Your commissioner does that in the league's draft settings.";

export const timesDrawn = (count: number): string =>
  count === 1 ? "Drawn once" : `Drawn ${count} times`;

export const kindOf = (drawn: Drawn): string =>
  drawn.balls === null ? "Same chance for everyone" : "More chance for some";

export function drawnAt(at: number): string {
  return new Date(at).toLocaleString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  });
}

export const ballsText = (balls: number): string => (balls === 1 ? "1 ball" : `${balls} balls`);

export function orderText(drawn: Drawn): string {
  const lines = drawn.names.map((name, i) => {
    const balls = drawn.balls?.[i];
    return `${i + 1}. ${name}${balls === undefined ? "" : ` (${ballsText(balls)})`}`;
  });
  return [
    "Draft order",
    ...lines,
    "",
    `Drawn ${drawnAt(drawn.at)}`,
    `${kindOf(drawn)}. ${timesDrawn(drawn.count)}.`,
  ].join("\n");
}
