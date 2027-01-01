/**
 * The leagues the "Your league" switch offers (#2713), from what this browser holds: the
 * drafts still to come that the last list of leagues kept, the League page's choices, the
 * league in use and those with a preparation kept. Nothing is asked of a server.
 */
import type { TextStore } from "../dashboard/remembered";
import { DRAFTS_KEY, type KeptDraft } from "../league/draft-note";
import { ESPN_CHOICE_KEY, loadChoice, loadYahooChoice } from "../league/load";
import { cleanSetup, type LeagueSetup, type Source } from "./league-setup";
import { loadReady } from "./ready";
import { keptSetups, setupKey } from "./setups";

export interface Entry {
  readonly key: string;
  readonly source: Source;
  /** When its draft starts (epoch ms), or null when no date is known. */
  readonly start: number | null;
}

const named = (kind: "sleeper" | "espn" | "yahoo", id: string, name: string | undefined): Source =>
  name === undefined || name === "" ? { kind, id } : { kind, id, name };

function comingDrafts(store: TextStore): readonly KeptDraft[] {
  try {
    const raw = JSON.parse(store.getItem(DRAFTS_KEY) ?? "null") as { drafts?: unknown } | null;
    return Array.isArray(raw?.drafts) ? (raw.drafts as KeptDraft[]) : [];
  } catch {
    return [];
  }
}

function chosenOnLeaguePage(store: TextStore): readonly Source[] {
  const out: Source[] = [];
  try {
    const sleeper = loadChoice(store);
    if (sleeper !== null) out.push(named("sleeper", sleeper.leagueId, sleeper.name));
    const yahoo = loadYahooChoice(store);
    if (yahoo !== null) out.push(named("yahoo", yahoo.leagueId, yahoo.name));
    const espn = store.getItem(ESPN_CHOICE_KEY);
    if (espn !== null && /^\d{1,20}$/.test(espn)) out.push(named("espn", espn, undefined));
  } catch {
    // Blocked storage: the others stand.
  }
  return out;
}

/** Soonest draft first, then those with no date; empty when there is only one league, so
 * that person sees no switch. With two or more, their own typed rules are one more. */
export function switchEntries(store: TextStore, current: LeagueSetup): readonly Entry[] {
  const found = new Map<string, Entry>();
  const facts = loadReady(store).facts;
  const add = (source: Source, start: number | null = null): void => {
    if (source.kind === "typed") return;
    const key = setupKey(source);
    const was = found.get(key);
    const best = was !== undefined && "name" in was.source ? was.source : source;
    const date = start ?? was?.start ?? facts[`${source.kind}:${source.id}`]?.dateMs ?? null;
    found.set(key, { key, source: best, start: date });
  };
  for (const d of comingDrafts(store)) add(named(d.platform, d.leagueId, d.name), d.start);
  add(current.source);
  for (const one of keptSetups(store)) add(cleanSetup(one.setup).source);
  for (const source of chosenOnLeaguePage(store)) add(source);
  if (found.size < 2) return [];
  const at = (e: Entry): number => e.start ?? Number.MAX_SAFE_INTEGER;
  const list = [...found.values()].sort((a, b) => at(a) - at(b) || a.key.localeCompare(b.key));
  return [...list, { key: "typed", source: { kind: "typed" }, start: null }];
}
