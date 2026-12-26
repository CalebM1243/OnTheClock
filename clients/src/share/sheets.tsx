/** The two sheets: what each card asks before it is drawn. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { PlayoffOdds, RivalriesOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { teamLabel } from "../league/names";
import { rivals, type VersusRow } from "../league/rivalry";
import { rivalryCard, startOpponent } from "./rivalry-card";
import { ShareSheet } from "./ShareSheet";
import { titleCard, titleData, type TitleData } from "./title-card";

export const LEAVE_OUT_KEY = "ontheclock.share.leave-out.v1";

function useLeaveOut(storage: TextStore): readonly [boolean, (on: boolean) => void] {
  const [on, setOn] = useState(() => {
    try {
      return storage.getItem(LEAVE_OUT_KEY) === "1";
    } catch {
      return false; // blocked storage
    }
  });
  const change = (next: boolean): void => {
    setOn(next); // the picture first: it must never show a name the switch says is left out
    try {
      storage.setItem(LEAVE_OUT_KEY, next ? "1" : "0");
    } catch {
      // Full or blocked storage: it holds for this visit.
    }
  };
  return [on, change];
}

function LeaveOutSwitch(props: {
  readonly on: boolean;
  readonly onChange: (on: boolean) => void;
}): JSX.Element {
  return (
    <label>
      Leave out the other team's name
      <input
        type="checkbox"
        checked={props.on}
        onChange={(e) => props.onChange(e.currentTarget.checked)}
      />
    </label>
  );
}

export function RivalrySheet(props: {
  readonly data: RivalriesOut;
  readonly team: number;
  readonly rows: readonly VersusRow[];
  readonly storage: TextStore;
  readonly onClose: () => void;
}): JSX.Element | null {
  const { data, team, rows, storage } = props;
  const [against, setAgainst] = useState(() => startOpponent(rows));
  const [leaveOut, setLeaveOut] = useLeaveOut(storage);
  const row = rivals(rows).find((r) => r.opponent === against);
  const card = useMemo(
    () =>
      row === undefined
        ? null
        : rivalryCard({ row, team, names: data.teamNames, seasons: data.seasons, leaveOut }),
    [row?.opponent, team, data, leaveOut],
  );
  if (card === null) return null;
  return (
    <ShareSheet card={card} onClose={props.onClose}>
      <label>
        Against
        <select value={String(against)} onChange={(e) => setAgainst(Number(e.currentTarget.value))}>
          {rivals(rows).map((r) => (
            <option key={r.opponent} value={String(r.opponent)}>
              {teamLabel(data.teamNames, r.opponent)}
            </option>
          ))}
        </select>
      </label>
      <LeaveOutSwitch on={leaveOut} onChange={setLeaveOut} />
    </ShareSheet>
  );
}

function Titled(props: { readonly data: TitleData; readonly onClose: () => void }): JSX.Element {
  const card = useMemo(() => titleCard(props.data), [JSON.stringify(props.data)]);
  return <ShareSheet card={card} onClose={props.onClose} />;
}

export function ChanceSheet(props: {
  readonly odds: PlayoffOdds;
  readonly team: number;
  readonly onClose: () => void;
}): JSX.Element | null {
  const data = titleData(props.odds, props.team);
  return data === null ? null : <Titled data={data} onClose={props.onClose} />;
}
