/** "Your 2026 in one minute" (issue #3049): the card at the top of the Off-season tab. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { InjuryTeamOut, PlayoffOdds, TransactionCard } from "../core/api.gen";
import { loadInjuries } from "./injury-load";
import { GoalList } from "./GoalCards";
import { Icon } from "../site/Icon";
import { loadChoice } from "./load";
import { meta, type MoreId } from "./more-meta";
import { gapHeadline, gapOf, luckLine, type Part, type PartId } from "./season-gap";
import type { TabProps } from "./types";

const signed = (value: number): string => (value > 0 ? `+${value}` : String(value));

/** Your team in the injury files: only asked once the card has something to show. */
function useInjured(
  props: TabProps,
  leagueId: string | null,
  team: number | null,
): InjuryTeamOut | null {
  const { serverUrl, fetch, token, platform, storage } = props;
  const [found, setFound] = useState<InjuryTeamOut | null>(null);
  useEffect(() => {
    setFound(null);
    if (leagueId === null || team === null) return undefined;
    let live = true;
    const username = loadChoice(storage)?.username ?? "";
    void loadInjuries(fetch, serverUrl, token, platform, leagueId, username).then((got) => {
      if (live && got.kind === "ok") setFound(got.luck.teams.find((t) => t.team === team) ?? null);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId, team]);
  return found;
}

/** The page that tells a part whole. */
const PAGES: Readonly<Record<PartId, MoreId>> = {
  drafted: "draft",
  kept: "built",
  before: "built",
  added: "moves",
  traded: "moves",
  lineups: "regret",
};

type Open = ((id: string) => void) | undefined;

function Row({ part, onOpen }: { readonly part: Part; readonly onOpen: Open }): JSX.Element {
  const tone = part.points < 0 ? "bad" : part.points > 0 ? "good" : "flat";
  const inside = (
    <>
      <span class="otl-gap-name">
        <strong>{part.name}</strong>
        <small>{part.stood}</small>
      </span>
      <strong class="otl-gap-points" data-tone={tone}>
        {signed(part.points)}
      </strong>
      {onOpen !== undefined && (
        <span class="otl-menu-go">
          <Icon name="chevron-right" />
        </span>
      )}
      {part.note !== null && <span class="otl-gap-note">{part.note}</span>}
    </>
  );
  if (onOpen === undefined) return <li>{inside}</li>;
  return (
    <li class="otl-gap-go">
      <button type="button" onClick={() => onOpen(meta(PAGES[part.id]).id)}>
        {inside}
      </button>
    </li>
  );
}

export function SeasonGap(
  props: TabProps & {
    readonly leagueId: string | null;
    readonly odds: PlayoffOdds | null;
    readonly card: TransactionCard | null;
    readonly champion: number | null;
    readonly onOpen?: (id: string) => void;
  },
): JSX.Element | null {
  const { odds, card, champion, onOpen } = props;
  const found = gapOf(odds, card, champion);
  const team = found === null ? null : (odds?.mine ?? card?.mine ?? null);
  const injured = useInjured(props, props.leagueId, team);
  const gap = gapOf(odds, card, champion, injured);
  if (gap === null) return null;
  const luck = luckLine(gap);
  return (
    <section class="ots-card otl-gap" aria-labelledby="otl-gap-title">
      <h2 id="otl-gap-title">{`Your ${gap.season ?? "season"} in one minute`}</h2>
      <p class="otl-gap-head">{gapHeadline(gap)}</p>
      {luck !== null &&
        (onOpen === undefined ? (
          <p>{luck}</p>
        ) : (
          <button type="button" class="otl-gap-luck" onClick={() => onOpen(meta("luck").id)}>
            {luck} <Icon name="chevron-right" size={16} />
          </button>
        ))}
      <p class="otl-gap-what">
        Points your starters scored in the regular season, kickers and defenses included, less
        theirs.
      </p>
      <ul>
        {gap.parts.map((part) => (
          <Row key={part.id} part={part} onOpen={onOpen} />
        ))}
      </ul>
      {props.leagueId !== null && card !== null && team !== null && (
        <GoalList {...props} leagueId={props.leagueId} card={card} team={team} />
      )}
    </section>
  );
}
