/**
 * What the extension has read of the person's ESPN leagues, from both copies the server
 * keeps: the waivers read (team count, lineup) and the practice read (name, draft order,
 * scoring, budget). The prep pages' "Your league" bar takes its settings from here, so a
 * league has one draft spot, one scoring and one name on every page. A failed read is an
 * empty list: what a page already has is never lost.
 */
import type { EspnLeagueKept } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { loadEspnLeagues, request, type LeagueFetch } from "../league/load";
import {
  MAX_TEAMS,
  fitTeams,
  scoringWords,
  sizeNote,
  type LeagueSetup,
  type Scoring,
} from "./league-setup";

export interface EspnKnown {
  readonly leagueId: string;
  readonly name: string | null;
  readonly teams: number | null;
  readonly slots: EspnLeagueKept["slots"];
  /** ESPN's draft spot for the person: null until ESPN sets a whole order (and always for
   * an auction). */
  readonly draftSlot: number | null;
  readonly scoring: Scoring | null;
  readonly tePremium: number | null;
  readonly passTd: 4 | 6 | null;
  readonly budget: number | null;
  /** Null when only the waivers read exists, which doesn't say. */
  readonly auction: boolean | null;
}

const LOAD_MS = 15_000;

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const orNull = <T>(v: unknown, ok: (x: unknown) => x is T): T | null => (ok(v) ? v : null);
const isWhole = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v > 0;
const isNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const isText = (v: unknown): v is string => typeof v === "string" && v !== "";
const isScoring = (v: unknown): v is Scoring => v === "ppr" || v === "half" || v === "std";
const isPassTd = (v: unknown): v is 4 | 6 => v === 4 || v === 6;

/** A practice read as the pages use it. Every field is checked: an older server leaves the
 * newer ones out, and what is missing is "not known", never a guess. */
function fromPractice(raw: unknown): EspnKnown | null {
  if (!isRecord(raw) || typeof raw.leagueId !== "string") return null;
  return {
    leagueId: raw.leagueId,
    name: orNull(raw.name, isText),
    teams: orNull(raw.teams, isWhole),
    slots: isRecord(raw.slots) ? raw.slots : {},
    draftSlot: orNull(raw.draftSlot, isWhole),
    scoring: orNull(raw.scoring, isScoring),
    tePremium: orNull(raw.tePremium, isNumber),
    passTd: orNull(raw.passTd, isPassTd),
    budget: orNull(raw.budget, isWhole),
    auction: typeof raw.draftType === "string" ? raw.draftType === "auction" : null,
  };
}

const fromKept = (k: EspnLeagueKept): EspnKnown => ({
  leagueId: k.leagueId,
  name: null,
  teams: k.teams,
  slots: k.slots,
  draftSlot: null,
  scoring: null,
  tePremium: null,
  passTd: null,
  budget: null,
  auction: null,
});

/** Both copies of each league, merged by league id: the practice read's values win, the
 * waivers read's lineup stays when it has one (it is read every week). Leagues whose
 * season is over are left out. */
export function mergeKnown(
  kept: readonly EspnLeagueKept[],
  practice: unknown,
): readonly EspnKnown[] {
  const byId = new Map<string, EspnKnown>();
  for (const p of Array.isArray(practice) ? practice : []) {
    const known = fromPractice(p);
    if (known !== null) byId.set(known.leagueId, known);
  }
  for (const k of kept) {
    if (k.seasonOver) continue;
    const have = byId.get(k.leagueId);
    byId.set(
      k.leagueId,
      have === undefined
        ? fromKept(k)
        : {
            ...have,
            teams: have.teams ?? k.teams,
            slots: Object.keys(k.slots).length > 0 ? k.slots : have.slots,
          },
    );
  }
  return [...byId.values()].filter((l) => l.teams !== null || Object.keys(l.slots).length > 0);
}

/** Every ESPN league the extension has read for this person. Never throws. */
export async function loadKnownEspn(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
): Promise<readonly EspnKnown[]> {
  const [kept, practice] = await Promise.all([
    loadEspnLeagues(fetchFn, baseUrl, token, LOAD_MS),
    // The practice read: anything but a list is "nothing read" (`mergeKnown` checks it).
    request<unknown>(
      fetchFn,
      baseUrl,
      token,
      "/api/v1/practice/espn-leagues",
      async (answer) => (answer.status === 200 ? answer.json() : []),
      LOAD_MS,
    ),
  ]);
  return mergeKnown(kept.kind === "ok" ? kept.leagues : [], practice);
}

export const NO_ORDER = "Draft spot not set on ESPN yet. If you know yours, set it under Change.";

/** The setup fields a league read gives: only what ESPN said. The draft spot is ESPN's own
 * or "not known" (0), never the last league's; scoring stays "check this" unless ESPN's
 * numbers are exactly one of the three. */
export function setupFromKnown(known: EspnKnown, setup: LeagueSetup): Partial<LeagueSetup> {
  const name = (known.name ?? "").trim();
  return {
    source:
      name === ""
        ? { kind: "espn", id: known.leagueId }
        : { kind: "espn", id: known.leagueId, name },
    platform: "espn",
    teams: known.teams === null ? setup.teams : fitTeams(known.teams),
    slot: known.draftSlot === null ? 0 : Math.min(known.draftSlot, MAX_TEAMS),
    ...(known.scoring === null
      ? { scoringChecked: false }
      : { scoring: known.scoring, scoringChecked: true }),
    ...(known.tePremium === null ? {} : { tePremium: known.tePremium }),
    ...(known.passTd === null ? {} : { passTd: known.passTd }),
    ...(known.auction === null ? {} : { auction: known.auction }),
    ...(known.budget === null ? {} : { budget: known.budget }),
    ...(Object.keys(known.slots).length > 0 ? { slots: known.slots } : {}),
  };
}

/** What to say after a league is filled in (a size the pages can't take, no order set). */
export function wordsAfterFill(known: EspnKnown): string {
  const size = known.teams === null ? "" : sizeNote(known.teams);
  const noOrder = known.auction !== true && known.draftSlot === null;
  return `${size}${noOrder ? NO_ORDER : ""}`;
}

// ------------------------------------------------------- what changed on ESPN

const SEEN_KEY = "ontheclock.espn.seen.v1";

interface Seen {
  readonly slot: number | null;
  readonly teams: number | null;
  readonly scoring: Scoring | null;
}

function seenMap(store: TextStore): Record<string, Seen> {
  try {
    const raw: unknown = JSON.parse(store.getItem(SEEN_KEY) ?? "{}");
    return typeof raw === "object" && raw !== null ? (raw as Record<string, Seen>) : {};
  } catch {
    return {};
  }
}

const seenOf = (known: EspnKnown): Seen => ({
  slot: known.draftSlot,
  teams: known.teams === null ? null : fitTeams(known.teams),
  scoring: known.scoring,
});

/** Remember what ESPN said now, so a later change can be told from the person's own edit. */
export function rememberSeen(store: TextStore, known: EspnKnown): void {
  try {
    store.setItem(SEEN_KEY, JSON.stringify({ ...seenMap(store), [known.leagueId]: seenOf(known) }));
  } catch {
    // Private browsing or a full store: the next visit says nothing more.
  }
}

/** Changes ESPN made to the league this page uses, compared with the page's setup: the
 * values to take and one line for each. A value the person set after ESPN's last word is
 * left alone (ESPN has not changed since), and an unread value (null) is never a change. */
export function changesOnEspn(
  store: TextStore,
  known: EspnKnown,
  setup: LeagueSetup,
): { readonly patch: Partial<LeagueSetup>; readonly lines: readonly string[] } {
  const was = seenMap(store)[known.leagueId];
  const now = seenOf(known);
  const patch: { -readonly [K in keyof LeagueSetup]?: LeagueSetup[K] } = {};
  const lines: string[] = [];
  const moved = (before: unknown, after: unknown): boolean => was === undefined || before !== after;
  if (now.slot !== null && now.slot !== setup.slot && moved(was?.slot, now.slot)) {
    patch.slot = now.slot;
    lines.push(
      setup.slot === 0
        ? `ESPN has your draft spot: ${now.slot}.`
        : `Your draft spot changed on ESPN: was ${setup.slot}, now ${now.slot}.`,
    );
  }
  if (now.teams !== null && now.teams !== setup.teams && moved(was?.teams, now.teams)) {
    patch.teams = now.teams;
    lines.push(`Your league's size changed on ESPN: was ${setup.teams}, now ${now.teams}.`);
  }
  if (now.scoring !== null && now.scoring !== setup.scoring && moved(was?.scoring, now.scoring)) {
    patch.scoring = now.scoring;
    patch.scoringChecked = true;
    lines.push(
      `Your league's scoring changed on ESPN: was ${scoringWords(setup.scoring)}, now ${scoringWords(now.scoring)}.`,
    );
  }
  return { patch, lines };
}
