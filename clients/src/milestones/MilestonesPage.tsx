/**
 * The milestones page (#2219): who is close to a mark, who reached one this week, and
 * this week's birthdays and games against a former club.
 */
import type { ComponentChildren, JSX } from "preact";
import { useState } from "preact/hooks";

import type { MilestoneMark, MilestonePlayer, Milestones } from "../core/api.gen";
import { PageHeader } from "../site/PageHeader";
import { NO_CONNECTION, OUR_SIDE, Problem } from "../site/Problem";
import { Skeleton } from "../site/Skeleton";
import { PlayerOpener, TapName } from "../player/Tap";
import { PlayerMeta } from "../ui/PlayerMeta";
import { PlayerPic } from "../ui/PlayerPic";
import { SiteFooter } from "../ui/SiteNav";
import { reached, sentence, share } from "./words";
import { keyOf, type Yours } from "./yours-key";

export const HEADING = "Milestones";
export const LINE = "Who is close to a round number, or to passing their own best season.";
export const WINK = "Fun to know. It doesn't change our numbers.";
export const OVER = "The regular season is over. Milestones are back in September.";
export const NONE = "Nobody is close to a mark yet.";
/** Rows of a list shown before "Show all". */
export const FIRST = 20;

function Who(props: {
  readonly player: MilestonePlayer;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { player } = props;
  return (
    <li class="oms-row">
      <PlayerPic player={player} source="sleeper" size="s" />
      <span class="oms-who">
        <span class="oms-name">
          <b>
            <TapName player={player} />
          </b>{" "}
          <PlayerMeta player={{ ...player, injury: player.injury }} />
        </span>
        {props.children}
      </span>
    </li>
  );
}

function MarkRow({ mark }: { readonly mark: MilestoneMark }): JSX.Element {
  return (
    <Who player={mark.player}>
      <span>{sentence(mark)}</span>
      <span class="oms-bar" data-reached={reached(mark) ? "true" : "false"} aria-hidden="true">
        <span style={{ width: `${share(mark)}%` }} />
      </span>
    </Who>
  );
}

const rowKey = (mark: MilestoneMark): string =>
  `${mark.player.playerId}-${mark.stat}-${mark.kind}-${mark.mark}`;

function Section(props: {
  readonly id: string;
  readonly heading: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <section class="ots-card oms-card" aria-labelledby={props.id}>
      <h2 id={props.id}>{props.heading}</h2>
      {props.children}
    </section>
  );
}

function Marks(props: {
  readonly id: string;
  readonly heading: string;
  readonly marks: readonly MilestoneMark[];
}): JSX.Element | null {
  const [all, setAll] = useState(false);
  const { marks } = props;
  if (marks.length === 0) return null;
  return (
    <Section id={props.id} heading={props.heading}>
      <ul class="oms-list">
        {(all ? marks : marks.slice(0, FIRST)).map((mark) => (
          <MarkRow key={rowKey(mark)} mark={mark} />
        ))}
      </ul>
      {!all && marks.length > FIRST && (
        <button type="button" class="ot-btn oms-more" onClick={() => setAll(true)}>
          Show all {marks.length}
        </button>
      )}
    </Section>
  );
}

const day = (iso: string): string =>
  new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", {
    weekday: "long",
    month: "short",
    day: "numeric",
  });

function AlsoThisWeek({ found }: { readonly found: Milestones }): JSX.Element | null {
  const { birthdays, former } = found;
  if (birthdays.length === 0 && former.length === 0) return null;
  return (
    <Section id="oms-also" heading="Also this week">
      <ul class="oms-list">
        {former.map(({ player, club }) => (
          <Who key={`former-${player.playerId}`} player={player}>
            <span>Plays {club}, a club he used to play for.</span>
          </Who>
        ))}
        {birthdays.map(({ player, on, age }) => (
          <Who key={`born-${player.playerId}`} player={player}>
            <span>
              Turns {age} on {day(on)}.
            </span>
          </Who>
        ))}
      </ul>
    </Section>
  );
}

function Lists(props: { readonly found: Milestones; readonly yours: Yours | null }): JSX.Element {
  const { found, yours } = props;
  if (found.week === null) return <p class="oms-none">{OVER}</p>;
  const mine = yours ? found.marks.filter((m) => yours.keys.has(keyOf(m.player))) : [];
  return (
    <>
      <Marks id="oms-yours" heading="Your players" marks={mine} />
      {found.marks.length === 0 && <p class="oms-none">{NONE}</p>}
      <Marks
        id="oms-close"
        heading="Close to a mark"
        marks={found.marks.filter((m) => !reached(m))}
      />
      <Marks id="oms-reached" heading="Reached this week" marks={found.marks.filter(reached)} />
      <AlsoThisWeek found={found} />
    </>
  );
}

export function MilestonesPage(props: {
  readonly found: Milestones | null;
  /** The numbers were asked for and did not come. */
  readonly missing: boolean;
  readonly onRetry?: () => void;
  readonly yours: Yours | null;
}): JSX.Element {
  const { found, missing, yours } = props;
  return (
    <PlayerOpener platform="sleeper">
      <div class="ots-frame">
        <PageHeader page={null} heading={HEADING} line={LINE} help="milestones" />
        <div class="ots-page">
          <p class="oms-wink">{WINK}</p>
          {found !== null ? (
            <Lists found={found} yours={yours} />
          ) : missing ? (
            <Problem
              page
              what="the milestones"
              message={navigator.onLine ? OUR_SIDE : NO_CONNECTION}
              onRetry={props.onRetry}
            />
          ) : (
            <Skeleton shape="rows" />
          )}
          {/* Not under the grey shapes: the list would push it off the screen. */}
          {(found !== null || missing) && (
            <details class="ots-card oms-fold">
              <summary>How this works</summary>
              <p>
                Regular season only, from Sleeper's stats. A mark is listed when a player is within
                two of their average games of it, or one touchdown away. Before week 12, a season
                mark is shown only as the pace a player is on.
              </p>
              <p>
                Career numbers and best seasons are counted from 2009 on, so a player who started
                earlier has none here.
              </p>
            </details>
          )}
        </div>
        <SiteFooter from="milestones" />
      </div>
    </PlayerOpener>
  );
}
