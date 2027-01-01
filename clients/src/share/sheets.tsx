/** The sheets: what each card asks before it is drawn. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type {
  SeasonPreviewOut,
  LineupOut,
  MarkOut,
  PlayoffOdds,
  RecordBookOut,
  RivalriesOut,
  TradeAnalysisOut,
  WeekStory,
  ShelfOut,
} from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { teamLabel } from "../league/names";
import { loadPicked, savePicked } from "../league/PlayoffOdds";
import { UNFLATTERING, type SeasonResult } from "../league/season-result";
import { weekResult } from "../league/week-result";
import { rivals, type VersusRow } from "../league/rivalry";
import { LEAVE_OUT_KEY } from "./leave-out";
import { lineupCard, lineupData } from "./lineup-card";
import { recordCard } from "./record-card";
import { rivalryCard, startOpponent } from "./rivalry-card";
import { seasonCard, seasonData } from "./season-card";
import { shelfCard } from "./shelf-card";
import { previewCard, type PreviewData } from "./preview-card";
import { seasonPreviewCard } from "./season-preview-card";
import { ShareSheet } from "./ShareSheet";
import { chopCard, chopData } from "./chop-card";
import { judged, tradeCard, tradeData } from "./trade-card";
import { titleCard, titleData, type TitleData } from "./title-card";
import { weekCard, weekData } from "./week-card";

export { LEAVE_OUT_KEY };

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

export function RecordSheet(props: {
  readonly book: RecordBookOut;
  readonly recordKey: string;
  readonly mark: MarkOut;
  readonly onClose: () => void;
}): JSX.Element {
  const { book, recordKey, mark } = props;
  const card = useMemo(() => recordCard(book, recordKey, mark), [book, recordKey, mark]);
  return <ShareSheet card={card} onClose={props.onClose} />;
}

export function RivalrySheet(props: {
  readonly data: RivalriesOut;
  readonly team: number;
  readonly rows: readonly VersusRow[];
  readonly storage: TextStore;
  readonly against?: number;
  readonly onClose: () => void;
}): JSX.Element | null {
  const { data, team, rows, storage } = props;
  const [against, setAgainst] = useState(() => props.against ?? startOpponent(rows));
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

/** Your season. What doesn't flatter is off until it is ticked, each time the sheet opens.
 * With `text`, the league's awards in words too: also where there is no picture. */
export function SeasonSheet(props: {
  readonly result: SeasonResult | null;
  readonly text?: string;
  readonly onClose: () => void;
}): JSX.Element {
  const { result, text } = props;
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set());
  const card = useMemo(
    () => (result === null ? null : seasonCard(seasonData(result, ticked))),
    [JSON.stringify(result), ticked],
  );
  const tick = (id: string, on: boolean): void => {
    const next = new Set(ticked);
    if (on) next.add(id);
    else next.delete(id);
    setTicked(next);
  };
  return (
    <ShareSheet
      card={card}
      nothing="There is no picture for this season. The text has every award."
      onClose={props.onClose}
      {...(text === undefined ? {} : { text })}
    >
      {(result?.awards ?? [])
        .filter((a) => UNFLATTERING.has(a.id))
        .map((a) => (
          <label key={a.id}>
            Add "{a.title}"
            <input
              type="checkbox"
              checked={ticked.has(a.id)}
              onChange={(e) => tick(a.id, e.currentTarget.checked)}
            />
          </label>
        ))}
    </ShareSheet>
  );
}

/** A guillotine week is the league's news, not one team's: nothing to pick. */
export function ChopSheet(props: {
  readonly story: WeekStory;
  readonly onClose: () => void;
}): JSX.Element | null {
  const card = useMemo(() => {
    const data = chopData(props.story);
    return data === null ? null : chopCard(data);
  }, [props.story]);
  return card === null ? null : <ShareSheet card={card} onClose={props.onClose} />;
}

export function WeekSheet(props: {
  readonly story: WeekStory;
  readonly storage: TextStore;
  readonly leagueId: string;
  readonly onClose: () => void;
}): JSX.Element {
  const { story, storage, leagueId, onClose } = props;
  const [picked, setPicked] = useState(() => story.mine ?? loadPicked(storage, leagueId));
  const [leaveOut, setLeaveOut] = useLeaveOut(storage);
  const result = picked === null ? null : weekResult(story, picked);
  const card = useMemo(
    () => (result === null ? null : weekCard(weekData(story, result, leaveOut))),
    [story, picked, leaveOut],
  );
  const pick = (team: number): void => {
    savePicked(storage, leagueId, team);
    setPicked(team);
  };
  return (
    <ShareSheet
      card={card}
      nothing={
        picked === null ? "Pick your team first." : "Nothing to post for that team this week."
      }
      onClose={onClose}
    >
      {story.mine === null && (
        <label>
          Which team is yours?
          <select
            value={String(picked ?? "")}
            onChange={(e) => pick(Number(e.currentTarget.value))}
          >
            {picked === null && (
              <option value="" disabled>
                Pick your team
              </option>
            )}
            {story.table.map((line) => (
              <option key={line.team} value={String(line.team)}>
                {line.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {card !== null && <LeaveOutSwitch on={leaveOut} onChange={setLeaveOut} />}
    </ShareSheet>
  );
}

export function LineupSheet(props: {
  readonly lineup: LineupOut;
  readonly onClose: () => void;
}): JSX.Element {
  const card = useMemo(() => lineupCard(lineupData(props.lineup)), [props.lineup]);
  return <ShareSheet card={card} onClose={props.onClose} />;
}

/** Your awards shelf. The ones nobody is glad of are off until ticked. */
export function ShelfSheet(props: {
  readonly shelf: ShelfOut;
  readonly season: number;
  readonly onClose: () => void;
}): JSX.Element {
  const { shelf, season } = props;
  const [bad, setBad] = useState(false);
  const card = useMemo(() => shelfCard(shelf, season, bad), [shelf, season, bad]);
  return (
    <ShareSheet card={card} onClose={props.onClose}>
      <label>
        Add the bad ones
        <input type="checkbox" checked={bad} onChange={(e) => setBad(e.currentTarget.checked)} />
      </label>
    </ShareSheet>
  );
}

export function PreviewShareSheet(props: {
  readonly data: PreviewData;
  readonly onClose: () => void;
}): JSX.Element {
  const card = useMemo(() => previewCard(props.data), [props.data]);
  return <ShareSheet card={card} onClose={props.onClose} />;
}

/** A checked trade. Our numbers are off each time the sheet opens: a rival may see the
 * picture. */
export function TradeSheet(props: {
  readonly analysis: TradeAnalysisOut;
  readonly you: string | null;
  readonly onClose: () => void;
}): JSX.Element {
  const { analysis, you } = props;
  const [ours, setOurs] = useState(false);
  const card = useMemo(() => tradeCard(tradeData(analysis, you, ours)), [analysis, you, ours]);
  return (
    <ShareSheet card={card} onClose={props.onClose}>
      {judged(analysis) && (
        <label>
          Show what Handcuff says
          <input
            type="checkbox"
            checked={ours}
            onChange={(e) => setOurs(e.currentTarget.checked)}
          />
        </label>
      )}
    </ShareSheet>
  );
}

export function SeasonPreviewSheet(props: {
  readonly preview: SeasonPreviewOut;
  readonly onClose: () => void;
}): JSX.Element {
  const card = useMemo(() => seasonPreviewCard(props.preview), [props.preview]);
  return <ShareSheet card={card} onClose={props.onClose} />;
}
