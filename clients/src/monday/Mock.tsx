/** One Monday's draft: your team, what changed, the whole board and the weeks before. */
import type { JSX } from "preact";
import { useMemo, useRef, useState } from "preact/hooks";

import type { MondayDraftOut, MondayOut } from "../core/api.gen";
import type { Client } from "../practice/load";
import { ShareButton } from "../share/OpenShare";
import { About } from "../site/About";
import { practiceHref } from "../site/practice-link";
import { DraftGrid } from "../ui/DraftBoard";
import { Changed } from "./Changed";
import type { League } from "./load";
import {
  boardPicks,
  dayOf,
  headline,
  nameOf,
  nextWords,
  orderWords,
  pointsWords,
  teamRows,
} from "./model";
import { TeamList } from "./TeamList";
import { Weekly } from "./Weekly";

export interface MockProps {
  readonly client: Client;
  readonly league: League;
  /** The league's name, for the picture when the person asks for it. */
  readonly name: string;
  readonly got: MondayOut;
  readonly draft: MondayDraftOut;
  readonly onWeek: (week: string) => void;
}

export function Mock(props: MockProps): JSX.Element {
  const { got, draft, league } = props;
  return (
    <>
      <Weeks weeks={got.weeks} shown={draft.week} onWeek={props.onWeek} />
      <div class="omo-top">
        <section class="ots-card" aria-labelledby="omo-team">
          <h2 id="omo-team">If you drafted on {dayOf(draft.week)}</h2>
          <p class="omo-lead" role="status">
            {headline(got)}
          </p>
          <TeamList draft={draft} rows={teamRows(draft, draft.me, got.changes)} />
          <p class="omo-actions">
            <a class="ot-btn" data-kind="primary" href={practiceHref(league.platform, league.id)}>
              Practice from here
            </a>
            <ShareButton
              load={() => import("../share/MondaySheet").then((m) => m.MondaySheet)}
              sheet={{ draft, league: props.name }}
              label="Share my team"
            />
          </p>
        </section>
        <div class="omo-side">
          <Changed
            client={props.client}
            draft={draft}
            changes={got.changes}
            newest={draft.week === got.weeks[0]}
          />
          <Facts got={got} draft={draft} />
        </div>
      </div>
      <Whole draft={draft} />
      {got.weeks.length > 1 && <Weekly client={props.client} league={league} draft={draft} />}
    </>
  );
}

/** The Mondays kept, newest first. */
function Weeks(props: {
  readonly weeks: readonly string[];
  readonly shown: string;
  readonly onWeek: (week: string) => void;
}): JSX.Element | null {
  if (props.weeks.length < 2) return null;
  return (
    <div class="ot-chips omo-weeks" role="group" aria-label="Mondays">
      {props.weeks.map((week) => (
        <button
          type="button"
          key={week}
          aria-pressed={week === props.shown}
          onClick={() => props.onWeek(week)}
        >
          {dayOf(week)}
        </button>
      ))}
    </div>
  );
}

/** What this draft went by, said once. */
function Facts(props: { readonly got: MondayOut; readonly draft: MondayDraftOut }): JSX.Element {
  const { draft, got } = props;
  const lines = [orderWords(draft), pointsWords(draft), nextWords(got.nextPlay)].filter(Boolean);
  return (
    <section class="ots-card omo-facts" aria-labelledby="omo-facts">
      <h2 id="omo-facts">One draft out of many</h2>
      <p>Your real draft will go another way. This one shows what the week's news does to it.</p>
      {lines.map((line) => (
        <p key={line}>{line}</p>
      ))}
      {draft.leftOut.length > 0 && (
        <About label="What this draft leaves out">
          {draft.leftOut.map((note) => (
            <p key={note}>{note}</p>
          ))}
        </About>
      )}
    </section>
  );
}

/** The board, and under it the picks of the team whose name was pressed. */
function Whole({ draft }: { readonly draft: MondayDraftOut }): JSX.Element {
  const [team, setTeam] = useState<string | null>(null);
  const list = useRef<HTMLElement>(null);
  const picks = useMemo(() => boardPicks(draft), [draft]);
  const me = draft.seats.find((s) => s.team === draft.me);
  const show = (slot: number): void => {
    setTeam(draft.seats.find((s) => s.slot === slot)?.team ?? null);
    requestAnimationFrame(() => {
      list.current?.scrollIntoView({ block: "nearest" });
      list.current?.focus({ preventScroll: true });
    });
  };
  return (
    <>
      <section class="ots-card omo-board" aria-labelledby="omo-board">
        <h2 id="omo-board">The whole draft</h2>
        <p class="omo-note">Press a player for his page, or a team's name for its picks.</p>
        <DraftGrid
          teams={draft.seats}
          rounds={draft.rounds}
          slot={me?.slot ?? null}
          clock={null}
          auction={false}
          picks={picks}
          onTeam={show}
          traded={(pick) =>
            pick.manager.draftSlot === pick.draftSlot
              ? null
              : {
                  name: nameOf(draft, pick.manager.platformId),
                  mine: pick.manager.platformId === draft.me,
                }
          }
        />
      </section>
      {team !== null && (
        <section class="ots-card omo-other" aria-labelledby="omo-other" tabIndex={-1} ref={list}>
          <h2 id="omo-other">{team === draft.me ? "Your team" : nameOf(draft, team)}</h2>
          <TeamList draft={draft} rows={teamRows(draft, team, null)} />
        </section>
      )}
    </>
  );
}
