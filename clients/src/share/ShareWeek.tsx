/** The share button of the Week recap, apart from the others so it loads with that page
 * and adds nothing to the League page's first load (issue #1180). */
import type { JSX } from "preact";

import type { WeekStory } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { weekResult } from "../league/week-result";
import { ShareButton } from "./ShareButton";

/** "Share my result" on the Week recap. With the person's team known it shows only for a
 * week worth posting; without it, the sheet asks which team is theirs. */
export function ShareWeek(props: {
  readonly story: WeekStory;
  readonly storage: TextStore;
  readonly leagueId: string;
}): JSX.Element | null {
  const { story } = props;
  if (story.guillotine) return <ShareChop story={story} />;
  const mine = story.mine;
  const nothing =
    mine === null ? story.games.every((g) => g.winner === null) : weekResult(story, mine) === null;
  if (nothing) return null;
  return (
    <ShareButton
      label="Share my result"
      load={() => import("./sheets").then((m) => m.WeekSheet)}
      sheet={{ ...props }}
    />
  );
}

function ShareChop({ story }: { readonly story: WeekStory }): JSX.Element | null {
  if (!story.recap.lead) return null;
  return (
    <ShareButton
      label="Share this week"
      load={() => import("./sheets").then((m) => m.ChopSheet)}
      sheet={{ story }}
    />
  );
}
