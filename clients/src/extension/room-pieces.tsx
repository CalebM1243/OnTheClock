/** What the panel in a draft room takes over from the website's turn screen (#3248): whom
 * the person would get next and what waiting costs, folded to a line as on a phone. The
 * fold is kept in memory, because the page's own storage belongs to the draft room. */
import type { ComponentChildren, JSX } from "preact";

import { nextPicks } from "../ui/NextPicks";
import { NextPicksSlot } from "../ui/next-picks-slot";
import { StripContext } from "../ui/strip";

let openIn: string | null = null;

const RoomNextPicks = nextPicks(({ children }) => <b>{children}</b>, {
  read: () => openIn,
  write: (draftId) => {
    openIn = draftId;
  },
});

/** Goes round the panel, which is given `waitCosts` with it. */
export function RoomPieces(props: { readonly children: ComponentChildren }): JSX.Element {
  return (
    <StripContext.Provider value>
      <NextPicksSlot.Provider value={RoomNextPicks}>{props.children}</NextPicksSlot.Provider>
    </StripContext.Provider>
  );
}
