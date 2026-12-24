/**
 * Mending the parts of a channel message that are not the pick itself.
 *
 * Right after a deploy the page (the extension) and the server can be different
 * versions, and an odd or missing optional field must then cost only the part of the
 * panel that shows it, never the whole message and never the best pick. `parseMessage`
 * refuses a message whose required parts are wrong; what it leaves unchecked is read
 * here: a bad part is dropped (or made safe) and said in the list this returns, which
 * the channel passes to the log. A well-formed message is not changed and gives [].
 *
 * Mended: the auction sheet of an advice (a bad scalar or list drops the sheet, a bad
 * item drops the item), the research note, the history of a report, and the money and
 * slot counts of a board.
 */

type Json = Record<string, unknown>;

const isObject = (value: unknown): value is Json =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);
const isCount = (value: unknown): value is number =>
  isNumber(value) && Number.isInteger(value) && value >= 0;
const isText = (value: unknown): value is string => typeof value === "string";
const isNumberOrNull = (value: unknown): boolean => value === null || isNumber(value);
const isTextOrNull = (value: unknown): boolean => value === null || isText(value);

const OPTION_NUMBERS = ["bidUpTo", "gain", "points", "price", "worth"] as const;
const AUCTION_NUMBERS = [
  "budgetLeft",
  "dollarsPerPoint",
  "maxBid",
  "myDollarsPerPoint",
  "othersMaxBid",
  "pricesMissing",
  "roomHeat",
  "roomMoney",
  "spotsLeft",
] as const;

/** An optional field an older or newer server may leave out reads as null. */
function nullIfMissing(option: Json, key: string): void {
  if (option[key] === undefined) option[key] = null;
}

function validOption(option: unknown): boolean {
  if (!isObject(option)) return false;
  for (const key of ["priceLow", "priceHigh"]) nullIfMissing(option, key);
  for (const key of ["position", "nflTeam"]) nullIfMissing(option, key);
  return (
    isText(option.playerId) &&
    isText(option.name) &&
    OPTION_NUMBERS.every((key) => isNumber(option[key])) &&
    isNumberOrNull(option.priceLow) &&
    isNumberOrNull(option.priceHigh) &&
    isTextOrNull(option.position) &&
    isTextOrNull(option.nflTeam)
  );
}

/** Keep the good items of a list; false when it is not a list. */
function keepGood(owner: Json, key: string, notes: string[]): boolean {
  const list = owner[key];
  if (!Array.isArray(list)) return false;
  const good = list.filter(validOption);
  if (good.length !== list.length) {
    notes.push(`dropped ${list.length - good.length} bad item(s) of auction.${key}`);
    owner[key] = good;
  }
  return true;
}

function mendAuction(draft: Json, notes: string[]): void {
  const auction = draft.auction;
  if (auction === undefined || auction === null) return;
  if (!isObject(auction) || !auctionReadable(auction, notes)) {
    notes.push("dropped the auction sheet (a part of it was not readable)");
    delete draft.auction;
    return;
  }
  const block = auction.onBlock;
  if (block !== undefined && block !== null && !validOption(block)) {
    notes.push("dropped auction.onBlock");
    auction.onBlock = null;
  } else if (block === undefined) {
    auction.onBlock = null;
  }
}

/** The lists and numbers of an auction sheet; its bad list items are dropped. */
function auctionReadable(auction: Json, notes: string[]): boolean {
  if (auction.nominate === undefined) auction.nominate = [];
  return (
    keepGood(auction, "options", notes) &&
    keepGood(auction, "nominate", notes) &&
    AUCTION_NUMBERS.every((key) => isNumber(auction[key]))
  );
}

function researchReadable(research: Json): boolean {
  if (typeof research.used !== "boolean" || !isTextOrNull(research.reason)) return false;
  return !research.used || (isCount(research.players) && isTextOrNull(research.newest));
}

function mendResearch(message: Json, notes: string[]): void {
  const research = message.research;
  if (research === undefined || research === null) return;
  if (isObject(research) && researchReadable(research)) return;
  notes.push("dropped the research note (it was not readable)");
  message.research = null;
}

/** Repairs for an advice message. */
export function mendAdvice(message: Json): string[] {
  const notes: string[] = [];
  if (isObject(message.advice)) mendAuction(message.advice, notes);
  mendResearch(message, notes);
  return notes;
}

function historyReadable(history: Json): boolean {
  const { managers, notes } = history;
  return (
    Array.isArray(managers) &&
    managers.every((m) => isObject(m) && isText(m.managerId)) &&
    Array.isArray(notes) &&
    notes.every(isText)
  );
}

/** Repairs for a report: a history that cannot be read is left out. */
export function mendAvailability(message: Json): string[] {
  const report = message.report;
  if (!isObject(report)) return [];
  const history = report.history;
  if (history === undefined || history === null) return [];
  if (isObject(history) && historyReadable(history)) return [];
  report.history = null;
  return ["dropped the report's history (it was not readable)"];
}

function mendMoney(owner: Json, keys: readonly string[], where: string, notes: string[]): void {
  for (const key of keys) {
    if (isNumberOrNull(owner[key])) continue;
    owner[key] = null;
    notes.push(`${where}.${key} was not a number`);
  }
}

function mendSlots(context: Json, notes: string[]): void {
  const roster = context.roster;
  if (!isObject(roster) || !isObject(roster.slots)) return;
  const entries = Object.entries(roster.slots);
  const good = entries.filter(([, count]) => isCount(count));
  if (good.length === entries.length) return;
  notes.push(`dropped ${entries.length - good.length} roster slot(s) (counts not readable)`);
  roster.slots = Object.fromEntries(good);
}

/** Repairs for a board: money fields are made null, a bad slot count is left out. */
export function mendLive(message: Json): string[] {
  const notes: string[] = [];
  const snapshot = message.snapshot;
  if (!isObject(snapshot)) return notes;
  if (isObject(snapshot.context)) mendSlots(snapshot.context, notes);
  for (const team of Array.isArray(snapshot.teams) ? snapshot.teams : []) {
    if (!isObject(team)) continue;
    mendMoney(team, ["budgetLeft", "budgetSpent", "maxBid"], "team", notes);
    for (const entry of Array.isArray(team.entries) ? team.entries : []) {
      if (isObject(entry)) mendMoney(entry, ["auctionAmount"], "entry", notes);
    }
  }
  for (const pick of Array.isArray(snapshot.picks) ? snapshot.picks : []) {
    if (isObject(pick)) mendMoney(pick, ["auctionAmount"], "pick", notes);
  }
  return notes;
}

/** Mend a checked message of this type in place; what was changed, in words. */
export function mendMessage(type: string, value: Json): string[] {
  switch (type) {
    case "advice":
      return mendAdvice(value);
    case "availability":
      return mendAvailability(value);
    case "live":
      return mendLive(value);
    default:
      return [];
  }
}
