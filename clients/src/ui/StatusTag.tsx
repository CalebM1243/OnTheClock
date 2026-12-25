import type { JSX } from "preact";

import { statusWords } from "../core/injury-status";

/** The tag of `InjuryTag` where it can't open: in a row that is a button itself, or a list of
 * many. A status we have no words for keeps its own, so none is ever hidden. */
export function StatusTag(props: {
  readonly status: string;
  /** What it means here, for hover and a screen reader; else the status in words. */
  readonly about?: string | undefined;
  /** The season it is from, when that is not the one shown. */
  readonly season?: string | null | undefined;
  /** The few-letter tag, where a long one doesn't fit; the words are still read out. */
  readonly short?: boolean | undefined;
}): JSX.Element {
  const { status, about, season, short } = props;
  const known = statusWords(status);
  // "Q" under a face; the other tags are short enough as they are.
  const letters = short && known?.tag === "Questionable" ? "Q" : (known?.tag ?? status);
  const tag = `${letters}${season ? `, ${season}` : ""}`;
  const words = about ?? known?.words ?? status;
  return (
    <span class="op-injury" data-quiet={known?.quiet === true ? "true" : "false"} title={about}>
      {words === tag.toLowerCase() || words === tag ? (
        tag
      ) : (
        <>
          <span aria-hidden="true">{tag}</span>
          <span class="ot-sr">{words}</span>
        </>
      )}
    </span>
  );
}
