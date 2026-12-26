/**
 * Fantasy teams' own pictures (issue #1454): what may be asked for. A manager can set a
 * team's picture, so a page never loads an address a person could have typed: a Sleeper
 * picture's id or uploaded file name, built into an address here, or an ESPN address of one
 * exact host and path. The server checks the same (`ontheclock/team_pictures.py`), and the
 * extension drops the rest before sending.
 */

/** As `league/choice.ts` names them: the extension's build takes in no League page file. */
type Platform = "sleeper" | "espn" | "yahoo";

const SLEEPER_ID = /^[A-Za-z0-9_]{1,64}$/;
const SLEEPER_UPLOAD = /^uploads\/[A-Za-z0-9_-]{1,64}\.(?:jpe?g|png|gif|webp)$/;
const FILE = "[A-Za-z0-9_-]+(?:\\.[A-Za-z0-9_-]+)*\\.(?:jpe?g|png|gif|webp|svg)";
const FOLDERS = "(?:[A-Za-z0-9_-]+(?:\\.[A-Za-z0-9_-]+)*/)*";
const ESPN_PICTURE = new RegExp(
  `^https://(?:g\\.espncdn\\.com/lm-static/logo-packs|a\\.espncdn\\.com/i)/${FOLDERS}${FILE}$`,
);
const MAX_ADDRESS = 200;

/** An ESPN team's `logo` when it is on ESPN's own picture servers, else `null`. */
export function espnPicture(value: unknown): string | null {
  return typeof value === "string" && value.length <= MAX_ADDRESS && ESPN_PICTURE.test(value)
    ? value
    : null;
}

/** The address to load for what the server sent, or `null` when it isn't one we trust. */
export function teamPictureUrl(platform: Platform, ref: unknown): string | null {
  if (platform === "espn") return espnPicture(ref);
  if (typeof ref !== "string") return null;
  if (SLEEPER_ID.test(ref)) return `https://sleepercdn.com/avatars/thumbs/${ref}`;
  return SLEEPER_UPLOAD.test(ref) ? `https://sleepercdn.com/${ref}` : null;
}
