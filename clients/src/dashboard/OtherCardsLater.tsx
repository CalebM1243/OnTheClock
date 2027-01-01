/** The other drafts' cards, fetched only with two or more drafts to come. Until they are
 * here (or if they can't be), the plain rows. */
import type { ComponentType, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DraftNightProps } from "./draft-night";
import type { Fix } from "../site/ready";
import { OtherDrafts } from "./Lobby";
import type { NextLeague } from "./lobby-read";
import type { NextDraft } from "./next-drafts";

export interface OtherCardsProps {
  readonly page: DraftNightProps;
  readonly drafts: readonly NextDraft[];
  /** The line for each draft that runs into another, by league. */
  readonly clashes: ReadonlyMap<string, string>;
  readonly leagueFor: ((draft: NextDraft) => NextLeague) | undefined;
  readonly onBoard: (league: NextLeague, at?: Fix) => void;
  readonly onSheet: (league: NextLeague) => void;
}

type Cards = ComponentType<
  OtherCardsProps & { readonly leagueFor: (draft: NextDraft) => NextLeague }
>;

export function OtherCardsLater(props: OtherCardsProps): JSX.Element | null {
  const [part, setPart] = useState<{ readonly Cards: Cards } | null>(null);
  useEffect(() => {
    let live = true;
    void import("./OtherCards").then(
      (found) => {
        if (live) setPart({ Cards: found.OtherCards });
      },
      () => undefined, // the rows still lead to each draft
    );
    return () => {
      live = false;
    };
  }, []);
  const { leagueFor } = props;
  if (part === null || leagueFor === undefined) {
    return <OtherDrafts drafts={props.drafts} onFollow={props.page.onFollow} />;
  }
  return <part.Cards {...props} leagueFor={leagueFor} />;
}
