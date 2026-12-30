/**
 * The answer over the results of site search (issue #3109): one sentence, the men it is
 * about, and one button to the page that shows it all. Loaded once a question is recognized,
 * so no page carries it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { PlayerPic } from "../ui/PlayerPic";
import { leagueAsked, type AskPlace, type Told, type ToldRow } from "./answer-parts";
import { answerTo, yoursAmong, type Settled } from "./answers";
import { AnswerLeague } from "./AnswerLeague";
import { namedIn, type Asked, type Question } from "./ask";
import type { FoundName } from "./find-names";
import { Guard } from "./Guard";
import { TEAM_DISC_CSS, TeamDisc } from "./TeamDisc";

/** Typing has stopped. */
export const WAIT_MS = 400;
/** The same question typed again within this long isn't asked again. */
const KEPT_MS = 60_000;

export const ANSWER_CSS = `
.ot-ans { flex: none; max-height: 60%; overflow-y: auto; padding: 14px 20px; border-bottom: 1px solid var(--ot-line); background: var(--ot-raised); }
.ot-ans[data-marked] { box-shadow: inset 3px 0 0 var(--ot-accent-mark); }
.ot-ans h2 { margin: 0; min-height: 1.2em; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); line-height: 1.2; overflow-wrap: anywhere; }
.ot-ans p { margin: 4px 0 0; font-size: var(--ot-text-sm); color: var(--ot-text-2); }
.ot-ans ul { display: grid; gap: 8px; margin: 12px 0 0; padding: 0; list-style: none; }
.ot-ans li { display: flex; align-items: center; gap: 12px; min-height: 40px; }
.ot-ans-who { flex: 1; min-width: 0; display: grid; line-height: 1.3; }
.ot-ans-who b { font-weight: 600; overflow-wrap: anywhere; }
.ot-ans-who small { min-height: 1.3em; font-size: var(--ot-text-sm); color: var(--ot-muted); }
.ot-ans-pts { flex: none; font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; font-variant-numeric: tabular-nums; }
.ot-ans-foot { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 4px 12px; margin-top: 8px; min-height: 44px; }
.ot-ans-foot small { font-size: var(--ot-text-sm); color: var(--ot-muted); overflow-wrap: anywhere; }
.ot-ans button { min-height: 44px; padding: 0 16px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text); font: inherit; font-weight: 600; cursor: pointer; }
.ot-ans button:hover { background: var(--ot-btn-hover); }
.ot-ans button:focus-visible { outline: 2px solid var(--ot-focus, #9cc4ff); outline-offset: 2px; }
.ot-ans-picks { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.ot-ans-picks[role="group"] button { padding: 0 14px; border-color: var(--ot-line); border-radius: var(--ot-radius-pill, 999px); font-size: var(--ot-text-sm); font-weight: 500; }
.ot-ans-foot select { max-width: 60%; min-height: 44px; padding: 0 8px; border: 1px solid var(--ot-field); border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text-2); font: inherit; font-size: var(--ot-text-sm); }
.ot-ans-foot select option { background: var(--ot-surface); color: var(--ot-text); }
@media (forced-colors: active) { .ot-ans[data-marked] { outline: 2px solid Highlight; outline-offset: -2px; } }
`;

interface Held {
  readonly at: number;
  readonly told: Promise<Told>;
}
const kept = new Map<string, Held>();
export const forgetAnswers = (): void => kept.clear();

function ask(question: Settled, place: AskPlace): Promise<Told> {
  const key = JSON.stringify([leagueAsked(place), question]);
  const held = kept.get(key);
  if (held !== undefined && Date.now() - held.at < KEPT_MS) return held.told;
  const told = answerTo(question, place);
  kept.set(key, { at: Date.now(), told });
  // An answer that says a read failed is not worth keeping.
  void told.then((got) => got.failed === true && kept.delete(key));
  return told;
}

/** The question with each name on one man: the one picked, or the only one it fits. Null
 * while a name still fits several. */
export function settle(
  question: Question,
  picked: Readonly<Record<string, FoundName>>,
): Settled | null {
  const one = (asked: Asked): FoundName | undefined =>
    asked.fits.length === 1 ? asked.fits[0] : picked[asked.said];
  const all = (asked: readonly Asked[]): readonly FoundName[] | null => {
    const men = asked.map(one).filter((man) => man !== undefined);
    return men.length === asked.length ? men : null;
  };
  if (question.kind === "free" || question.kind === "game") return question;
  const everyone = all(namedIn(question));
  if (everyone === null) return null;
  if (question.kind === "start") return { kind: "start", who: everyone };
  if (question.kind === "trade") {
    const cut = question.give.length;
    return { kind: "trade", give: everyone.slice(0, cut), get: everyone.slice(cut) };
  }
  const [first, second] = everyone;
  if (first === undefined) return null;
  if (question.kind !== "drop") return { ...question, who: first };
  return second === undefined ? null : { kind: "drop", drop: first, add: second };
}

/** Which of several men is meant, those on the person's own team first. */
function Which(props: {
  readonly asked: Asked;
  readonly place: AskPlace;
  readonly onPick: (player: FoundName) => void;
}): JSX.Element {
  const { asked, place } = props;
  const [yours, setYours] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => {
    let live = true;
    void yoursAmong(asked.fits, place).then(
      (ids) => live && setYours(ids),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, []);
  const mine = asked.fits.filter((one) => yours.has(one.playerId));
  const others = asked.fits.filter((one) => !yours.has(one.playerId));
  const name = asked.said.replace(/\b\p{L}/gu, (letter) => letter.toUpperCase());
  return (
    <>
      <h2>Which {name}?</h2>
      <div class="ot-ans-picks">
        {[...mine, ...others].map((one) => (
          <button key={one.playerId} type="button" onClick={() => props.onPick(one)}>
            {one.name}
            {one.team === null ? "" : `, ${one.team}`}
          </button>
        ))}
      </div>
    </>
  );
}

function Man({ row }: { readonly row: ToldRow }): JSX.Element {
  const { player, points, note } = row;
  return (
    <li>
      {row.team === undefined ? (
        <PlayerPic player={player} source="sleeper" size="m" />
      ) : (
        <TeamDisc team={row.team} name={player.name} plain={row.team === 0} />
      )}
      <span class="ot-ans-who">
        <b>{player.name}</b> <small>{note ?? player.team ?? ""}</small>
      </span>{" "}
      {points !== undefined && <span class="ot-ans-pts">{points}</span>}
    </li>
  );
}

/** Everyone asked about, before the answer is in: they keep their places when it is. */
function waiting(question: Settled): readonly FoundName[] {
  if (question.kind === "start") return question.who;
  if (question.kind === "drop") return [question.add, question.drop];
  if (question.kind === "trade") return [...question.give, ...question.get];
  return "who" in question ? [question.who] : [];
}

/** How many rows an answer that names nobody yet will have. */
const BLANKS: Readonly<Partial<Record<Settled["kind"], number>>> = { free: 3, game: 2 };

function Men(props: { readonly question: Settled; readonly told: Told | null }): JSX.Element {
  const { question, told } = props;
  const rows = told?.rows ?? waiting(question).map((player) => ({ player }));
  const blanks = told === null ? (BLANKS[question.kind] ?? 0) : 0;
  return (
    <ul>
      {rows.map((row) => (
        <Man key={row.player.playerId} row={row} />
      ))}
      {Array.from({ length: blanks }, (_, at) => (
        <li key={at} aria-hidden="true" />
      ))}
    </ul>
  );
}

/** The sentence, the men and the button; the same places are held while it is on its way. */
function Reply(props: {
  readonly question: Settled;
  readonly told: Told | null;
  readonly place: AskPlace;
  readonly onGo: (go: Told["go"]) => void;
  readonly onAsk: (text: string) => void;
  readonly onSwitch: () => void;
}): JSX.Element {
  const { question, told } = props;
  const detail = told === null ? "\u00a0" : told.detail;
  return (
    <>
      <div role="status">
        <h2>{told?.headline ?? ""}</h2>
        {detail !== undefined && <p>{detail}</p>}
      </div>
      <Men question={question} told={told} />
      <div class="ot-ans-foot">
        {told === null ? (
          <small>Working it out…</small>
        ) : (
          <AnswerLeague name={told.league} place={props.place} onSwitch={props.onSwitch} />
        )}
        {told !== null && (
          <button type="button" onClick={() => props.onGo(told.go)}>
            {told.go.label}
          </button>
        )}
      </div>
      {told?.next !== undefined && told.next.length > 0 && (
        <div class="ot-ans-picks" role="group" aria-label="Ask next">
          {told.next.map((text) => (
            <button key={text} type="button" onClick={() => props.onAsk(text)}>
              {text}
            </button>
          ))}
        </div>
      )}
    </>
  );
}

export interface AnswerProps {
  readonly question: Question;
  readonly place: AskPlace;
  /** Enter was pressed: don't wait for the typing to stop. */
  readonly now: boolean;
  /** The arrow keys are on it. */
  readonly marked: boolean;
  /** Told what opens the answer's page, once there is one. */
  readonly onReady: (go: Told["go"]) => void;
  readonly onGo: (go: Told["go"]) => void;
  /** Asks something else, as if it were typed. */
  readonly onAsk: (text: string) => void;
}

/** Give it the question as its `key`: an older question's answer is never shown. An answer
 * that breaks says so in its own place, and the results under it still work. */
export function Answer(props: AnswerProps): JSX.Element {
  return (
    <Guard what="The answer">
      <Asking {...props} />
    </Guard>
  );
}

function Asking(props: AnswerProps): JSX.Element {
  const { question, place } = props;
  const [stopped, setStopped] = useState(false);
  const [picked, setPicked] = useState<Readonly<Record<string, FoundName>>>({});
  const [told, setTold] = useState<Told | null>(null);
  // Counts the times another league was chosen here: each asks again.
  const [turn, setTurn] = useState(0);
  const settled = settle(question, picked);
  const asks = stopped || props.now;
  useEffect(() => {
    const timer = setTimeout(() => setStopped(true), WAIT_MS);
    return () => clearTimeout(timer);
  }, []);
  useEffect(() => {
    if (!asks || settled === null) return undefined;
    let live = true;
    void ask(settled, place).then((got) => {
      if (!live) return;
      // The page underneath still shows the league it opened with.
      const go = turn === 0 ? got.go : { ...got.go, again: true as const };
      setTold({ ...got, go });
      props.onReady(go);
    });
    return () => {
      live = false;
    };
  }, [asks, settled === null, turn]);
  const open = namedIn(question).find(
    (one) => one.fits.length > 1 && picked[one.said] === undefined,
  );
  return (
    <section
      class="ot-ans"
      aria-label="Answer"
      aria-busy={told === null && open === undefined}
      data-marked={props.marked ? "" : undefined}
    >
      <style>{TEAM_DISC_CSS + ANSWER_CSS}</style>
      {open !== undefined && asks && (
        <Which
          key={open.said}
          asked={open}
          place={place}
          onPick={(player) => setPicked((was) => ({ ...was, [open.said]: player }))}
        />
      )}
      {settled === null && !asks && <h2 />}
      {settled !== null && (
        <Reply
          question={settled}
          told={told}
          place={place}
          onGo={props.onGo}
          onAsk={props.onAsk}
          onSwitch={() => {
            setTold(null);
            setTurn((n) => n + 1);
          }}
        />
      )}
    </section>
  );
}
