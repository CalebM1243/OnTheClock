/** The order of "My list" on the Board page: read with the notes, shown at once when
 * changed, and saved half a second after the last move. */
import { useEffect, useMemo, useRef, useState } from "preact/hooks";

import type { NoteOut } from "../core/api.gen";
import { ORDER_PATH, readOrder } from "../core/list-order";
import { LIST_TAGS } from "../core/my-list";
import { LOAD_TIMEOUT_MS, call, type BoardFetch } from "./load";

export const SAVE_AFTER_MS = 500;

export interface ListOrder {
  /** `null` until it is read: nothing may be moved, or a save would replace it unseen. */
  readonly players: readonly string[] | null;
  readonly readFailed: boolean;
  readonly saveFailed: boolean;
  readonly set: (players: readonly string[]) => void;
  readonly retry: () => void;
}

interface Source {
  readonly serverUrl: string;
  readonly fetch: BoardFetch;
}

function read(body: unknown): string[] | undefined {
  return readOrder(body) ?? undefined;
}

export function useListOrder(
  source: Source,
  token: string,
  attempt: number,
  notes: ReadonlyMap<string, NoteOut>,
): ListOrder {
  const [players, setPlayers] = useState<readonly string[] | null>(null);
  const [readFailed, setReadFailed] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const saver = useSaver(source, token, setSaveFailed);
  useEffect(() => {
    let live = true;
    const { fetch, serverUrl } = source;
    void call(fetch, serverUrl, token, ORDER_PATH, {}, read, LOAD_TIMEOUT_MS).then((result) => {
      if (!live) return;
      setReadFailed(result.kind !== "ok");
      if (result.kind === "ok") setPlayers(result.value);
    });
    return () => {
      live = false;
    };
  }, [source.fetch, source.serverUrl, token, attempt]);
  useLeavers(notes, setPlayers);
  const set = (next: readonly string[]): void => {
    setPlayers(next);
    saver.later(next);
  };
  return { players, readFailed, saveFailed, set, retry: saver.now };
}

/** A player taken off the list loses his place, as the server drops it. */
function useLeavers(
  notes: ReadonlyMap<string, NoteOut>,
  change: (next: (old: readonly string[] | null) => readonly string[] | null) => void,
): void {
  const listed = useRef(new Set<string>());
  useEffect(() => {
    const now = new Set(
      [...notes.values()]
        .filter((n) => n.tag !== null && LIST_TAGS.includes(n.tag))
        .map((n) => n.playerId),
    );
    const gone = new Set([...listed.current].filter((id) => !now.has(id)));
    listed.current = now;
    if (gone.size > 0) change((old) => old?.filter((id) => !gone.has(id)) ?? null);
  }, [notes]);
}

/** Saves the latest order, one request at a time, half a second after the last change. A
 * page being left sends what is waiting. */
function useSaver(source: Source, token: string, failed: (failed: boolean) => void) {
  const now = useRef({ ...source, token });
  now.current = { ...source, token };
  const latest = useRef<readonly string[]>([]);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const sending = useRef(Promise.resolve());
  const saver = useMemo(() => {
    const send = (): void => {
      clearTimeout(timer.current);
      timer.current = undefined;
      sending.current = sending.current.then(async () => {
        const { fetch, serverUrl, token } = now.current;
        const init = { method: "PUT" as const, body: { players: latest.current } };
        const result = await call(fetch, serverUrl, token, ORDER_PATH, init, read, LOAD_TIMEOUT_MS);
        failed(result.kind !== "ok");
      });
    };
    const later = (players: readonly string[]): void => {
      latest.current = players;
      clearTimeout(timer.current);
      timer.current = setTimeout(send, SAVE_AFTER_MS);
    };
    return { later, now: send };
  }, []);
  useEffect(() => {
    const leave = (): void => {
      if (timer.current !== undefined) saver.now();
    };
    window.addEventListener("pagehide", leave);
    return () => window.removeEventListener("pagehide", leave);
  }, [saver]);
  return saver;
}
