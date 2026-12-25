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
 * Mended: the auction sheet of an advice (what the bids need, `budgetLeft`, `maxBid` and
 * `spotsLeft`, or a list with no readable item drops the sheet; a bad item drops the
 * item; a bad figure only for a line of the panel leaves that line out), the research
 * note, the history of a report, and the money and slot counts of a board.
 *
 * The panel must not state something false for what was left out: a dropped sheet sets
 * `auctionUnreadable` and dropped items set `auctionItemsDropped` on the advice message,
 * and the view says so (see `AUCTION_UNREADABLE` in view.ts).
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
/** What the bids themselves need: without any of these the sheet is left out. */
const AUCTION_NEEDED = ["budgetLeft", "maxBid", "spotsLeft"] as const;
/** Figures that only feed a line of the panel: a bad one leaves out that line (NaN for
 * the room's heat, which the view reads as "no line"; 0 where nothing is said of it). */
const AUCTION_LINES: Readonly<Record<string, number>> = {
  dollarsPerPoint: 0,
  myDollarsPerPoint: 0,
  othersMaxBid: Number.NaN,
  pricesMissing: 0,
  roomHeat: Number.NaN,
  roomMoney: 0,
};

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

/** Keep the good items of a list; the number dropped, or null when it is not a list. */
function keepGood(owner: Json, key: string): number | null {
  const list = owner[key];
  if (!Array.isArray(list)) return null;
  const good = list.filter(validOption);
  owner[key] = good;
  return list.length - good.length;
}

/** Drop the sheet and say so on the message, so the panel says it too. */
function dropSheet(message: Json, draft: Json, notes: string[]): void {
  notes.push("dropped the auction sheet (a part of it was not readable)");
  delete draft.auction;
  message.auctionUnreadable = true;
}

/** The lists and the figures of an auction sheet; the bad list items are dropped (and
 * counted in `auctionItemsDropped`). False when the sheet cannot be shown. */
function auctionReadable(message: Json, auction: Json, notes: string[]): boolean {
  if (auction.nominate === undefined) auction.nominate = [];
  const had = Array.isArray(auction.options) ? auction.options.length : 0;
  const dropped = keepGood(auction, "options");
  const droppedNominate = keepGood(auction, "nominate");
  if (dropped === null || droppedNominate === null) return false;
  if (had > 0 && dropped === had) return false;
  if (!AUCTION_NEEDED.every((key) => isNumber(auction[key]))) return false;
  if (dropped + droppedNominate > 0) {
    notes.push(`dropped ${dropped + droppedNominate} bad item(s) of the auction sheet`);
  }
  if (dropped > 0) message.auctionItemsDropped = dropped;
  const odd = Object.keys(AUCTION_LINES).filter((key) => !isNumber(auction[key]));
  for (const key of odd) auction[key] = AUCTION_LINES[key];
  return true;
}

function mendAuction(message: Json, draft: Json, notes: string[]): void {
  const auction = draft.auction;
  if (auction === undefined || auction === null) return;
  if (!isObject(auction) || !auctionReadable(message, auction, notes)) {
    dropSheet(message, draft, notes);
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
  if (isObject(message.advice)) mendAuction(message, message.advice, notes);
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

/** Money fields: missing reads as null, with no note; an odd one is made null and
 * counted in `odd`. */
function mendMoney(owner: Json, keys: readonly string[], odd: { count: number }): void {
  for (const key of keys) {
    const value = owner[key];
    if (value === undefined) owner[key] = null;
    else if (!isNumberOrNull(value)) {
      owner[key] = null;
      odd.count += 1;
    }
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
  const odd = { count: 0 };
  for (const team of Array.isArray(snapshot.teams) ? snapshot.teams : []) {
    if (!isObject(team)) continue;
    mendMoney(team, ["budgetLeft", "budgetSpent", "maxBid"], odd);
    for (const entry of Array.isArray(team.entries) ? team.entries : []) {
      if (isObject(entry)) mendMoney(entry, ["auctionAmount"], odd);
    }
  }
  for (const pick of Array.isArray(snapshot.picks) ? snapshot.picks : []) {
    if (isObject(pick)) mendMoney(pick, ["auctionAmount"], odd);
  }
  if (odd.count > 0) notes.push(`${odd.count} price(s) or budget(s) on the board were not numbers`);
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
