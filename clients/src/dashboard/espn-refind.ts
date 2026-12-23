/**
 * Finds an ESPN draft again after a server restart.
 *
 * The extension starts a new feed (a new id) when the server comes back, and the
 * server's note that the old one moved is gone, so the page's channel is answered
 * "not found" for good. While that is so, this asks `GET /api/v1/espn/feeds/mine`
 * every `REFIND_EVERY_MS`, one request at a time, for up to `REFIND_FOR_MS`. When
 * exactly one listed draft is the one being followed (same league name, same number of
 * teams) it hands that over; at the limit it stops asking.
 */
import { useEffect, useRef, useState } from "preact/hooks";

import type { Refind } from "../core/view";
import { REQUEST_MS, readDrafts, type EspnDraft, type ReadFeeds } from "./espn-drafts";

export const REFIND_EVERY_MS = 3_000;
export const REFIND_FOR_MS = 3 * 60_000;

/** What is known of the draft being followed that a new feed of it would share. */
export interface DraftShape {
  readonly leagueName: string | null;
  readonly teams: number;
}

/** The one listed draft that is `shape`; null when none or more than one is. */
export function matchingDraft(
  drafts: readonly EspnDraft[],
  shape: DraftShape,
  followed: string,
): EspnDraft | null {
  const same = drafts.filter(
    (draft) =>
      draft.feedId !== followed &&
      draft.leagueName === shape.leagueName &&
      draft.teams === shape.teams,
  );
  return same.length === 1 ? (same[0] ?? null) : null;
}

export const browserReadFeeds: ReadFeeds = (url, init) =>
  fetch(url, { ...init, credentials: "same-origin", cache: "no-store" });

/** While `active`, look for the draft again; returns "searching" meanwhile, "lost"
 * once given up, and null when not `active`. */
export function useRefind(args: {
  readonly active: boolean;
  /** The feeds address; null when the server address is not usable. */
  readonly url: string | null;
  readonly token: string;
  readonly read: ReadFeeds;
  readonly shape: DraftShape | null;
  readonly followed: string | null;
  readonly onFound: (draft: EspnDraft) => void;
}): Refind | null {
  const [outcome, setOutcome] = useState<Refind | null>(null);
  const found = useRef(args.onFound);
  found.current = args.onFound;
  const { active, url, token, read, shape, followed } = args;
  const shapeTeams = shape?.teams ?? null;
  const shapeLeague = shape?.leagueName ?? null;
  useEffect(() => {
    if (!active) {
      setOutcome(null);
      return undefined;
    }
    if (url === null || followed === null || shapeTeams === null) {
      setOutcome("lost");
      return undefined;
    }
    setOutcome("searching");
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let asking: AbortController | null = null;
    const until = Date.now() + REFIND_FOR_MS;
    const look = async (): Promise<void> => {
      if (!live) return;
      if (Date.now() >= until) {
        setOutcome("lost");
        return;
      }
      const controller = new AbortController();
      asking = controller;
      const late = setTimeout(() => controller.abort(), REQUEST_MS);
      try {
        const headers: Record<string, string> =
          token === "" ? {} : { Authorization: `Bearer ${token}` };
        const answer = await read(url, { headers, signal: controller.signal });
        if (!live) return;
        if (answer.status === 401 || answer.status === 403) {
          // A key the server won't take does not become right by asking again.
          setOutcome("lost");
          return;
        }
        const drafts = answer.ok ? readDrafts(await answer.json()) : null;
        const match =
          drafts === null
            ? null
            : matchingDraft(drafts, { leagueName: shapeLeague, teams: shapeTeams }, followed);
        if (live && match !== null) {
          live = false;
          found.current(match);
          return;
        }
      } catch {
        // Offline or given up on: the next look tries again.
      } finally {
        clearTimeout(late);
        asking = null;
      }
      if (live) timer = setTimeout(() => void look(), REFIND_EVERY_MS);
    };
    timer = setTimeout(() => void look(), REFIND_EVERY_MS);
    return () => {
      live = false;
      clearTimeout(timer);
      asking?.abort();
    };
  }, [active, url, token, read, shapeTeams, shapeLeague, followed]);
  return active ? (outcome ?? "searching") : null;
}
