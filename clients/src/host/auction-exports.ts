/** What is taken away after an auction: a table with prices, and the board as a picture. */
import { type Auction, salesOf, teamName } from "./auction-model";
import { cell, shortName } from "./exports";

export function auctionCsv(auction: Auction): string {
  const rows = [["Sale", "Team", "Player", "Position", "NFL team", "Price", "Kept"]];
  auction.sales.forEach((sale, at) => {
    const { name, position, team } = sale.player;
    rows.push([
      String(at + 1),
      teamName(auction, sale.team),
      name,
      position,
      team ?? "",
      String(sale.price),
      sale.kept ? "yes" : "",
    ]);
  });
  // The price stays a number a spreadsheet can add up.
  return `${rows.map((row) => row.map(cell).join(",")).join("\r\n")}\r\n`;
}

const CELL = { width: 160, height: 44 };
const TOP = 56;

/** A column a team, a row a player, in the order each team bought them. */
export function drawAuction(
  auction: Auction,
  canvas: {
    width: number;
    height: number;
    getContext(kind: "2d"): CanvasRenderingContext2D | null;
  },
): boolean {
  const { teams, spots } = auction.setup;
  canvas.width = CELL.width * teams.length;
  canvas.height = TOP + CELL.height * spots;
  const pen = canvas.getContext("2d");
  if (pen === null) return false;
  pen.fillStyle = "#1a1210";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  const write = (words: string, x: number, y: number, size: number, color: string): void => {
    pen.fillStyle = color;
    pen.font = `600 ${size}px system-ui, sans-serif`;
    pen.fillText(words, x + 6, y, CELL.width - 12);
  };
  teams.forEach((name, column) => {
    const x = column * CELL.width;
    const mine = salesOf(auction, column);
    const paid = mine.reduce((sum, sale) => sum + sale.price, 0);
    write(name, x, 22, 15, "#f8f1e7");
    write(`Spent $${paid}`, x, 42, 12, "#c9b8aa");
    for (let row = 0; row < spots; row += 1) {
      const y = TOP + row * CELL.height;
      pen.strokeStyle = "#4a3a33";
      pen.strokeRect(x + 0.5, y + 0.5, CELL.width - 1, CELL.height - 1);
      const sale = mine[row];
      if (sale === undefined) continue;
      const { position, team } = sale.player;
      write(shortName(sale.player.name, position), x, y + 19, 15, "#f8f1e7");
      const under = [`$${sale.price}`, position, team].filter(Boolean).join(" ");
      write(under, x, y + 36, 11, "#c9b8aa");
    }
  });
  return true;
}
