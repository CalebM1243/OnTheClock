/**
 * Claude's version of the week recap (docs/STORY.md, "Written by Claude"): the choice of
 * Built-in, Friendly or Roast, and the written parts laid over the built-in ones. It is
 * offered only when the server says it writes recaps. The built-in recap is always on the
 * page: while a writing is under way, when it fails, and for any part that didn't pass the
 * server's check.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { WeekStory, WrittenOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch, Platform } from "./load";
import { loadStory } from "./story-load";

export type Voice = "built-in" | "friendly" | "roast";

const VOICES: readonly { readonly id: Voice; readonly label: string }[] = [
  { id: "built-in", label: "Built-in" },
  { id: "friendly", label: "Friendly" },
  { id: "roast", label: "Roast" },
];
const KEY = "ontheclock.recap-voice";

export function savedVoice(storage: TextStore | undefined): Voice {
  try {
    const found = storage?.getItem(KEY);
    return VOICES.find((v) => v.id === found)?.id ?? "built-in";
  } catch {
    return "built-in";
  }
}

function keepVoice(storage: TextStore | undefined, voice: Voice): void {
  try {
    storage?.setItem(KEY, voice);
  } catch {
    // Not kept: the choice lasts as long as the page.
  }
}

export interface Asked {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  /** Where the choice is remembered; without it, it lasts as long as the page. */
  readonly storage?: TextStore | undefined;
}

export interface Voiced {
  /** The story to show: the built-in one, with Claude's parts over it when chosen. */
  readonly story: WeekStory;
  /** The choice and what there is to say about it; null when nothing is written here. */
  readonly choice: JSX.Element | null;
}

export function useVoice(story: WeekStory, asked: Asked): Voiced {
  const { serverUrl, fetch, token, platform, leagueId, storage } = asked;
  const offered = story.written !== null && story.written !== undefined;
  const [voice, setVoice] = useState<Voice>(() => savedVoice(storage));
  const [got, setGot] = useState<{ week: number; written: WrittenOut } | null>(null);
  const [problem, setProblem] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const week = story.week;
  useEffect(() => {
    setProblem(false);
    if (!offered || voice === "built-in") return;
    let live = true;
    void loadStory(fetch, serverUrl, token, platform, leagueId, week, "", undefined, voice).then(
      (result) => {
        if (!live) return;
        const written = result.kind === "ok" ? result.story.written : null;
        if (written === null || written === undefined) setProblem(true);
        else setGot({ week, written });
      },
    );
    return () => {
      live = false;
    };
  }, [offered, voice, fetch, serverUrl, token, platform, leagueId, week, attempt]);
  if (!offered) return { story, choice: null };
  const written =
    got !== null && got.week === week && got.written.style === voice ? got.written : null;
  const pick = (next: Voice): void => {
    keepVoice(storage, next);
    setVoice(next);
  };
  const choice = (
    <div class="otw-voice">
      <div class="ot-seg otw-voices" role="group" aria-label="Who writes the recap">
        {VOICES.map((v) => (
          <button key={v.id} type="button" aria-pressed={v.id === voice} onClick={() => pick(v.id)}>
            {v.label}
          </button>
        ))}
      </div>
      {voice !== "built-in" && (
        <VoiceNote
          state={problem ? "failed" : (written?.state ?? "asking")}
          onCheck={() => setAttempt((n) => n + 1)}
        />
      )}
    </div>
  );
  const ready = voice !== "built-in" && written?.state === "ready";
  return { story: ready ? overlaid(story, written) : story, choice };
}

function VoiceNote(props: {
  readonly state: WrittenOut["state"] | "asking";
  readonly onCheck: () => void;
}): JSX.Element {
  const { state } = props;
  return (
    <p class="otl-note otw-said" role="status">
      {state === "ready" && "Written by AI from this week's scores."}
      {state === "asking" && "Asking for this version…"}
      {state === "writing" && "AI is writing this version. The built-in recap shows until then."}
      {(state === "failed" || state === "none") &&
        "No AI version of this week, so this is the built-in recap."}
      {state === "limit" && "AI writing is busy or used up for now, so this is the built-in recap."}
      {state === "writing" && (
        <button type="button" class="otl-refresh" onClick={props.onCheck}>
          Check again
        </button>
      )}
    </p>
  );
}

/** The built-in story with each written part in its place. */
export function overlaid(story: WeekStory, written: WrittenOut): WeekStory {
  const games = written.games ?? [];
  return {
    ...story,
    recap: {
      ...story.recap,
      headline: written.headline ?? story.recap.headline,
      games: story.recap.games.map((built) => {
        const own = games.find((g) => g.game === built.game);
        // Claude's words are free text: no names in them are looked for.
        return own === undefined
          ? built
          : { ...built, headline: own.headline, text: own.text, players: [] };
      }),
      watch: written.watch ?? story.recap.watch,
      chat: written.chat ?? story.recap.chat,
    },
  };
}
