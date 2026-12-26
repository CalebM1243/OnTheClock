/**
 * Which values the dynasty page opens on: the ones for the person's own league (issue #1404).
 * A quarterback is worth far more where two can start, so a superflex league opened on 1 QB
 * values reads every quarterback wrong.
 *
 * "Your league" (site/league-setup.ts) holds the lineup; the two facts needed here are read
 * from the record itself, because that module would add a tenth to this page's weight. A
 * league that was only named, on the League page, has no lineup of its own there yet: it is
 * read before the values are asked for, and nothing is saved. A read that fails or is slow
 * leaves 1 QB, as with no league at all.
 */
import { useEffect, useState } from "preact/hooks";

import type { TradeFormat } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { DynastyFetch } from "./load";

/** `SETUP_KEY` of site/league-setup.ts (a test holds them the same). */
export const LEAGUE_KEY = "ontheclock.setup.v1";
/** The longest the values wait for the league's lineup. */
export const LEAGUE_WAIT_MS = 5_000;

export interface OwnFormat {
  readonly format: TradeFormat;
  /** The league to name when its values are not the usual 1 QB ones. */
  readonly league: string | null;
}

const USUAL: OwnFormat = { format: "1qb", league: null };

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const count = (v: unknown): number => (typeof v === "number" ? v : 0);

/** The values for a lineup: two quarterbacks, or a superflex spot, are the superflex ones. */
export function ownFormat(slots: unknown, name: unknown): OwnFormat {
  if (!isRecord(slots) || (count(slots.SUPER_FLEX) < 1 && count(slots.QB) < 2)) return USUAL;
  const league = typeof name === "string" ? name.trim().slice(0, 60) : "";
  return { format: "sf", league: league === "" ? "your league" : league };
}

/** What the saved league says, or `null` when it was only named and has to be read. */
export function savedFormat(storage: TextStore): OwnFormat | null {
  try {
    const saved: unknown = JSON.parse(storage.getItem(LEAGUE_KEY) ?? "null");
    if (!isRecord(saved)) return USUAL;
    if (saved.settingsRead === false) return null;
    return ownFormat(saved.slots, isRecord(saved.source) ? saved.source.name : null);
  } catch {
    return USUAL; // blocked storage, or a damaged save
  }
}

/** The league's own format; `null` while it is being read. */
export function useOwnFormat(
  storage: TextStore,
  fetch: DynastyFetch,
  serverUrl: string,
  token: string,
): OwnFormat | null {
  const [saved] = useState(() => savedFormat(storage));
  const [read, setRead] = useState<OwnFormat | null>(null);
  useEffect(() => {
    if (saved !== null) return;
    let live = true;
    const settle = (found: OwnFormat): void => {
      if (!live) return;
      live = false;
      clearTimeout(timer);
      setRead(found);
    };
    const timer = setTimeout(() => settle(USUAL), LEAGUE_WAIT_MS);
    setRead(null);
    void import("./read-format")
      .then(({ readFormat }) => readFormat(storage, fetch, serverUrl, token))
      .then((found) => settle(found ?? USUAL))
      .catch(() => settle(USUAL));
    return () => {
      live = false;
      clearTimeout(timer);
    };
    // Again with a new key: signed out, the league could not be read.
  }, [saved, storage, fetch, serverUrl, token]);
  return saved ?? read;
}
