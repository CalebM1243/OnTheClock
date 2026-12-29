/** A page under More in a league with no week played: nothing is wrong, so no red error.
 * One sentence on what the page will show, and the way to the first tab (issue #1403). */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import { Empty } from "../site/Empty";
import { WILL_SHOW } from "../site/league-before-rows";
import { MoreHome } from "./more-home";
import type { MoreId } from "./more-meta";

export function BeforeWeekOne(props: {
  /** A page under More with a `before` sentence in its file. */
  readonly page: MoreId;
  /** The answer's sentence: a league that starts after week 1 names its week in it. */
  readonly message: string;
}): JSX.Element {
  const home = useContext(MoreHome);
  const week = /once week (\d{1,2}) has been played/.exec(props.message)?.[1] ?? "1";
  const open = home?.onOpenTab;
  return (
    <Empty
      heading={`Starts with week ${week}`}
      {...(open === undefined
        ? {}
        : {
            action: {
              label: `Go to ${home?.firstTab ?? "This week"}`,
              onClick: () => open("week"),
            },
          })}
    >
      {WILL_SHOW[props.page]}
    </Empty>
  );
}
