/** The "Week recap" tab. Its code loads only when the tab is opened, so the League page
 * keeps its weight (`npm run check:weight`). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Loading } from "./Loading";
import { NoLeague, useChosenLeague } from "./Moves";
import { STORY_CSS } from "./story.styles";
import type { LeagueTab, TabProps } from "./types";

type StoryModule = typeof import("./Story");

function StoryPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  const [code, setCode] = useState<StoryModule | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    import("./Story").then(
      (m) => live && setCode(m),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, []);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={props.platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  if (failed)
    return (
      <p class="otd-problem" role="alert">
        Couldn't load this page. Reload and try again.
      </p>
    );
  if (code === null) return <Loading>Reading last week's games…</Loading>;
  return (
    <code.Story
      serverUrl={props.serverUrl}
      fetch={props.fetch}
      token={props.token}
      platform={props.platform}
      leagueId={leagueId}
    />
  );
}

export const storyTab: LeagueTab = {
  id: "week-recap",
  label: "Week recap",
  needsOpponents: false,
  panel: (props) => <StoryPanel {...props} />,
  css: STORY_CSS,
};
