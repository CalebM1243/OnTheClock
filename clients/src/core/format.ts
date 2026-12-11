/** Small pieces of wording shared by the views. */
import type { DraftContext, Manager } from "./api.gen";

/** "3.07": round and pick within the round, as draft rooms write it. */
export function pickLabel(pickNo: number, teams: number): string {
  if (!Number.isInteger(pickNo) || pickNo < 1 || !Number.isInteger(teams) || teams < 1) return "";
  const round = Math.ceil(pickNo / teams);
  const inRound = pickNo - (round - 1) * teams;
  return `${round}.${String(inRound).padStart(2, "0")}`;
}

/** A chance as a whole percentage. Never "0%" or "100%" for something that is only
 * nearly so: those read as certainties. */
export function percent(chance: number): string {
  if (!Number.isFinite(chance)) return "";
  const clamped = Math.min(1, Math.max(0, chance));
  if (clamped > 0 && clamped < 0.01) return "<1%";
  if (clamped < 1 && clamped > 0.99) return ">99%";
  return `${Math.round(clamped * 100)}%`;
}

/** Points with one decimal under ten, none above: "+4.5", "+38". */
export function points(value: number): string {
  if (!Number.isFinite(value)) return "";
  const magnitude = Math.abs(value);
  const text = magnitude < 9.95 ? magnitude.toFixed(1).replace(/\.0$/, "") : magnitude.toFixed(0);
  return text;
}

export function signed(value: number): string {
  const text = points(value);
  if (text === "" || text === "0") return text;
  return value < 0 ? `-${text}` : `+${text}`;
}

export function ordinal(n: number): string {
  const tens = n % 100;
  if (tens >= 11 && tens <= 13) return `${n}th`;
  switch (n % 10) {
    case 1:
      return `${n}st`;
    case 2:
      return `${n}nd`;
    case 3:
      return `${n}rd`;
    default:
      return `${n}th`;
  }
}

/** "0:52", "12:05". */
export function clockText(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

const SLOT_NAMES: Readonly<Record<string, string>> = {
  FLEX: "FLEX",
  WRRB_FLEX: "WR/RB",
  REC_FLEX: "WR/TE",
  SUPER_FLEX: "SUPERFLEX",
  IDP_FLEX: "IDP",
  BN: "bench",
};

export function slotName(slot: string): string {
  return SLOT_NAMES[slot] ?? slot;
}

/** What to call a team: its name, else the person's, else its column. Names come
 * from other people and can be anything, so they are cut to a sane length here and
 * only ever rendered as text. */
export function managerName(manager: Manager | undefined, slot: number | null): string {
  const name = (manager?.teamName ?? "").trim() || (manager?.displayName ?? "").trim();
  if (name !== "") return name.length > 40 ? `${name.slice(0, 39)}…` : name;
  const column = slot ?? manager?.draftSlot ?? null;
  return column === null ? "A team" : `Team ${column}`;
}

/** The board column of each manager. */
export function slotsByManager(context: DraftContext): Map<string, number> {
  const out = new Map<string, number>();
  for (const [slot, managerId] of Object.entries(context.slotToManagerId)) {
    const column = Number(slot);
    if (managerId !== undefined && Number.isInteger(column)) out.set(managerId, column);
  }
  return out;
}
