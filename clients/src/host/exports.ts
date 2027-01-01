/** What is taken away after: the board as a picture or a spreadsheet, each team's list. */
import {
  type Draft,
  type Entry,
  ownerOf,
  pickAt,
  pickLabel,
  type Player,
  type Setup,
  type Spot,
  SPOTS,
  teamName,
  totalPicks,
} from "./model";

/** A cell a spreadsheet won't run as a sum, quoted. */
export function cell(value: string | number): string {
  const words = String(value);
  const safe = /^[=+\-@\t\r]/.test(words) ? `'${words}` : words;
  return `"${safe.replaceAll('"', '""')}"`;
}

export function toCsv(draft: Draft): string {
  const rows = [["Pick", "Round", "Team", "Player", "Position", "NFL team", "Kept"]];
  for (let n = 1; n <= totalPicks(draft.setup); n += 1) {
    const entry = draft.picks[n];
    rows.push([
      pickLabel(draft.setup, n),
      String(Math.ceil(n / draft.setup.teams.length)),
      teamName(draft.setup, ownerOf(draft, n)),
      entry?.player.name ?? "",
      entry?.player.position ?? "",
      entry?.player.team ?? "",
      entry?.kept === true ? "yes" : "",
    ]);
  }
  return `${rows.map((row) => row.map(cell).join(",")).join("\r\n")}\r\n`;
}

const fits = (spot: Spot, position: string): boolean =>
  spot === "BN" || spot === position || (spot === "FLEX" && ["RB", "WR", "TE"].includes(position));

export interface Seat {
  readonly spot: Spot;
  readonly entry: Entry | null;
}

/** Players in lineup spots, in the order they are given; whoever fits no spot still
 * stands on the bench. */
export function seated<T extends { readonly player: Player }>(
  lineup: Setup["lineup"],
  mine: readonly T[],
): { spot: Spot; entry: T | null }[] {
  const seats: { spot: Spot; entry: T | null }[] = SPOTS.flatMap((spot) =>
    Array.from({ length: lineup[spot] }, () => ({ spot, entry: null })),
  );
  for (const entry of mine) {
    const seat = seats.find((s) => s.entry === null && fits(s.spot, entry.player.position));
    if (seat === undefined) seats.push({ spot: "BN", entry });
    else seat.entry = entry;
  }
  return seats;
}

/** One team's players in its lineup spots, in the order they were taken. */
export function teamList(draft: Draft, team: number): Seat[] {
  const mine = Object.entries(draft.picks)
    .filter(([n]) => ownerOf(draft, Number(n)) === team)
    .sort(([a], [b]) => Number(a) - Number(b));
  return seated(
    draft.setup.lineup,
    mine.map(([, entry]) => entry),
  );
}

/** A player as short as a cell takes: "J. Chase"; a defense keeps its whole name. */
export function shortName(name: string, position: string): string {
  const [first = "", ...rest] = name.split(" ");
  return position === "DEF" || rest.length === 0 ? name : `${first.charAt(0)}. ${rest.join(" ")}`;
}

const CELL = { width: 150, height: 52 };
const TOP = 40;

/** The board drawn on a canvas, for the picture. */
export function drawBoard(
  setup: Setup,
  draft: Draft,
  canvas: {
    width: number;
    height: number;
    getContext(kind: "2d"): CanvasRenderingContext2D | null;
  },
): boolean {
  canvas.width = CELL.width * setup.teams.length;
  canvas.height = TOP + CELL.height * setup.rounds;
  const pen = canvas.getContext("2d");
  if (pen === null) return false;
  pen.fillStyle = "#1a1210";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  const write = (words: string, x: number, y: number, size: number, color: string): void => {
    pen.fillStyle = color;
    pen.font = `600 ${size}px system-ui, sans-serif`;
    pen.fillText(words, x + 6, y, CELL.width - 12);
  };
  setup.teams.forEach((name, column) => {
    write(name, column * CELL.width, 25, 15, "#f8f1e7");
  });
  for (let round = 1; round <= setup.rounds; round += 1) {
    for (let column = 0; column < setup.teams.length; column += 1) {
      const n = pickAt(setup, round, column);
      const [x, y] = [column * CELL.width, TOP + (round - 1) * CELL.height];
      pen.strokeStyle = "#4a3a33";
      pen.strokeRect(x + 0.5, y + 0.5, CELL.width - 1, CELL.height - 1);
      const entry = draft.picks[n];
      const traded = draft.owners[n];
      write(
        traded === undefined
          ? pickLabel(setup, n)
          : `${pickLabel(setup, n)} ${teamName(setup, traded)}`,
        x,
        y + 16,
        11,
        "#c9b8aa",
      );
      if (entry === undefined) continue;
      const { name, position, team } = entry.player;
      write(shortName(name, position), x, y + 33, 15, "#f8f1e7");
      write([position, team].filter(Boolean).join(" "), x, y + 47, 11, "#c9b8aa");
    }
  }
  return true;
}

/** Hands the browser a file to keep. */
export function download(name: string, blob: Blob): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
