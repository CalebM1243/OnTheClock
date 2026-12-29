/** The person's notes on the Board page: read once per key, and saved one player at a time
 * in the order asked, so the star, the pencil's form and My notes always agree. A star
 * shows at once and goes back if its save fails. */
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import type { NoteOut } from "../core/api.gen";
import { noteId, starred, withTag } from "../core/my-list";
import type { OnStar } from "../ui/tags";
import { TOO_MANY, loadNotes, saveNote, type BoardFetch, type Result } from "./load";
import type { Tag } from "./model";
import { useListOrder } from "./use-list-order";
import type { NoteActions, Pasted } from "./views";

/** How long a load waits after a 429 before it goes on. */
const RATE_WAIT_MS = 65_000;

const NO_KEY = "Your access key is needed.";

type Notes = ReadonlyMap<string, NoteOut>;

export interface NotesState extends NoteActions {
  /** What the server has: My notes keeps a row until its removal is saved. */
  readonly saved: Notes;
  readonly star: OnStar;
  readonly problem: string;
}

export interface NotesSource {
  readonly serverUrl: string;
  readonly fetch: BoardFetch;
  /** Waits this long (ms); tests pass a quick one. */
  readonly wait?: (ms: number) => Promise<void>;
}

/** The saved notes, and a ref that is current before the next draw. */
interface Store {
  readonly saved: Notes;
  readonly current: () => Notes;
  readonly replace: (next: Notes) => void;
  readonly put: (playerId: string, note: NoteOut | null) => void;
}

function useStore(): Store {
  const [saved, setSaved] = useState<Notes>(new Map());
  const ref = useRef(saved);
  const ways = useMemo(() => {
    const replace = (next: Notes): void => {
      ref.current = next;
      setSaved(next);
    };
    const put = (playerId: string, note: NoteOut | null): void => {
      const next = new Map(ref.current);
      if (note === null) next.delete(playerId);
      else next.set(playerId, note);
      replace(next);
    };
    return { current: () => ref.current, replace, put };
  }, []);
  return { saved, ...ways };
}

/** Saves for one player wait for each other, so the last one asked is the last one sent. */
function useTurns(): <T>(playerId: string, job: () => Promise<T>) => Promise<T> {
  const last = useRef(new Map<string, Promise<unknown>>());
  return useMemo(
    () =>
      <T>(playerId: string, job: () => Promise<T>): Promise<T> => {
        const next = (last.current.get(playerId) ?? Promise.resolve()).then(job);
        last.current.set(
          playerId,
          next.catch(() => undefined),
        );
        return next;
      },
    [],
  );
}

/** The notes as read, and how to send one and read them again. */
function useServer(source: NotesSource, token: string, attempt: number) {
  const store = useStore();
  const [readFailed, setReadFailed] = useState(false);
  // Whether the first read worked; a star waits for it, or it would save over a note.
  const firstRead = useRef<Promise<boolean>>(Promise.resolve(false));
  // Everything a request needs, as it is now.
  const now = useRef({ ...source, token });
  now.current = { ...source, token };

  const taken = (result: Result<NoteOut[]>): Notes | null => {
    setReadFailed(result.kind !== "ok");
    if (result.kind !== "ok") return null;
    const all = new Map(result.value.map((n) => [n.playerId, n]));
    store.replace(all);
    return all;
  };
  const readAll: NoteActions["readAll"] = async () => {
    const { fetch, serverUrl, token } = now.current;
    return taken(await loadNotes(fetch, serverUrl, token));
  };
  useEffect(() => {
    let live = true;
    const { fetch, serverUrl } = now.current;
    firstRead.current = loadNotes(fetch, serverUrl, token).then(
      (result) => live && taken(result) !== null,
    );
    return () => {
      live = false;
    };
  }, [source.fetch, source.serverUrl, token, attempt]);

  const send = (
    playerId: string,
    tag: Tag | null,
    note: string,
  ): Promise<Result<NoteOut | null>> => {
    const { fetch, serverUrl, token } = now.current;
    return saveNote(fetch, serverUrl, token, playerId, tag, note);
  };
  const ready = async (): Promise<boolean> =>
    (await firstRead.current) || (await readAll()) !== null;
  return { store, readFailed, readAll, ready, send };
}

type Server = ReturnType<typeof useServer>;

/** The stars pressed and not yet answered, by the id they are saved under. */
function useStarPresses(server: Server, inTurn: ReturnType<typeof useTurns>) {
  const [pressed, setPressed] = useState<ReadonlyMap<string, boolean>>(new Map());
  const latest = useRef(new Map<string, number>());
  /** True when saved, and when a later press has taken over. */
  const star: OnStar = (playerId, on) => {
    const id = noteId(playerId);
    if (id === null) return Promise.resolve(false);
    const press = (latest.current.get(id) ?? 0) + 1;
    latest.current.set(id, press);
    setPressed((old) => new Map(old).set(id, on));
    const overtaken = (): boolean => latest.current.get(id) !== press;
    return inTurn(id, async () => {
      if (overtaken()) return true;
      const ok = await putStar(server, id, on);
      if (overtaken()) return true;
      setPressed((old) => {
        const rest = new Map(old);
        rest.delete(id);
        return rest;
      });
      return ok;
    });
  };
  return { pressed, star };
}

/** Save the star over what the server holds, keeping the note; false when that failed. */
async function putStar(server: Server, id: string, on: boolean): Promise<boolean> {
  if (!(await server.ready())) return false;
  const next = starred(server.store.current(), id, on);
  const result = await server.send(id, next.tag, next.note);
  if (result.kind !== "ok") return false;
  server.store.put(id, result.value);
  return true;
}

/** Save these notes one after the other; stops at the first that fails, with why. */
async function restoreAll(
  server: Server,
  wait: (ms: number) => Promise<void>,
  list: Parameters<NoteActions["restore"]>[0],
  onWait: (() => void) | undefined,
): ReturnType<NoteActions["restore"]> {
  let done = 0;
  for (const n of list) {
    let result = await server.send(n.playerId, n.tag, n.note);
    // The server takes about 240 requests a minute from one address: wait, then go on.
    for (
      let tries = 0;
      tries < 3 && result.kind === "problem" && result.message === TOO_MANY;
      tries++
    ) {
      onWait?.();
      await wait(RATE_WAIT_MS);
      result = await server.send(n.playerId, n.tag, n.note);
    }
    if (result.kind !== "ok")
      return { done, failed: result.kind === "problem" ? result.message : NO_KEY };
    server.store.put(n.playerId, result.value);
    done += 1;
  }
  return { done, failed: null };
}

const sleep = (ms: number): Promise<void> => new Promise((r) => setTimeout(r, ms));

export function useNotes(source: NotesSource, token: string, attempt: number): NotesState {
  const server = useServer(source, token, attempt);
  const { store, readFailed, readAll } = server;
  const inTurn = useTurns();
  const [problem, setProblem] = useState("");
  const [pasted, setPasted] = useState<Pasted | null>(null);
  const { pressed, star } = useStarPresses(server, inTurn);

  const save: NoteActions["save"] = (playerId, tag, note) =>
    inTurn(playerId, async () => {
      const result = await server.send(playerId, tag, note);
      if (result.kind !== "ok") {
        setProblem(result.kind === "problem" ? result.message : NO_KEY);
        return false;
      }
      setProblem("");
      store.put(playerId, result.value);
      return true;
    });
  const restore: NoteActions["restore"] = (list, onWait) =>
    restoreAll(server, source.wait ?? sleep, list, onWait);

  const byId = useMemo(() => shown(store.saved, pressed), [store.saved, pressed]);
  // The same functions for the page's life: a row kept as drawn must not hold old ones.
  const ways = useRef({ save, star });
  ways.current = { save, star };
  const stable = useMemo(
    () => ({
      save: (...args: Parameters<NoteActions["save"]>) => ways.current.save(...args),
      star: (...args: Parameters<OnStar>) => ways.current.star(...args),
    }),
    [],
  );
  const listOrder = useListOrder(source, token, attempt, store.saved);
  const read = { byId, saved: store.saved, ...stable, listOrder, readFailed, readAll };
  return { ...read, restore, problem, pasted, setPasted };
}

/** The saved notes with the stars still on their way over them. */
function shown(saved: Notes, pressed: ReadonlyMap<string, boolean>): Notes {
  let all: Notes = saved;
  for (const [id, on] of pressed) {
    const next = starred(all, id, on);
    const updatedAt = saved.get(id)?.updatedAt ?? "";
    const note: NoteOut = { ...next, updatedAt };
    all = withTag(all, note) as Notes;
  }
  return all;
}
