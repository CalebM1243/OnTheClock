/** The Draft page after the draft, on the device that followed it (issue #1446): the grade,
 * the first five picks and, in place, every pick. */
import type { JSX } from "preact";

import { ordinal } from "../core/ordinal";
import { RUNS_HIGH } from "../core/runs-high";
import { LeftOver } from "../ui/LeftOver";
import { PlayerOpener, Tap, TapName, type TapPlayer } from "../player/Tap";
import { PlayerCell, PlayerPic, type PicSource } from "../ui/PlayerPic";
import type { DraftRecord, RecordPick } from "./draft-record-store";
import { PlanFirsts } from "./PlanFirsts";

const FIRST = 5;

const picture = (pick: RecordPick) => ({
  playerId: pick.id,
  name: pick.name,
  position: pick.pos,
  team: pick.team,
});

/** What the kept record says of him, for his view: the pick, and no request. */
function tapped(pick: RecordPick): TapPlayer {
  const name = pick.at.startsWith("$") ? "Paid" : "Pick";
  return { ...picture(pick), facts: { tiles: [{ name, value: pick.at, under: "your team" }] } };
}

function Face(props: { readonly pick: RecordPick; readonly source: PicSource; size?: "s" }) {
  const { pick, source, size } = props;
  const pic = <PlayerPic player={picture(pick)} source={source} {...(size ? { size } : {})} />;
  return <Tap player={tapped(pick)} pic={pic} />;
}

/** The last name, or the whole of a one-word one (a defense). */
function short(name: string): string {
  const parts = name.split(" ").filter((part) => !/^(jr\.?|sr\.?|ii|iii|iv|v)$/i.test(part));
  return parts.length > 1 ? parts.slice(1).join(" ") : name;
}

/** Under the button: every pick, and what a grade means. */
function Folds(props: { readonly record: DraftRecord; readonly source: PicSource }) {
  const { record, source } = props;
  if (record.picks.length === 0 && record.grade === "") return null;
  return (
    <div class="otd-record-part" data-side>
      {record.picks.length === 0 ? null : (
        <details class="otd-every">
          <summary>See every pick</summary>
          <ol>
            {record.picks.map((pick, i) => (
              <li key={i} class="ot-taps">
                <PlayerCell
                  player={picture(pick)}
                  source={source}
                  pic={<Face pick={pick} source={source} />}
                />
                <b>{pick.at}</b>
              </li>
            ))}
          </ol>
        </details>
      )}
      {record.grade === "" ? null : (
        <details>
          <summary>How the grades work</summary>
          <p class="otd-record-note">{RUNS_HIGH}</p>
        </details>
      )}
    </div>
  );
}

/** Who nobody took, until the season is over. */
function StillFree(props: { readonly record: DraftRecord }) {
  return (
    <LeftOver
      rows={props.record.left ?? []}
      face={(player) => <PlayerPic player={player} source="sleeper" />}
      name={(player) => <TapName player={player} />}
    />
  );
}

export function DraftRecordCard(props: Parameters<typeof Card>[0]): JSX.Element {
  const platform = props.record.league.startsWith("espn:") ? "espn" : "sleeper";
  return (
    <PlayerOpener platform={platform}>
      <Card {...props} />
    </PlayerOpener>
  );
}

function doneWords(over: boolean, espnTeam: string | undefined): string {
  if (over) return "This season is over";
  return espnTeam === undefined ? "Your draft is done" : "Your ESPN draft is done";
}

function Card(props: {
  readonly record: DraftRecord;
  readonly name: string | null;
  readonly over: boolean;
  /** An ESPN draft that just ended: the next thing is the team it made. */
  readonly espnTeam?: string | undefined;
}): JSX.Element {
  const { record, over, espnTeam } = props;
  const done = doneWords(over, espnTeam);
  const source: PicSource = record.league.startsWith("espn:") ? "espn" : "sleeper";
  const place = `${ordinal(record.place)} of ${record.teams}`;
  return (
    <section class="ots-card otl-topcard otd-done otd-wide otd-record">
      {/* Two halves on a computer (#1832): what came of it and the way on, beside the picks.
          On a phone these wrappers draw nothing and the card reads top to bottom. */}
      <div class="otd-record-part">
        <h2>{props.name ?? "Your league"}</h2>
        {record.grade === "" ? (
          <p>{over || espnTeam ? done : "Your rookie draft is done"}</p>
        ) : (
          <div class="otd-record-top">
            <span
              class="otd-grade"
              role="img"
              aria-label={`Draft grade ${record.grade}`}
              data-tone={record.tone}
            >
              {record.grade}
            </span>
            <div class="otd-record-words">
              <p>{done}</p>
              <p class="otd-done-says">{place}</p>
              <PlanFirsts record={record} />
              <p>in the power ranking</p>
            </div>
          </div>
        )}
      </div>
      {record.picks.length === 0 && record.notes.length === 0 ? null : (
        <div class="otd-record-part" data-side>
          {record.picks.length === 0 ? null : (
            <ol class="otd-faces" aria-label="Your first picks">
              {record.picks.slice(0, FIRST).map((pick, i) => (
                <li key={i} class="ot-taps">
                  <Face pick={pick} source={source} />
                  <b>{pick.at}</b>
                  <span>{short(pick.name)}</span>
                </li>
              ))}
            </ol>
          )}
          {record.notes.map((note) => (
            <p class="otd-record-note" key={note}>
              {note}
            </p>
          ))}
        </div>
      )}
      <a
        class="ot-btn"
        data-kind="primary"
        href={over ? "/app/league/#recap" : (espnTeam ?? "/app/league/")}
      >
        {over ? "See the season recap" : espnTeam ? "See your team" : "See your week"}
      </a>
      {over ? null : <StillFree record={record} />}
      <Folds record={record} source={source} />
    </section>
  );
}
