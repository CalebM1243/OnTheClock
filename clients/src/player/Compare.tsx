/**
 * Two players side by side, inside the player view: the one it was opened for and one
 * looked up by name in the same league. It shows each one's numbers as his own view has
 * them and marks the larger; it gives no advice. Loaded with `import()` when Compare is
 * pressed, never before.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { PlayerView } from "../core/api.gen";
import { chosenLeague } from "../league/choice";
import { findPlayer, type Choice, type Found } from "../league/find-player";
import { ProblemRow } from "../site/Problem";
import { PlayerPic } from "../ui/PlayerPic";
import { sourceOf } from "../ui/pics";
import { teamBar } from "../ui/team-colors";
import { COMPARE_CSS } from "./compare.styles";
import { compareRows, pairWeeks, type PairWeek } from "./compare-rows";
import { InjuryBoth } from "./InjuryHistory";
import { loadPlayer, type LoadedPlayer, type PlayerPlace } from "./load";
import { SteadyBoth } from "./SteadyStrip";
import type { Week } from "./WeekBars";

export interface CompareProps {
  readonly place: PlayerPlace;
  readonly leagueId: string;
  /** The player the view was opened for. */
  readonly name: string;
  readonly view: PlayerView;
  readonly team: string | null;
  readonly onBack: () => void;
}

type Other = Choice & { readonly view: PlayerView };

type Step =
  | { readonly kind: "ask" }
  | { readonly kind: "looking" }
  | { readonly kind: "said"; readonly words: string }
  | { readonly kind: "several"; readonly choices: readonly Choice[] }
  | { readonly kind: "failed"; readonly message?: string | undefined; readonly again: () => void }
  | { readonly kind: "both"; readonly other: Other };

/** Looks a name up, then reads the one player it finds; only the last ask is shown. */
function useOther(props: CompareProps) {
  const [step, setStep] = useState<Step>({ kind: "ask" });
  const asked = useRef(0);
  const live = useRef(true);
  useEffect(() => () => void (live.current = false), []);
  const show = (count: number, next: Step): void => {
    if (live.current && asked.current === count) setStep(next);
  };
  const read = (choice: Choice): void => {
    const count = ++asked.current;
    setStep({ kind: "looking" });
    if (choice.playerId === props.view.playerId) {
      show(count, { kind: "said", words: "That is the same player. Name another." });
      return;
    }
    void loadPlayer(props.place, choice.playerId).then((got: LoadedPlayer) => {
      if (got.kind === "ok") show(count, { kind: "both", other: { ...choice, view: got.view } });
      else if (got.kind === "none") show(count, { kind: "said", words: got.message });
      else show(count, { kind: "failed", message: got.message, again: () => read(choice) });
    });
  };
  const look = (name: string): void => {
    const count = ++asked.current;
    setStep({ kind: "looking" });
    const { place, leagueId } = props;
    const username = chosenLeague(place.storage, place.platform)?.username ?? null;
    void findPlayer({ ...place, leagueId, username }, name).then((found: Found) => {
      if (asked.current !== count) return;
      if (found.kind === "one") read(found.answer.player);
      else if (found.kind === "several") show(count, { kind: "several", choices: found.choices });
      else if (found.kind === "nobody")
        show(count, { kind: "said", words: "No player by that name in your league's numbers." });
      else show(count, { kind: "failed", message: found.message, again: () => look(name) });
    });
  };
  return { step, look, read, reset: () => setStep({ kind: "ask" }) };
}

function Ask(props: {
  readonly first: string;
  readonly busy: boolean;
  readonly onLook: (name: string) => void;
}): JSX.Element {
  const [name, setName] = useState("");
  const send = (event: Event): void => {
    event.preventDefault();
    if (name.trim() !== "") props.onLook(name.trim());
  };
  return (
    <form class="otv-cmp-form" role="search" onSubmit={send}>
      <label for="otv-cmp-name">Compare {props.first} with</label>
      <div>
        <input
          id="otv-cmp-name"
          type="search"
          enterKeyHint="search"
          autoComplete="off"
          autoCapitalize="words"
          spellcheck={false}
          maxLength={80}
          placeholder="A player's name"
          value={name}
          onInput={(event) => setName(event.currentTarget.value)}
        />
        <button type="submit" class="ot-btn" aria-busy={props.busy}>
          Look up
        </button>
      </div>
    </form>
  );
}

function Choices(props: {
  readonly choices: readonly Choice[];
  readonly onPick: (choice: Choice) => void;
}): JSX.Element {
  const playing = props.choices.filter((choice) => Boolean(choice.team));
  const shown = playing.length > 0 ? playing : props.choices;
  return (
    <ul class="otv-cmp-choices" aria-label="Players that name fits">
      {shown.map((choice) => (
        <li key={choice.playerId}>
          <button type="button" onClick={() => props.onPick(choice)}>
            <strong>{choice.name}</strong>
            <span>{[choice.position, choice.team].filter(Boolean).join(" · ")}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** One week's two bars; a week ahead is outlined, a week without points has no bar. */
function Bar(props: { readonly week: Week | undefined; readonly top: number }): JSX.Element {
  const value = props.week?.points ?? null;
  const height = value === null ? 0 : Math.max(2, Math.round((value / props.top) * 100));
  return <i data-ahead={props.week?.ahead === true} style={{ height: `${height}%` }} />;
}

const said = (week: Week | undefined): string =>
  week === undefined || week.points === null
    ? week?.bye === true
      ? "bye"
      : "none"
    : `${week.points.toFixed(1)}${week.ahead ? " expected" : ""}`;

function Weeks(props: {
  readonly weeks: readonly PairWeek[];
  readonly top: number;
  readonly names: readonly [string, string];
}): JSX.Element {
  const [first, second] = props.names;
  return (
    <div class="otv-cmp-weeks">
      <h3>Week by week</h3>
      <ul class="otv-cmp-cols">
        {props.weeks.map((week) => (
          <li key={week.week}>
            <span class="otv-cmp-plot" aria-hidden="true">
              <Bar week={week.a} top={props.top} />
              <Bar week={week.b} top={props.top} />
            </span>
            <span aria-hidden="true">{week.week}</span>
            <span class="ot-sr">
              Week {week.week}: {first} {said(week.a)}, {second} {said(week.b)}.
            </span>
          </li>
        ))}
      </ul>
      <p class="otv-cmp-key" aria-hidden="true">
        <i /> {first} <i data-b /> {second} <i data-ahead="true" /> Expected
      </p>
    </div>
  );
}

function Both(props: CompareProps & { readonly other: Other }): JSX.Element {
  const { other, view, name } = props;
  const rows = compareRows(view, other.view);
  const { weeks, top } = pairWeeks(view, other.view);
  const club = teamBar(props.team);
  return (
    <div class="otv-cmp" style={{ "--club": club.fill, "--lift": `${club.lift}%` }}>
      <div role="table" class="otv-cmp-table" aria-label={`${name} and ${other.name}`}>
        <div role="row" class="otv-cmp-names">
          <span role="cell" />
          <span role="columnheader">{name}</span>
          <span role="columnheader" class="otv-cmp-him">
            <PlayerPic player={other} source={sourceOf(props.place.platform)} size="s" />
            <span>
              {other.name}
              <small>{[other.position, other.team].filter(Boolean).join(" · ")}</small>
            </span>
          </span>
        </div>
        {rows.map((one) => (
          <div role="row" key={one.label}>
            <span role="rowheader">{one.label}</span>
            <span role="cell" data-lead={one.lead === "a"}>
              {one.a}
            </span>
            <span role="cell" data-lead={one.lead === "b"}>
              {one.b}
            </span>
          </div>
        ))}
      </div>
      {rows.length === 0 && <p class="otv-note">No numbers for either of them this season.</p>}
      {weeks.length > 0 && <Weeks weeks={weeks} top={top} names={[name, other.name]} />}
      <SteadyBoth
        games={[view.games, other.view.games]}
        positions={[view.ahead?.player.position ?? view.unrated?.position, other.position]}
        names={[name, other.name]}
      />
      <InjuryBoth
        at={{ ...props.place, leagueId: props.leagueId }}
        ids={[view.playerId, other.view.playerId]}
        names={[name, other.name]}
      />
    </div>
  );
}

export function Compare(props: CompareProps): JSX.Element {
  const { step, look, read, reset } = useOther(props);
  const both = step.kind === "both";
  return (
    <div class="otv-body" data-compare>
      <style>{COMPARE_CSS}</style>
      {!both && <Ask first={props.name} busy={step.kind === "looking"} onLook={look} />}
      <div role="status" class="otv-cmp-said">
        {step.kind === "looking" && <p>Looking…</p>}
        {step.kind === "said" && <p>{step.words}</p>}
        {step.kind === "several" && <p>{step.choices.length} players fit. Tap yours.</p>}
        {both && (
          <span class="ot-sr">
            {props.name} and {step.other.name}, side by side.
          </span>
        )}
      </div>
      {step.kind === "several" && <Choices choices={step.choices} onPick={read} />}
      {step.kind === "failed" && (
        <ProblemRow part="That player" message={step.message} onRetry={step.again} />
      )}
      {both && <Both {...props} other={step.other} />}
      <div class="otv-actions">
        {both && (
          <button type="button" class="ot-btn" onClick={reset}>
            Compare with someone else
          </button>
        )}
        <button type="button" class="ot-btn" onClick={props.onBack}>
          Back to {props.name}
        </button>
      </div>
    </div>
  );
}
