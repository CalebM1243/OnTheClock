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

/** A signed amount of points that never shows a sign on zero ("0", not "+0" or "−0"),
 * with `minus` as the minus sign (a typographic one in the panel). */
export function signedPoints(value: number, minus = "-"): string {
  const text = points(value);
  if (text === "" || text === "0") return text;
  return value < 0 ? `${minus}${text}` : `+${text}`;
}

export { ordinal } from "./ordinal";

/** "0:52", "12:05"; a slow draft's "7 h 59 min" or "1 d 3 h". */
export function clockText(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  if (whole >= 86_400)
    return `${Math.floor(whole / 86_400)} d ${Math.floor((whole % 86_400) / 3600)} h`;
  if (whole >= 3600) return `${Math.floor(whole / 3600)} h ${Math.floor((whole % 3600) / 60)} min`;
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

const CRITERIA: Readonly<Record<string, string>> = {
  injury_risk: "Injury risk",
  usage_role: "Role and usage",
  scheme_team: "Team and scheme",
  efficiency_talent: "Talent",
  age_arc: "Age",
  off_field: "Off the field",
  upside_contingency: "Upside",
};

/** What to call a research criterion: its name, or for one this version does not
 * know (the list can grow on the server), its key in plain words. */
export function criterionName(criterion: string): string {
  const known = CRITERIA[criterion];
  if (known !== undefined) return known;
  const words = criterion.replace(/_/g, " ").trim().slice(0, 40);
  return words === "" ? "Research" : words.charAt(0).toUpperCase() + words.slice(1);
}

/** A link the panel may show: a plain http or https address, as `href` and the host
 * name the person sees. Anything else (``javascript:``, ``data:``, a broken
 * address) is no link at all. */
export function safeLink(text: string): { readonly href: string; readonly host: string } | null {
  if (typeof text !== "string" || text.length > 500) return null;
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    return null;
  }
  if ((url.protocol !== "https:" && url.protocol !== "http:") || url.hostname === "") return null;
  if (url.username !== "" || url.password !== "") return null;
  return { href: url.href, host: url.hostname.replace(/^www\./, "") };
}

/** "J. Gibbs", "A. St. Brown"; a defense (or a single word) keeps its whole name. */
export function shortName(name: string, position: string | null): string {
  const [first, ...rest] = name.split(" ");
  if (position === "DEF" || first === undefined || rest.length === 0) return name;
  return `${first.charAt(0)}. ${rest.join(" ")}`;
}
