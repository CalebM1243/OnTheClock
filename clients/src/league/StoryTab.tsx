/** The "Week recap" page under More. */
import type { JSX } from "preact";

import { usernameFor } from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { MORE } from "./more-meta";
import { Story } from "./Story";
import { STORY_CSS } from "./story.styles";
import type { LeagueTab, TabProps } from "./types";

function StoryPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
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
  return (
    <Story
      serverUrl={props.serverUrl}
      fetch={props.fetch}
      token={props.token}
      platform={props.platform}
      leagueId={leagueId}
      username={usernameFor(props.storage, leagueId)}
      storage={props.storage}
      onOpenTab={props.onOpenTab}
    />
  );
}

export const storyTab: LeagueTab = {
  ...MORE.story,
  panel: (props) => <StoryPanel {...props} />,
  css: STORY_CSS,
};
