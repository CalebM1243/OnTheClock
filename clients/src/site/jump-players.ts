/**
 * The players in site search (issue #2079) and what each row does. Loaded with the search
 * box, so no page carries it. The list of names itself: load-names.ts.
 */
import { loadChoice, loadPlatform } from "../league/choice";
import { playerHash } from "../player/address";
import type { PicPlayer, PicSource } from "../ui/PlayerPic";
import { nameFinder, type FoundName } from "./find-names";
import { listed, playerPlace, PLACES, type Place } from "./jump-list";
import type { Opened } from "./lately";
import type { Store } from "./load-names";

/** How many of the pages opened lately lead the box. */
const PAGES_SHOWN = 3;

/** A row of the box: a place, a player, or "Clear opened lately". */
export interface Row extends Place {
  readonly face?: { readonly player: PicPlayer & Opened; readonly source: PicSource };
  readonly clear?: true;
  /** The heading that stands before this row. */
  readonly head?: string;
}

/** His own page in the league last opened; the Waivers look-up where the ids don't match
 * that league's, or none is chosen. */
export function hisPage(player: Opened, store: Store): string {
  const chosen = loadPlatform(store);
  const known = chosen === "sleeper" ? loadChoice(store) !== null : chosen === player.platform;
  if (known && chosen === player.platform) {
    return `/app/league/${playerHash("waivers", player.playerId)}`;
  }
  return playerPlace(player.name)?.href ?? "/app/league/#waivers";
}

function playerRow(player: Opened, store: Store): Row {
  return {
    label: player.name,
    where: [player.position, player.team].filter((part) => part !== null).join(" · "),
    icon: "search",
    href: hisPage(player, store),
    face: { player, source: player.platform },
  };
}

const headed = (rows: readonly Row[], head: string): readonly Row[] =>
  rows.map((row, at) => (at === 0 ? { ...row, head } : row));

const CLEAR: Row = { label: "Clear opened lately", where: "", icon: "x", clear: true };

/** A place stays above the players only where its name starts with what was typed and the
 * last word typed is one of its whole words ("Rank", not "Ran"). */
function ahead(place: Place, typed: string): boolean {
  const asked = typed.trim().toLowerCase();
  const label = place.label.toLowerCase();
  return label.startsWith(asked) && !/[a-z0-9]/.test(label.charAt(asked.length));
}

export interface Asked {
  readonly typed: string;
  readonly grades: boolean;
  readonly find: ReturnType<typeof nameFinder> | null;
  readonly lately: readonly Opened[];
  /** Addresses of the pages opened lately, newest first. */
  readonly pages?: readonly string[];
  /** Addresses of the pages the person pinned: they lead the box when nothing is typed. */
  readonly pinned?: readonly string[];
  /** The page the box is open over. */
  readonly here?: string | null;
  readonly store: Store;
}

/** The pages opened lately that search still lists, but not the one you are on. */
function pagePlaces(pages: readonly string[], here: string | null): readonly Place[] {
  return pages
    .filter((href) => href !== here)
    .flatMap((href) => PLACES.find((place) => place.href === href) ?? []);
}

/** Everything the box lists, in the order the arrow keys walk it. */
/** With nothing typed: the pinned pages, then what was opened lately, then every page;
 * none twice. */
function untyped(asked: Asked, places: readonly Row[]): readonly Row[] {
  const { lately, store } = asked;
  const pinned = pagePlaces(asked.pinned ?? [], asked.here ?? null);
  const pages = pagePlaces(asked.pages ?? [], asked.here ?? null).filter(
    (place) => !pinned.includes(place),
  );
  const leading = pages.slice(0, PAGES_SHOWN);
  const opened = [...lately.map((one) => playerRow(one, store)), ...leading];
  const rest = places.filter((place) => !leading.includes(place) && !pinned.includes(place));
  const yours = headed(pinned, "Yours");
  if (opened.length === 0)
    return yours.length === 0 ? places : [...yours, ...headed(rest, "Pages")];
  return [...yours, ...headed([...opened, CLEAR], "Opened lately"), ...headed(rest, "Pages")];
}

/** Players only ("Find a player"): those that fit, or the ones opened lately. Only Sleeper's
 * numbers, which every page can open him by; another site's needs the league they are from. */
export function playersFor(
  asked: Pick<Asked, "typed" | "find" | "lately" | "store">,
): readonly Row[] {
  const { typed, find, lately, store } = asked;
  if (typed.trim() !== "")
    return (find?.(typed) ?? []).map((one) => playerRow({ ...one, platform: "sleeper" }, store));
  const known = lately.filter((one) => one.platform === "sleeper");
  return headed(
    known.map((one) => playerRow(one, store)),
    "Opened lately",
  );
}

export function rowsFor(asked: Asked): readonly Row[] {
  const { typed, grades, find, store } = asked;
  const pages = pagePlaces(asked.pages ?? [], asked.here ?? null);
  const places: readonly Row[] = listed(typed, grades, pages);
  if (typed.trim() === "") return untyped(asked, places);
  const players = (find?.(typed) ?? []).map((one: FoundName) =>
    playerRow({ ...one, platform: "sleeper" }, store),
  );
  if (players.length === 0) return places;
  const lookUp = playerPlace(typed)?.label;
  const others = places.filter((place) => place.label !== lookUp);
  const first = others.filter((place) => ahead(place, typed));
  const rest = others.filter((place) => !ahead(place, typed));
  return [...first, ...headed(players, "Players"), ...headed(rest, "Pages")];
}
