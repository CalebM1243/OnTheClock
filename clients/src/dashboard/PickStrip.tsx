/** The live draft as a line of picks under the clock: the latest ones with their faces, the
 * team that is picking, and who comes after it, up to the person. A pick that lands comes in
 * from the picking team's place and moves the ones before it along, so the eye sees what
 * happened. Drawn over the panel's own words for it ("Just taken: …"), which stay for a
 * screen reader; how many cells show is the stylesheet's choice, from the room there is. */
import type { JSX } from "preact";
import { useLayoutEffect, useMemo, useRef } from "preact/hooks";

import type { DraftPick, DraftSnapshot } from "../core/api.gen";
import { pickLabel } from "../core/format";
import { draftName } from "../core/short-name";
import { teamChoices } from "../core/view";
import { PlayerPic } from "../ui/PlayerPic";
import { nextUp, type NextUp } from "./pick-order";

/** The most of each that a wide screen has room for. */
const TAKEN = 8;
const NEXT = 4;

const SLIDE = { duration: 320, easing: "cubic-bezier(.2, .8, .2, 1)" } as const;

/** Moves the cells along when a later pick than the last one lands: all by one place, so none
 * ever lies over another. Never as the page opens, nor for a pick taken back. */
function useConveyor(latest: number): { current: HTMLSpanElement | null } {
  const box = useRef<HTMLSpanElement | null>(null);
  const was = useRef(latest);
  useLayoutEffect(() => {
    const landed = latest > was.current;
    was.current = latest;
    if (!landed || globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const cells = [...(box.current?.children ?? [])];
    const by = (cells[0]?.getBoundingClientRect().width ?? 0) + 6;
    for (const [at, cell] of cells.entries()) {
      const from: Keyframe = { transform: `translateX(${by}px)` };
      // The new one also fades in: it comes from outside the box.
      cell.animate?.([at === 0 ? { ...from, opacity: 0 } : from, {}], SLIDE);
    }
  }, [latest]);
  return box;
}

function Taken(props: { readonly pick: DraftPick; readonly team: string; readonly mine: boolean }) {
  const { player } = props.pick;
  return (
    <span
      class="otd-strip-cell ot-hue"
      data-pos={player.position ?? undefined}
      data-mine={props.mine ? "" : undefined}
    >
      <PlayerPic
        player={{
          playerId: player.playerKey,
          name: player.name,
          position: player.position,
          team: player.nflTeam,
        }}
        source="sleeper"
        size="s"
      />
      <span class="otd-strip-words">
        <b>{draftName(player.name, player.position)}</b>
        <span>
          <i>{player.position ?? "?"}</i> {props.team}
        </span>
      </span>
    </span>
  );
}

function Up({ next, teams }: { readonly next: NextUp; readonly teams: number }) {
  return (
    <span class="otd-strip-cell otd-strip-next" data-mine={next.mine ? "" : undefined}>
      <span class="otd-strip-words">
        <b>{next.mine ? "You" : next.team}</b>
        <span>{pickLabel(next.pickNo, teams)}</span>
      </span>
    </span>
  );
}

function Strip(props: { readonly snapshot: DraftSnapshot; readonly slot: number | null }) {
  const { snapshot, slot } = props;
  const { settings, slotToManagerId } = snapshot.context;
  const names = new Map(
    teamChoices(snapshot).map((team) => [slotToManagerId[String(team.slot)], team.name]),
  );
  const me = slot === null ? undefined : slotToManagerId[String(slot)];
  const taken = snapshot.picks
    .filter((pick) => !pick.isKeeper)
    .sort((a, b) => b.pickNo - a.pickNo)
    .slice(0, TAKEN);
  const box = useConveyor(taken[0]?.pickNo ?? 0);
  const up = snapshot.status === "drafting" ? snapshot.onTheClock : null;
  return (
    <span class="otd-strip" aria-hidden="true">
      {/* The newest first, drawn from the right: a cell without room drops out whole. */}
      <span class="otd-strip-taken" ref={box}>
        {taken.map((pick) => (
          <Taken
            key={pick.pickNo}
            pick={pick}
            team={names.get(pick.manager.platformId) ?? ""}
            mine={pick.manager.platformId === me}
          />
        ))}
      </span>
      {up === null ? null : (
        <span class="otd-strip-cell otd-strip-now">
          <span class="otd-strip-words">
            <b>{names.get(up.managerId) ?? `Pick ${pickLabel(up.pickNo, settings.teams)}`}</b>
            <span>picking</span>
          </span>
        </span>
      )}
      {up === null ? null : (
        <span class="otd-strip-after">
          {nextUp(snapshot, slot, NEXT).map((next) => (
            <Up key={next.pickNo} next={next} teams={settings.teams} />
          ))}
        </span>
      )}
    </span>
  );
}

/** Drawn once for each board, not at every tick of the clock above it. */
export function PickStrip(props: {
  readonly snapshot: DraftSnapshot;
  readonly slot: number | null;
}): JSX.Element {
  const { snapshot, slot } = props;
  return useMemo(() => <Strip snapshot={snapshot} slot={slot} />, [snapshot, slot]);
}
