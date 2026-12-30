/** The share button of the Season recap (issue #1932). Like ShareWeek.tsx, only this is in
 * the page: the sheet and the card are fetched at the first press. */
import type { JSX } from "preact";

import type { SeasonResult } from "../league/season-result";
import { ShareButton } from "./ShareButton";

export function ShareSeason(props: {
  /** `null`: no team is known, or there is nothing worth a picture. */
  readonly result: SeasonResult | null;
  /** The whole league's awards in words, offered in the same sheet. */
  readonly text?: string;
}): JSX.Element {
  const { result, text } = props;
  return (
    <ShareButton
      label={text === undefined ? "Share my season" : "Share"}
      load={() => import("./sheets").then((m) => m.SeasonSheet)}
      sheet={{ result, ...(text === undefined ? {} : { text }) }}
    />
  );
}
