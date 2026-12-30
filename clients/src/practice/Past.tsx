/** The practice drafts already finished: a list on the first screen, and the small chart
 * of the last few beside a draft that has just ended. */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { gradeTone } from "../core/grade-tone";
import { useKept, yesNo } from "../site/keep-choice";
import { PlayerOpener, Tap } from "../player/Tap";
import { BoardButton } from "../share/BoardButton";
import { Position } from "./Position";
import { useHeadingAfter, useQuestion } from "./place";
import { agreedWords, helpedWords, type Choice, type PastDraft } from "./past-list";

const FIRST = 5;
const CHARTED = 5;
/** The highest column stands for at least this much more than the lowest, so a difference
 * of a point or two doesn't look like a big one. */
const LEAST_SPAN = 0.1;

export function GradeTile(props: { readonly grade: string; readonly big?: boolean }): JSX.Element {
  return (
    <span
      class={props.big === true ? "otp-grade otp-grade-big" : "otp-grade"}
      data-tone={gradeTone(props.grade)}
    >
      <span class="otp-sr">Grade </span>
      {props.grade}
    </span>
  );
}

/** How often the person, drafting on their own, chose as the panel would have, and the
 * picks where they didn't. Neither is called better. */
export function Agreed({ choices }: { readonly choices: readonly Choice[] }): JSX.Element | null {
  const words = agreedWords(choices);
  if (words === null) return null;
  const other = choices.filter((c) => !c.same);
  if (other.length === 0) return <p class="otp-note">{words}</p>;
  return (
    <details class="otp-agreed">
      <summary>{words}</summary>
      <table>
        <thead>
          <tr>
            <th scope="col">Pick</th>
            <th scope="col">You took</th>
            <th scope="col">Advice said</th>
          </tr>
        </thead>
        <tbody>
          {other.map((c) => (
            <tr key={c.pickNo}>
              <td>{c.at}</td>
              <td>{c.you}</td>
              <td>{c.top}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

const day = (at: number): string =>
  new Date(at).toLocaleDateString("en-US", { month: "short", day: "numeric" });

const odds = (d: PastDraft): string | null =>
  d.playoffs === null ? null : `${Math.round(d.playoffs * 100)}%`;

function Row({ draft }: { readonly draft: PastDraft }): JSX.Element {
  const share = odds(draft);
  return (
    <li>
      <details>
        <summary>
          <GradeTile grade={draft.grade} />
          <span class="otp-name">
            {draft.auction ? "Auction" : `Spot ${draft.slot}`}
            <small>
              {draft.label} · {day(draft.at)}
              {draft.again === undefined ? null : ` · from round ${draft.again.round}`}
            </small>
          </span>
          {share === null ? null : (
            <span class="otp-past-odds">
              {share}
              <small>playoffs</small>
            </span>
          )}
        </summary>
        {draft.helped + (draft.picked ?? 0) === 0 ? null : (
          <p class="otp-note">{helpedWords(draft.helped + (draft.picked ?? 0))}</p>
        )}
        {draft.choices.length === 0 ? null : <p class="otp-note">{agreedWords(draft.choices)}</p>}
        {draft.board === undefined ? null : <BoardButton board={draft.board} />}
        <ol class="otp-past-team">
          {draft.team.map((p) => (
            <li key={`${p.at} ${p.name}`} class="ot-taps">
              <span class="otp-no">{p.at}</span>
              <Tap
                size="s"
                player={{
                  playerId: p.playerId ?? "",
                  name: p.name,
                  position: p.position,
                  team: p.nflTeam,
                  facts: { tiles: [{ name: "Pick", value: p.at, under: "your team" }] },
                }}
              />
              <span class="otp-past-name">
                {p.name} <Position position={p.position} />
              </span>
            </li>
          ))}
        </ol>
      </details>
    </li>
  );
}

type Body = typeof import("./HabitsView").HabitsBody;

let body: Body | null = null;

/** The closed row; what is behind it is asked for when it is first opened. */
function SoFar({ past }: { readonly past: readonly PastDraft[] }): JSX.Element {
  const [open, setOpen] = useState(false);
  const [, arrived] = useState(body !== null);
  const [lost, setLost] = useState(false);
  useEffect(() => {
    if (!open || body !== null) return undefined;
    let live = true;
    setLost(false);
    import("./HabitsView").then(
      (module) => {
        body = module.HabitsBody;
        if (live) arrived(true);
      },
      () => live && setLost(true),
    );
    return () => {
      live = false;
    };
  }, [open]);
  const Habits = body;
  return (
    <details class="otp-habits" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Your practice drafts so far</summary>
      {!open ? null : Habits !== null ? (
        <Habits past={past} />
      ) : (
        <p class="otp-note" role="status">
          {lost
            ? "This didn't load. Check your internet, then close it and open it again."
            : "One moment…"}
        </p>
      )}
    </details>
  );
}

/** "Clear the list" asks first, as "New draft" does (Board.tsx): focus goes to the question,
 * so a second press of Enter clears nothing, and back to the button on "Keep them". */
function Clear(props: {
  readonly count: number;
  readonly onClear: () => void;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { asking, ask, stay, button, box } = useQuestion();
  if (!asking)
    return (
      <div class="otp-confirm" key="ask">
        {props.children}
        <button type="button" key="clear" ref={button} onClick={ask}>
          Clear the list
        </button>
      </div>
    );
  return (
    <div key="question" {...box} aria-labelledby="otp-clear-text">
      <span id="otp-clear-text">Clear all {props.count}? They are kept only in this browser.</span>
      <button type="button" onClick={props.onClear}>
        Yes, clear them
      </button>
      <button type="button" onClick={stay}>
        Keep them
      </button>
    </div>
  );
}

/** "Your practice drafts" on the first screen; nothing before the first one is finished. */
export function PastDrafts(props: {
  readonly past: readonly PastDraft[];
  readonly onClear: () => void;
}): JSX.Element | null {
  const { past } = props;
  const [all, setAll] = useKept("practice.past.all", yesNo, false);
  const list = useRef<HTMLOListElement>(null);
  const pressed = useRef(false);
  // "Show all" goes: focus is on the first draft it brought.
  useLayoutEffect(() => {
    if (pressed.current) list.current?.children[FIRST]?.querySelector("summary")?.focus();
  }, [all]);
  useHeadingAfter(past.length > 0);
  if (past.length === 0) return null;
  return (
    <section class="otp-past" aria-labelledby="otp-past-title">
      <h2 id="otp-past-title">Your practice drafts</h2>
      <PlayerOpener platform="sleeper">
        <SoFar past={past} />
        <ol class="otp-past-list" ref={list}>
          {(all ? past : past.slice(0, FIRST)).map((d) => (
            <Row draft={d} key={d.draftId} />
          ))}
        </ol>
      </PlayerOpener>
      <Clear count={past.length} onClear={props.onClear}>
        {all || past.length <= FIRST ? null : (
          <button
            type="button"
            key="all"
            onClick={() => {
              pressed.current = true;
              setAll(true);
            }}
          >
            Show all {past.length}
          </button>
        )}
      </Clear>
    </section>
  );
}

/** The last drafts of this kind, oldest first, as columns from the lowest playoff odds among
 * them to the highest (each has its number above it). */
export function PastChart(props: {
  readonly draft: PastDraft;
  readonly past: readonly PastDraft[];
}): JSX.Element | null {
  const same = props.past
    .filter((d) => d.kind === props.draft.kind && d.playoffs !== null)
    .slice(0, CHARTED)
    .reverse();
  if (same.length < 2) return null;
  const all = same.map((d) => d.playoffs ?? 0);
  const low = Math.min(...all);
  const span = Math.max(LEAST_SPAN, Math.max(...all) - low);
  return (
    <ol class="otp-chart" aria-label="Playoff odds of your last drafts like this one">
      {same.map((d) => (
        <li key={d.draftId} data-now={d.draftId === props.draft.draftId ? "" : undefined}>
          <span class="otp-chart-odds">{odds(d)}</span>
          <span
            class="otp-chart-bar"
            style={{ "--share": ((d.playoffs ?? 0) - low) / span }}
            aria-hidden="true"
          />
          <span class="otp-chart-spot">{d.auction ? d.grade : `Spot ${d.slot}`}</span>
        </li>
      ))}
    </ol>
  );
}
