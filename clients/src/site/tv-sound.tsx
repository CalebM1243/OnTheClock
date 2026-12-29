/** A draft TV's sound, off until turned on: a short chime made in the browser, and
 * optionally the browser's own voice reading the pick. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { chime, chimeAtTap } from "../ui/TurnAlert";
import { clubName } from "../schedule/words";

export const TV_SOUND_KEY = "ontheclock.tvsound.v1";
/** The voice starts once the chime has played. */
export const VOICE_AFTER_MS = 500;

export interface Sound {
  readonly chime: boolean;
  readonly voice: boolean;
}

export function loadSound(store: TextStore): Sound {
  try {
    const raw = JSON.parse(store.getItem(TV_SOUND_KEY) ?? "null") as Partial<Sound> | null;
    return { chime: raw?.chime === true, voice: raw?.voice === true };
  } catch {
    return { chime: false, voice: false };
  }
}

function saveSound(store: TextStore, sound: Sound): void {
  try {
    store.setItem(TV_SOUND_KEY, JSON.stringify(sound));
  } catch {
    // Blocked storage: the choice lasts while the window does.
  }
}

const canSpeak = (): boolean =>
  typeof window.speechSynthesis?.speak === "function" &&
  typeof window.SpeechSynthesisUtterance === "function";

/** The newest words only: what was being said is cut off. */
export function speak(words: string): void {
  if (!canSpeak()) return;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(new SpeechSynthesisUtterance(words));
}

const POSITION_WORDS: Readonly<Record<string, string>> = {
  QB: "quarterback",
  RB: "running back",
  WR: "wide receiver",
  TE: "tight end",
  K: "kicker",
  DEF: "defense",
};

function ordinal(n: number): string {
  const teen = n % 100 >= 11 && n % 100 <= 13;
  const end = teen ? "th" : (["th", "st", "nd", "rd"][n % 10] ?? "th");
  return `${n}${end}`;
}

/** "With the 5th pick, Aces takes Al Back, running back, Chicago Bears". */
export function pickWords(pick: {
  readonly no: number;
  readonly team: string;
  readonly name: string;
  readonly position: string | null;
  readonly club: string | null;
  /** An auction's price, in place of the pick's number. */
  readonly price?: number | null;
}): string {
  const who = [
    pick.name,
    pick.position === null ? "" : (POSITION_WORDS[pick.position] ?? pick.position),
    pick.club === null ? "" : clubName(pick.club),
  ]
    .filter(Boolean)
    .join(", ");
  return pick.price === null || pick.price === undefined
    ? `With the ${ordinal(pick.no)} pick, ${pick.team} takes ${who}`
    : `${pick.team} takes ${who}, for ${pick.price} dollars`;
}

/** What the room hears for a new pick. */
function play(sound: Sound, words: string): void {
  if (sound.chime) chime();
  if (!sound.voice) return;
  if (sound.chime) setTimeout(() => speak(words), VOICE_AFTER_MS);
  else speak(words);
}

/** The tap that lets the browser play anything at all, and a sample of what is on. */
function sample(sound: Sound): void {
  if (sound.chime) chimeAtTap();
  if (sound.voice) speak("This is how a pick will sound");
}

/**
 * The TV's two switches and Test, and the sound for each new pick. `said` is the words for
 * the pick now held up, null when none is: a burst of picks sounds once, for the newest.
 */
export function TvSound(props: {
  readonly storage: TextStore;
  readonly said: string | null;
}): JSX.Element {
  const [sound, setSound] = useState(() => loadSound(props.storage));
  // A browser plays nothing until a tap on this page, so a reload starts silent.
  const [tapped, setTapped] = useState(false);
  const heard = useRef<string | null>(null);
  useEffect(() => {
    if (props.said === null || props.said === heard.current) return;
    heard.current = props.said;
    if (tapped) play(sound, props.said);
  }, [props.said]);
  const tap = (next: Sound): void => {
    setTapped(true);
    sample(next);
  };
  const turn = (change: Partial<Sound>): void => {
    const next = { ...sound, ...change };
    setSound(next);
    saveSound(props.storage, next);
    // Turning one off says nothing; turning one on plays it once.
    if (Object.values(change).includes(true)) tap(next);
  };
  const on = sound.chime || sound.voice;
  const box = (name: keyof Sound, label: string): JSX.Element => (
    <label>
      <input
        type="checkbox"
        checked={sound[name]}
        onChange={(event) => turn({ [name]: event.currentTarget.checked })}
      />
      {label}
    </label>
  );
  return (
    <div class="tvs" role="group" aria-label="Sound">
      {box("chime", "Chime")}
      {canSpeak() ? box("voice", "Voice") : null}
      {on && tapped ? (
        <button type="button" class="ot-btn" onClick={() => tap(sound)}>
          Test
        </button>
      ) : null}
      {on && !tapped ? (
        <button type="button" class="ot-btn" onClick={() => tap(sound)}>
          Press to turn sound on again
        </button>
      ) : null}
    </div>
  );
}

export const TV_SOUND_CSS = `
.tvs { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: var(--ot-space-3); }
.tvs label { display: inline-flex; align-items: center; gap: var(--ot-space-1); min-height: 44px; }
.tvs input { width: 24px; height: 24px; accent-color: var(--ot-accent-mark); }
`;
