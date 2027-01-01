/** The Season recap once the season is over (issue #3178): how yours ended, your awards, the
 * league's, then the way to every other page about the season. */
import type { ComponentChildren, JSX } from "preact";

import { SeasonCardsLink } from "../season/SeasonCardsLink";
import { ShareSeason } from "../share/ShareSeason";
import { TeamDisc } from "../site/TeamDisc";
import { AwardCard, AwardGrid, HindsightNote, marked, YourAwards } from "./AwardCards";
import type { Platform } from "./load";
import { OFF_SEASON_CSS } from "./off-season.styles";
import { PageRow } from "./PageRow";
import { HOW_IT_ENDED, moreOfSeason, myEnd, type MoreRow } from "./recap-end";
import { buildAwards, recapText, type RecapInput } from "./recap-text";
import { seasonResult } from "./season-result";
import { Figure } from "./TeamRow";

function HowItEnded(props: { readonly input: RecapInput; readonly you: number }): JSX.Element {
  const { input, you } = props;
  const end = myEnd(input, you);
  return (
    <div class="ots-card otl-leadcard otl-off-lead">
      <div class="otl-half-team">
        <TeamDisc team={end.team} name={end.name} mine size="l" />
        <span class="otl-team-words">
          <span class="otl-kicker">{end.name}</span>
          <strong class="otl-off-finish">{end.finish}</strong>
          {end.place !== null && <span class="otl-team-sub">{end.place}</span>}
        </span>
        {end.record !== null && <Figure under="record">{end.record}</Figure>}
      </div>
      {end.line !== null && <p>{end.line}</p>}
      <SeasonCardsLink input={input} you={you} />
    </div>
  );
}

function More(props: {
  readonly rows: readonly MoreRow[];
  readonly onOpen: ((tab: string) => void) | undefined;
}): JSX.Element {
  const { rows, onOpen } = props;
  return (
    <section class="ots-card otl-menu" aria-labelledby="otr-more-title">
      <h2 id="otr-more-title">More of this season</h2>
      <ul>
        {rows.map(({ icon, name, about, tab, href, figure }) => (
          <PageRow
            key={name}
            {...{ icon, name, about }}
            {...(tab !== undefined && onOpen !== undefined
              ? { onClick: () => onOpen(tab) }
              : { href: href ?? `#${tab}` })}
            {...(figure === undefined
              ? {}
              : { figure: <Figure under={figure.under}>{figure.text}</Figure> })}
          />
        ))}
      </ul>
    </section>
  );
}

export function RecapEnd(props: {
  readonly input: RecapInput;
  readonly you: number | null | undefined;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly onOpenTab?: ((tab: string) => void) | undefined;
  /** What stands under the awards. */
  readonly children?: ComponentChildren;
}): JSX.Element {
  const { input, platform, leagueId } = props;
  const you = props.you ?? null;
  const awards = buildAwards(input);
  const all = marked(awards, input, you);
  const said = all.filter((a) => you === null || a.mine === undefined || !HOW_IT_ENDED.has(a.id));
  const mine = said.filter((a) => a.mine !== undefined);
  const others = said.filter((a) => a.mine === undefined);
  // Nobody's own page: the champion leads.
  const lead = you === null ? others[0] : undefined;
  const rest = lead === undefined ? others : others.slice(1);
  const year = input.season === undefined ? "The" : `The ${input.season}`;
  return (
    <>
      <style>{OFF_SEASON_CSS}</style>
      <section class="otl-page otr-recap otl-off" aria-labelledby="otr-title">
        <div class="otl-headline">
          <h2 id="otr-title" data-page-heading>
            {year} season
          </h2>
          {awards.length > 0 && (
            <span class="otr-share">
              <ShareSeason
                result={you === null ? null : seasonResult(input, you)}
                text={recapText(awards)}
              />
            </span>
          )}
        </div>
        {you !== null && <HowItEnded input={input} you={you} />}
        {lead !== undefined && <AwardCard award={lead} lead />}
        {mine.length > 0 && <YourAwards awards={mine} bare />}
        {rest.length > 0 && <h3 class="otr-league">The league's awards</h3>}
        <AwardGrid awards={rest} />
        {props.children}
        <More rows={moreOfSeason({ input, you, platform, leagueId })} onOpen={props.onOpenTab} />
        {awards.length > 0 && <HindsightNote />}
      </section>
    </>
  );
}
