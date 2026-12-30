/** The draft spot for one practice draft: chosen above Start on the first screen (buttons,
 * SpotButtons.tsx) and beside "Draft again" at the end (the short list here). It counts for that draft only; "Your league" keeps its own. */
import type { JSX } from "preact";
import { useCallback, useEffect, useRef, useState } from "preact/hooks";

/** No spot asked for: drawn at random, or in a league the league's own. */
export const NO_SPOT = 0;

/** The list of spots. The saved one comes first under its own heading, so the closed list
 * still reads "Spot 3"; without a league the last line draws one at random. */
export function SpotChoice(props: {
  readonly teams: number;
  readonly value: number;
  readonly grades: ReadonlyMap<number, string>;
  /** In a league, what "no spot asked" means: the league's own. */
  readonly inLeague: boolean;
  /** The spot saved in "Your league" (none, or 0, when it isn't known). */
  readonly saved?: number;
  readonly onChange: (slot: number) => void;
}): JSX.Element {
  const { teams, grades, inLeague } = props;
  const saved = props.saved !== undefined && props.saved <= teams ? props.saved : NO_SPOT;
  const line = (spot: number): JSX.Element => {
    const grade = grades.get(spot);
    return (
      <option key={spot} value={String(spot)}>
        {grade === undefined ? `Spot ${spot}` : `Spot ${spot} (last time ${grade})`}
      </option>
    );
  };
  const others = Array.from({ length: teams }, (_, i) => i + 1).filter((spot) => spot !== saved);
  const none = String(NO_SPOT);
  return (
    <label class="otp-pick-spot">
      Draft spot
      <select
        value={String(props.value)}
        onChange={(event) => props.onChange(Number(event.currentTarget.value))}
      >
        {saved !== NO_SPOT ? (
          <>
            <optgroup label="Your league's spot">{line(saved)}</optgroup>
            <optgroup label="Another spot">{others.map(line)}</optgroup>
          </>
        ) : (
          <>
            {inLeague ? <option value={none}>Same as league</option> : null}
            {others.map(line)}
          </>
        )}
        {inLeague ? null : <option value={none}>Random spot</option>}
      </select>
    </label>
  );
}

/** A draft whose spot can be chosen: how many teams, and in a league, "no spot" is its own. */
export interface SpotRoom {
  readonly teams: number;
  readonly inLeague: boolean;
  /** The order is the same every round. */
  readonly linear?: boolean | undefined;
  /** Entered by hand, the spot is a fact about the real room: there is no random one. */
  readonly byHand?: boolean | undefined;
  /** By hand in a league, its own draft order names the spot: shown, not chosen. */
  readonly fixed?: boolean | undefined;
}

/** What the setup form offers now, for the drawn board beside it (which draws a spot that is
 * fixed, and lets the others be chosen). */
export interface SpotOffer {
  readonly teams: number;
  readonly linear: boolean;
  readonly value: number;
  readonly choose: ((slot: number) => void) | null;
}

/** The spot chosen on the setup form. Until one is chosen it is the saved one (`saved`, 0 when
 * not known); another league or another saved spot starts
 * over. A spot the draft has no team for counts as none. */
export function useSpot(props: {
  readonly room: SpotRoom | null;
  readonly saved: number;
  /** The league practiced in. */
  readonly where: string;
  /** What was chosen before a trip to sign in. */
  readonly back: number | null;
  readonly onOffer?: ((offer: SpotOffer | null) => void) | undefined;
  /** Told a spot chosen by hand, to be saved in "Your league". */
  readonly onSave?: ((slot: number) => void) | undefined;
}): {
  readonly chosen: number | null;
  readonly value: number;
  readonly choose: (slot: number) => void;
} {
  const { room, saved, onOffer } = props;
  const [chosen, setChosen] = useState<number | null>(props.back);
  const league = `${props.where} ${saved}`;
  const before = useRef(league);
  useEffect(() => {
    if (before.current === league) return;
    before.current = league;
    setChosen(null);
  }, [league]);
  const wanted = chosen ?? saved;
  const value = room !== null && wanted <= room.teams ? wanted : NO_SPOT;
  const teams = room?.teams ?? null;
  const linear = room?.linear === true;
  const fixed = room?.fixed === true;
  const save = useRef(props.onSave);
  save.current = props.onSave;
  const choose = useCallback((slot: number) => {
    setChosen(slot);
    save.current?.(slot);
  }, []);
  useEffect(() => {
    onOffer?.(teams === null ? null : { teams, linear, value, choose: fixed ? null : choose });
  }, [onOffer, teams, linear, fixed, value, choose]);
  return { chosen, value, choose };
}
