/** "Tell me when I'm up": the tab title on the person's turn, and a small menu beside the
 * clock for a buzz, a sound and a voice (all off until turned on, kept on this device). */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { TurnSignaler, turnTitle } from "../core/turn-signal";
import { TurnVoice } from "../core/turn-voice";
import type { PanelView } from "../core/view";
import type { TextStore } from "../dashboard/remembered";
import { canSpeak, hush, speak } from "./speak";

export interface TurnSignalOptions {
  /** Where the choice of buzz and sound is kept. Left out: the title only, no menu. */
  readonly storage?: TextStore;
}

const KEY = "ontheclock.turnsignal.v1";

export interface Choice {
  readonly buzz: boolean;
  readonly sound: boolean;
  readonly voice?: boolean;
}

export function loadChoice(store: TextStore): Choice {
  try {
    const raw = JSON.parse(store.getItem(KEY) ?? "null") as Partial<Choice> | null;
    return { buzz: raw?.buzz === true, sound: raw?.sound === true, voice: raw?.voice === true };
  } catch {
    return { buzz: false, sound: false, voice: false };
  }
}

function saveChoice(store: TextStore, choice: Choice): void {
  try {
    store.setItem(KEY, JSON.stringify(choice));
  } catch {
    // Private browsing or a full store: the choice lasts while the page does.
  }
}

const canBuzz = (): boolean => typeof navigator.vibrate === "function";

export function buzz(): void {
  if (canBuzz()) navigator.vibrate([200, 100, 200]);
}

type AudioMaker = typeof AudioContext;

let audio: AudioContext | null = null;

/** The page's one sound maker, or null where the browser has none. */
function audioContext(): AudioContext | null {
  if (audio !== null) return audio;
  const Maker =
    (globalThis as { AudioContext?: AudioMaker }).AudioContext ??
    (globalThis as { webkitAudioContext?: AudioMaker }).webkitAudioContext;
  if (Maker === undefined) return null;
  try {
    audio = new Maker();
  } catch {
    return null;
  }
  return audio;
}

/** The sound for a turn that has just come. A browser holds sound until the person taps
 * the page; a note held back would play at that tap, long after, so it is left out. */
export function chime(): void {
  const context = audioContext();
  if (context !== null && context.state === "running") playNotes(context);
}

/** The sound as the person turns it on: their tap is what lets the browser play it. */
export function chimeAtTap(): void {
  const context = audioContext();
  if (context === null) return;
  context
    .resume()
    .then(() => playNotes(context))
    .catch(() => undefined);
}

/** Two short notes, made here: no file, under half a second. */
function playNotes(context: AudioContext): void {
  const notes: readonly (readonly [number, number])[] = [
    [660, 0],
    [880, 0.18],
  ];
  for (const [pitch, after] of notes) {
    const at = context.currentTime + after;
    const tone = context.createOscillator();
    const volume = context.createGain();
    tone.frequency.value = pitch;
    volume.gain.setValueAtTime(0.0001, at);
    volume.gain.exponentialRampToValueAtTime(0.25, at + 0.02);
    volume.gain.exponentialRampToValueAtTime(0.0001, at + 0.16);
    tone.connect(volume);
    volume.connect(context.destination);
    tone.start(at);
    tone.stop(at + 0.17);
  }
}

/** Keep the tab title and the signals in step with the view. Returns the menu to put
 * beside the clock, when there is somewhere to keep its choice. */
export function useTurnSignal(
  view: PanelView,
  options: TurnSignalOptions | undefined,
  /** The league's name for the title, on a page that names it. */
  league: string | null = null,
): ComponentChildren {
  const store = options?.storage;
  const on = options !== undefined;
  const signaler = useRef(new TurnSignaler());
  const idle = useRef(document.title);
  const [choice, setChoice] = useState<Choice>(() =>
    store === undefined ? { buzz: false, sound: false } : loadChoice(store),
  );
  const voice = useRef(new TurnVoice());
  useLayoutEffect(() => {
    if (!on) return;
    document.title = turnTitle(view, idle.current, league);
    const signal = signaler.current.observe(view);
    // Followed with the voice off too, so turning it on mid-turn says nothing stale.
    const words = voice.current.observe(view, signal, Date.now());
    if (choice.voice && words === "hush") hush();
    else if (choice.voice && words !== null && words !== "hush") speak(words.say);
    if (signal === null) return;
    if (choice.buzz) buzz();
    if (choice.sound) chime();
  }, [view, on, choice, league]);
  useEffect(() => (choice.voice ? hush : undefined), [choice.voice]);
  useLayoutEffect(() => {
    if (!on) return undefined;
    const title = idle.current;
    return () => {
      document.title = title;
    };
  }, [on]);
  useSoundAfterTap(choice.sound);
  useVoiceAfterTap(choice.voice === true);
  if (store === undefined || view.clock === null || view.clock.mode === "complete") return null;
  return (
    <TellMe
      // While the draft is still to start the bell says what it is (#1490).
      words={view.clock.mode === "preDraft"}
      store={store}
      choice={choice}
      onChoice={setChoice}
      speaks
    />
  );
}

/** A voice kept on from before: an iPhone speaks only after a tap on this page. */
function useVoiceAfterTap(on: boolean): void {
  useEffect(() => {
    if (!on || !canSpeak()) return undefined;
    const wake = (): void => window.speechSynthesis.speak(new SpeechSynthesisUtterance(""));
    document.addEventListener("pointerdown", wake, { once: true });
    return () => document.removeEventListener("pointerdown", wake);
  }, [on]);
}

/** Sound kept on from before needs one tap on this page before the browser allows it. */
export function useSoundAfterTap(on: boolean): void {
  useEffect(() => {
    if (!on) return undefined;
    const wake = (): void =>
      void audioContext()
        ?.resume()
        .catch(() => undefined);
    document.addEventListener("pointerdown", wake, { once: true });
    return () => document.removeEventListener("pointerdown", wake);
  }, [on]);
}

/** The bell and its menu; what is chosen is kept in `store`. */
export function TellMe(props: {
  readonly store: TextStore;
  readonly choice: Choice;
  readonly words: boolean;
  readonly onChoice: (next: Choice) => void;
  /** Offer the voice too: only where something follows the turn and can speak of it. */
  readonly speaks?: boolean;
}): JSX.Element {
  const { store, choice } = props;
  const voiceHere = props.speaks === true && canSpeak();
  const onChange = (next: Choice): void => {
    // Turning one on plays it once: the person knows what it is, and the tap lets the
    // browser play sound later.
    if (next.buzz && !choice.buzz) buzz();
    if (next.sound && !choice.sound) chimeAtTap();
    if (next.voice && !choice.voice) speak("This is how your turn will sound.");
    props.onChoice(next);
    saveChoice(store, next);
  };
  const box = (name: keyof Choice, label: string): JSX.Element => (
    <label>
      <input
        type="checkbox"
        checked={choice[name] === true}
        onChange={(event) => onChange({ ...choice, [name]: event.currentTarget.checked })}
      />
      {label}
    </label>
  );
  return (
    <details
      class="otc-tell"
      data-on={String(choice.buzz || choice.sound || (voiceHere && choice.voice === true))}
    >
      <summary aria-label="Tell me when I'm up">
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M6 9a6 6 0 0 1 12 0c0 6 2.5 7 2.5 7h-17S6 15 6 9M10 20a2.2 2.2 0 0 0 4 0" />
        </svg>
        {props.words ? <span aria-hidden="true">Tell me when I'm up</span> : null}
      </summary>
      <div class="otc-tell-menu" role="group" aria-label="Tell me when I'm up">
        <p>Tell me when I'm up</p>
        {canBuzz() ? box("buzz", "Buzz") : null}
        {box("sound", "Sound")}
        {voiceHere ? box("voice", "Voice") : null}
        {voiceHere ? <small>The voice needs the screen to stay on.</small> : null}
      </div>
    </details>
  );
}
