/**
 * Season preview (issue #2714): each team's chances from the rosters as drafted, until week
 * 1 kicks off; after that what was said then, beside where each team stands now.
 */
import type { ComponentProps, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PreviewSeat, PreviewTeamOut, SeasonPreviewOut } from "../core/api.gen";
import { PlayerOpener, Tap } from "../player/Tap";
import { ShareSeasonPreview } from "../share/ShareSeasonPreview";
import { Empty } from "../site/Empty";
import { Problem } from "../site/Problem";
import { TeamDisc } from "../site/TeamDisc";
import { Pic } from "../ui/pics";
import { seatName } from "./cover";
import { chosenLeague } from "./load";
import { Loading } from "./Loading";
import { meta } from "./more-meta";
import { NoLeague, useChosenLeague } from "./Moves";
import { NeedsKey } from "./NeedsKey";
import { loadPreview, type LoadedPreview } from "./season-preview-load";
import {
  closestGame,
  finishText,
  inOrder,
  percent,
  PLAINLY,
  recordNow,
} from "./season-preview-words";
import { SpotName } from "./slot-name";
import { Stale } from "./Stale";
import type { LeagueTab, TabProps } from "./types";

type LeagueProps = TabProps & { readonly leagueId: string; readonly username: string };

function usePreview(props: LeagueProps) {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const [loaded, setLoaded] = useState<LoadedPreview | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadPreview(fetch, serverUrl, token, platform, leagueId, username).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  return { loaded, retry: () => setAttempt((n) => n + 1) };
}

function League(props: LeagueProps): JSX.Element {
  const { loaded, retry } = usePreview(props);
  if (loaded === null) return <Loading shape="rows">Playing your season…</Loading>;
  if (loaded.kind === "needs-key") return <NeedsKey wrongKey={loaded.wrongKey} />;
  if (loaded.kind === "stale") return <Stale message={loaded.message} />;
  if (loaded.kind === "none") {
    return (
      <Empty heading="No preview for this league yet" headingId="otsp-title">
        {loaded.message}
      </Empty>
    );
  }
  if (loaded.kind !== "ok") {
    return <Problem page what="the season preview" message={loaded.message} onRetry={retry} />;
  }
  const { serverUrl, fetch, storage, token, platform, leagueId, username } = props;
  // With its storage the view asks this league by its own numbers.
  const source = { serverUrl, fetch, storage, token, platform, leagueId, username };
  return <Preview preview={loaded.preview} source={source} />;
}

function Seat(props: { readonly seat: PreviewSeat; readonly teams: number }): JSX.Element {
  const { seat } = props;
  // Whose number it is comes with it: "sleeper:4046", or "espn:3139477" in an ESPN league.
  const id = seat.playerId?.replace(/^(?:sleeper|espn):/, "");
  const bySleeperId = seat.playerId?.startsWith("espn:") !== true;
  const player =
    id === undefined || !seat.playerName
      ? null
      : {
          playerId: id,
          name: seat.playerName,
          position: seat.position,
          team: seat.club,
          bySleeperId,
        };
  return (
    <li>
      <span class="otsp-slot">
        <SpotName label={seat.label} />
      </span>
      {player === null ? (
        <span class="otsp-pic" aria-hidden="true" />
      ) : (
        <Tap alone player={player} pic={<Pic player={player} size="s" />} />
      )}
      <span class="otsp-player">{seat.playerName ?? "From waivers"}</span>
      <span class="otsp-rank">
        {seat.leagueRank} of {props.teams}
      </span>
    </li>
  );
}

function Detail(props: {
  readonly team: PreviewTeamOut;
  readonly preview: SeasonPreviewOut;
}): JSX.Element {
  const { team, preview } = props;
  const rival = preview.teams.find((t) => t.team === team.opponent);
  const teams = preview.teams.length;
  return (
    <div class="otsp-detail">
      <p>
        Usual finish: {finishText(team)}.
        {team.strongest && team.weakest && team.strongest !== team.weakest
          ? ` Strongest at ${seatName(team.strongest)}, weakest at ${seatName(team.weakest)}.`
          : ""}
        {rival === undefined ? "" : ` Week 1 is against ${rival.name}.`}
        {team.title === null ? "" : ` Title: ${percent(team.title)}.`}
        {team.bye === null ? "" : ` First round off: ${percent(team.bye)}.`}
      </p>
      <ul
        class="otsp-lineup"
        aria-label={`${team.name}'s best lineup, with its place at each spot`}
      >
        {team.lineup.map((seat) => (
          <Seat key={seat.label} seat={seat} teams={teams} />
        ))}
      </ul>
    </div>
  );
}

function Row(props: {
  readonly team: PreviewTeamOut;
  readonly preview: SeasonPreviewOut;
  readonly open: boolean;
  readonly onPress: () => void;
}): JSX.Element {
  const { team, preview, open } = props;
  const mine = team.team === preview.myTeam;
  return (
    <li data-mine={mine ? "" : undefined}>
      <button type="button" class="otsp-row" aria-expanded={open} onClick={props.onPress}>
        <TeamDisc team={team.team} name={team.name} mine={mine} size="s" />
        <span class="otsp-name">{team.name}</span>
        <span class="otsp-chance">{team.playoffs === null ? "" : percent(team.playoffs)}</span>
        {team.playoffs === null ? null : (
          <span class="otsp-bar" aria-hidden="true">
            <span style={{ width: `${Math.round(team.playoffs * 100)}%` }} />
          </span>
        )}
        <span class="otsp-wins">
          {team.wins} projected wins
          {preview.frozen ? `, now ${recordNow(team)}` : ""}
        </span>
      </button>
      {open && <Detail team={team} preview={preview} />}
    </li>
  );
}

function Preview(props: {
  readonly preview: SeasonPreviewOut;
  readonly source: Omit<ComponentProps<typeof PlayerOpener>, "children" | "noPeek">;
}): JSX.Element {
  const { preview, source } = props;
  const [open, setOpen] = useState<number | null>(preview.myTeam ?? null);
  const game = preview.frozen ? null : closestGame(preview.teams);
  return (
    <PlayerOpener {...source}>
      <div class="otl-page otsp">
        <section class="ots-card otl-leadcard" aria-labelledby="otsp-title">
          <h2 id="otsp-title" data-page-heading>
            {preview.frozen ? "What we said before the season" : "How your season looks"}
          </h2>
          <p class="otl-note">{PLAINLY}</p>
          {game !== null && (
            <p>
              The closest game of week 1: {game[0].name} against {game[1].name}.
            </p>
          )}
          <p class="otl-note">
            {preview.playoffTeams === null
              ? "Ordered by projected wins."
              : `The bars are each team's chance of the playoffs (${preview.playoffTeams} teams get in).`}
          </p>
          <ol class="otsp-teams">
            {inOrder(preview).map((team) => (
              <Row
                key={team.team}
                team={team}
                preview={preview}
                open={open === team.team}
                onPress={() => setOpen(open === team.team ? null : team.team)}
              />
            ))}
          </ol>
          <ShareSeasonPreview preview={preview} />
        </section>
      </div>
    </PlayerOpener>
  );
}

function PreviewPanel(props: TabProps): JSX.Element {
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
  if (props.platform === "yahoo") {
    return (
      <Empty heading="Sleeper and ESPN leagues only" headingId="otsp-yahoo">
        Yahoo's rosters aren't read for this page.
      </Empty>
    );
  }
  const username = chosenLeague(props.storage, props.platform)?.username ?? "";
  return <League {...props} leagueId={leagueId} username={username} />;
}

export const seasonPreviewTab: LeagueTab = {
  ...meta("season-preview"),
  panel: (props) => <PreviewPanel {...props} />,
};
