/** The player view in a draft (#3150): what the page already holds of him, and the way to
 * take him. */
import type { JSX } from "preact";
import { useContext, useState } from "preact/hooks";

import { byeOf, type ByeList } from "../core/byes";
import { percent } from "../core/format";
import { bareId } from "../core/player-id";
import { tagOf, type PlayerTag } from "../core/tags";
import { STAR_TAG } from "../core/my-list";
import { WEB_TAG_WORDS } from "../core/web-tags";
import { StarContext, TagsContext } from "../ui/tags";
import type { PanelView } from "../core/view";
import { useDraftNow, type DraftNow } from "./draft-now";
import { DraftLater, type AskFrom } from "./DraftLater";
import { useLeavePlayer, type Fact } from "./Tap";

/** What the row he stands in holds; each list's row has some of these. */
export type Row = Partial<{
  projectedPoints: number;
  adp: number;
  price: number;
  bidUpTo: number;
  chance: number | null;
  next: number;
  role: string;
  injury: { readonly tag: string } | null;
}>;

export interface DraftPlayer {
  readonly playerId: string;
  readonly name: string;
  readonly team: string | null;
  readonly position: string | null;
}

interface Given {
  readonly player: DraftPlayer;
  readonly row: Row;
  readonly byes: ByeList | null;
}

/** The chance he lasts, from his row or, when others are picking, from the odds. */
function lasts(row: Row, id: string, now: DraftNow | null): Fact | null {
  const report = now?.state.report;
  const odds = report && !report.onTheClock ? report.players.find((p) => p.playerId === id) : null;
  const chance = row.chance ?? row.next ?? odds?.pNext ?? null;
  if (chance === null) return null;
  const label = now?.view.advice.oddsLabel ?? "There at your pick";
  return { name: label, value: percent(chance) };
}

/** His bye, and which of the person's starters are off the same week. */
function bye({ player, byes }: Given, view: PanelView | undefined): Fact | null {
  const me = view?.me;
  if (!me || me.rookie) return null;
  const week = byeOf(byes, me.season, player.team);
  if (week === null) return null;
  const same = me.sheet.rows
    .filter((r) => r.name !== null && r.name !== player.name)
    .filter((r) => byeOf(byes, me.season, r.nflTeam) === week)
    .map((r) => r.name);
  const under = same.length === 0 ? undefined : `also off: ${same.join(", ")}`;
  return { name: "Bye", value: `Week ${week}`, under };
}

export function draftFacts(given: Given, now: DraftNow | null): readonly Fact[] {
  const { player, row } = given;
  const id = bareId(player.playerId);
  const option = now?.state.advice?.advice.advice.options.find((o) => bareId(o.playerId) === id);
  const usual = row.adp ?? now?.state.report?.players.find((p) => p.playerId === id)?.adp;
  const points = row.projectedPoints ?? option?.points;
  return [
    points === undefined ? null : { name: "Projected", value: points.toFixed(1), under: "points" },
    bye(given, now?.view),
    usual === undefined ? null : { name: "Usual pick", value: usual.toFixed(1) },
    lasts(row, id, now),
    row.price === undefined ? null : { name: "Likely price", value: `$${row.price}` },
    row.bidUpTo === undefined ? null : { name: "Bid up to", value: `$${row.bidUpTo}` },
    row.role ? { name: "On your team", value: row.role } : null,
  ].filter((fact): fact is Fact => fact !== null);
}

/** "Just taken by Pat's Team" when he went while the view was open. */
function takenBy(view: PanelView | undefined, playerId: string): string | null {
  if (view === undefined) return null;
  const id = bareId(playerId);
  const gone = view.finder.taken.find((g) => bareId(g.key ?? g.playerId) === id);
  if (gone === undefined && !view.finder.takenIds.has(playerId)) return null;
  return gone === undefined ? "Just taken." : `Just taken by ${gone.by.split(",")[0]}.`;
}

function CopyName({ name }: { readonly name: string }): JSX.Element {
  const [said, setSaid] = useState("Copy name");
  const copy = (): void => {
    void Promise.resolve()
      .then(() => navigator.clipboard.writeText(name))
      .then(
        () => setSaid("Copied"),
        () => setSaid("Couldn't copy"),
      );
  };
  return (
    <button type="button" class="ot-btn" aria-live="polite" onClick={copy}>
      {said}
    </button>
  );
}

/** At the foot of the view and always in sight: take him, or copy his name for the room. */
function Way({ player }: { readonly player: DraftPlayer }): JSX.Element | null {
  const now = useDraftNow();
  const leave = useLeavePlayer();
  const gone = takenBy(now?.view, player.playerId);
  if (gone !== null) {
    return (
      <p class="otv-take" role="status">
        {gone}
      </p>
    );
  }
  if (now?.practice !== true) {
    return (
      <p class="otv-take">
        <CopyName name={player.name} />
      </p>
    );
  }
  const { take } = now;
  if (take === undefined) return null;
  return (
    <p class="otv-take">
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        onClick={() => {
          take(player.playerId);
          leave();
        }}
      >
        Draft {player.name}
      </button>
    </p>
  );
}

/** His tag and note; a plain "On my list" is what the star by his name already says. */
function said(tag: PlayerTag | undefined, starred: boolean): string | null {
  if (tag === undefined || (tag.tag === null && tag.note === "")) return null;
  if (starred && tag.tag === STAR_TAG && tag.note === "") return null;
  const words = tag.tag === null ? "Note" : WEB_TAG_WORDS[tag.tag];
  return tag.note === "" ? words : `${words}: ${tag.note}`;
}

export function DraftFacts(
  props: Given & {
    /** How to ask for what comes once the view is open; left out, nothing is asked. */
    readonly from?: AskFrom | undefined;
  },
): JSX.Element {
  const now = useDraftNow();
  const facts = draftFacts(props, now);
  const tag = tagOf(useContext(TagsContext), props.player.playerId);
  const note = said(tag, useContext(StarContext) !== null);
  return (
    <>
      {facts.length > 0 && (
        <dl class="otv-tiles">
          {facts.map((fact) => (
            <div class="otv-tile" key={fact.name}>
              <dt>{fact.name}</dt>
              <dd>
                <strong>{fact.value}</strong>{" "}
                {fact.under !== undefined && <span>{fact.under}</span>}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {note !== null && <p class="otv-note">{note}</p>}
      {props.from !== undefined && (
        <DraftLater
          from={props.from}
          playerId={props.player.playerId}
          position={props.player.position}
        />
      )}
      <Way player={props.player} />
    </>
  );
}
