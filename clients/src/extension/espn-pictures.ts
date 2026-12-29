/** Faces and club logos for the panel in ESPN's draft room (#2810), from ESPN's own picture
 * host only: the room loads the same pictures itself all night. Only the ESPN content script
 * imports this, so the Sleeper one holds no picture address.
 *
 * The panel's players carry Sleeper's ids, so ESPN's are found by name, position and club in
 * the player list the page already read. No match, or two players who share all three: his
 * letters, as before. */
import { nameKey } from "../core/owners";
import { logoCode, type PictureAddresses } from "../ui/PlayerPic";

const HOST = "https://a.espncdn.com";

/** ESPN `proTeamId` -> the club as the panel writes it. */
const CLUBS: Readonly<Partial<Record<number, string>>> = {
  1: "ATL", 2: "BUF", 3: "CHI", 4: "CIN", 5: "CLE", 6: "DAL", 7: "DEN", 8: "DET",
  9: "GB", 10: "TEN", 11: "IND", 12: "KC", 13: "LV", 14: "LAR", 15: "MIA", 16: "MIN",
  17: "NE", 18: "NO", 19: "NYG", 20: "NYJ", 21: "PHI", 22: "ARI", 23: "PIT", 24: "LAC",
  25: "SF", 26: "SEA", 27: "TB", 28: "WAS", 29: "CAR", 30: "JAX", 33: "BAL", 34: "HOU",
}; // prettier-ignore

/** ESPN `defaultPositionId` -> position. A defense has no face. */
const POSITIONS: Readonly<Partial<Record<number, string>>> = {
  1: "QB",
  2: "RB",
  3: "WR",
  4: "TE",
  5: "K",
};

const keyOf = (name: string, position: string, club: string): string =>
  `${nameKey(name)}|${position}|${club}`;

/** Name, position and club -> ESPN id; a key two players share is left out. */
export function faceIds(players: readonly unknown[]): Map<string, number> {
  const ids = new Map<string, number>();
  const shared = new Set<string>();
  for (const entry of players) {
    const raw = entry as { player?: unknown } | null;
    const player = (raw?.player ?? raw) as Record<string, unknown> | null;
    const { id, fullName, defaultPositionId, proTeamId } = player ?? {};
    if (typeof id !== "number" || !Number.isInteger(id) || id <= 0) continue;
    const position = POSITIONS[Number(defaultPositionId)];
    const club = CLUBS[Number(proTeamId)];
    if (typeof fullName !== "string" || position === undefined || club === undefined) continue;
    const key = keyOf(fullName, position, club);
    if (ids.has(key) && ids.get(key) !== id) shared.add(key);
    ids.set(key, id);
  }
  for (const key of shared) ids.delete(key);
  return ids;
}

/** `players`: ESPN's list as read so far (empty until then). */
export function espnPictures(players: () => readonly unknown[]): PictureAddresses {
  let from: readonly unknown[] | null = null;
  let ids = new Map<string, number>();
  return {
    head(player, size) {
      const list = players();
      if (list !== from) {
        from = list;
        ids = faceIds(list);
      }
      if (player.position === null || player.team === null) return "";
      const id = ids.get(keyOf(player.name, player.position, player.team));
      if (id === undefined) return "";
      // The sizes the website asks for.
      const [w, h] = size === "l" ? [176, 128] : [96, 70];
      return `${HOST}/combiner/i?img=/i/headshots/nfl/players/full/${id}.png&w=${w}&h=${h}`;
    },
    logo(club) {
      return club !== null && /^[A-Z]{2,3}$/.test(club)
        ? `${HOST}/combiner/i?img=/i/teamlogos/nfl/500/${logoCode(club)}.png&w=64&h=64`
        : "";
    },
  };
}
