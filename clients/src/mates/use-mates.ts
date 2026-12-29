/** A league's notes on its teams: read once, and replaced by what each save answers. */
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import type { Result } from "../board/load";
import type { MateNote, MateNotes, MateQuestion } from "../core/api.gen";
import { answerMate, loadMates, saveMate, type MateSave, type MateServer } from "./load";

export interface Mates {
  /** By team; null until they are read, and nothing can be written before that. */
  readonly notes: ReadonlyMap<string, MateNote> | null;
  readonly questions: readonly MateQuestion[];
  /** Each gives what went wrong, or "" once the server has it. */
  readonly save: (managerId: string, body: MateSave) => Promise<string>;
  readonly answer: (question: string, managerId: string | null, name: string) => Promise<string>;
}

const wrong = (got: Result<MateNotes>): string => {
  if (got.kind === "ok") return "";
  return got.kind === "problem" ? `Not saved. ${got.message}` : "Not saved. Sign in again.";
};

export function useMates(server: MateServer, league: string | null): Mates {
  const { serverUrl, token } = server;
  // Kept aside: a page may hand a new function each draw, and the notes are read once.
  const fetch = useRef(server.fetch);
  fetch.current = server.fetch;
  const key = JSON.stringify([serverUrl, token, league]);
  const [held, setHeld] = useState<{ readonly key: string; readonly got: MateNotes } | null>(null);
  const now = useRef(key);
  now.current = key;
  useEffect(() => {
    if (league === null) return;
    void loadMates({ fetch: fetch.current, serverUrl, token }, league).then((got) => {
      if (got.kind === "ok" && now.current === key) setHeld({ key, got: got.value });
    });
  }, [key]);
  return useMemo(() => {
    // Another league's notes never stand in while this one's load.
    const got = held?.key === key ? held.got : null;
    const keep = async (asked: Promise<Result<MateNotes>>): Promise<string> => {
      const answer = await asked;
      if (answer.kind === "ok" && now.current === key) setHeld({ key, got: answer.value });
      return wrong(answer);
    };
    const at = (): MateServer => ({ fetch: fetch.current, serverUrl, token });
    return {
      notes: got === null ? null : new Map(got.notes.map((n) => [n.managerId, n])),
      questions: got?.questions ?? [],
      save: (managerId, body) => keep(saveMate(at(), league ?? "", managerId, body)),
      answer: (question, managerId, name) =>
        keep(answerMate(at(), league ?? "", question, { managerId, name })),
    };
  }, [held, key]);
}
