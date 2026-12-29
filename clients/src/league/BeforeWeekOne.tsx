/** A page under More in a league with no week played: nothing is wrong, so no red error.
 * One sentence on what the page will show, and the way to the first tab (issue #1403). */
import type { JSX } from "preact";
import { useContext } from "preact/hooks";

import { Empty } from "../site/Empty";
import { WILL_SHOW } from "../site/league-before-rows";
import { MoreHome } from "./more-home";
import type { MoreId } from "./more-meta";

/** The pages whose numbers the Season preview already has a first look at (issue #2714). */
const PREVIEWED: ReadonlySet<MoreId> = new Set(["odds", "power", "standings"]);

export function BeforeWeekOne(props: {
  /** A page under More with a `before` sentence in its file. */
  readonly page: MoreId;
  /** The answer's sentence: a league that starts after week 1 names its week in it. */
  readonly message: string;
}): JSX.Element {
  const home = useContext(MoreHome);
  const week = /once week (\d{1,2}) has been played/.exec(props.message)?.[1] ?? "1";
  const open = home?.onOpenTab;
  const preview = PREVIEWED.has(props.page) && home?.platform !== "yahoo";
  return (
    <Empty
      heading={`Opens after week ${week}`}
      {...(open === undefined
        ? {}
        : {
            action: {
              label: `Go to ${home?.firstTab ?? "This week"}`,
              onClick: () => open("week"),
            },
          })}
      {...(open === undefined || !preview
        ? {}
        : { link: { label: "See the season preview", onClick: () => open("season-preview") } })}
    >
      {WILL_SHOW[props.page]}
    </Empty>
  );
}
