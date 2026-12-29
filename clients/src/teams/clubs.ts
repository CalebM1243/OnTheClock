/** The 32 NFL clubs by division. Codes are the server's (`LAR`, `WAS`, `JAX`). */

export interface Club {
  readonly code: string;
  readonly city: string;
  readonly name: string;
  readonly division: string;
}

/** `[division, [code, city, nickname] x 4]`. */
const DIVISIONS = [
  ["AFC East", "BUF Buffalo Bills|MIA Miami Dolphins|NE New_England Patriots|NYJ New_York Jets"],
  [
    "AFC North",
    "BAL Baltimore Ravens|CIN Cincinnati Bengals|CLE Cleveland Browns|PIT Pittsburgh Steelers",
  ],
  [
    "AFC South",
    "HOU Houston Texans|IND Indianapolis Colts|JAX Jacksonville Jaguars|TEN Tennessee Titans",
  ],
  [
    "AFC West",
    "DEN Denver Broncos|KC Kansas_City Chiefs|LV Las_Vegas Raiders|LAC Los_Angeles Chargers",
  ],
  [
    "NFC East",
    "DAL Dallas Cowboys|NYG New_York Giants|PHI Philadelphia Eagles|WAS Washington Commanders",
  ],
  ["NFC North", "CHI Chicago Bears|DET Detroit Lions|GB Green_Bay Packers|MIN Minnesota Vikings"],
  [
    "NFC South",
    "ATL Atlanta Falcons|CAR Carolina Panthers|NO New_Orleans Saints|TB Tampa_Bay Buccaneers",
  ],
  [
    "NFC West",
    "ARI Arizona Cardinals|LAR Los_Angeles Rams|SF San_Francisco 49ers|SEA Seattle Seahawks",
  ],
] as const;

export const CLUBS: readonly Club[] = DIVISIONS.flatMap(([division, line]) =>
  line.split("|").map((words) => {
    const [code = "", city = "", name = ""] = words.split(" ");
    return { code, city: city.replace(/_/g, " "), name, division };
  }),
);

export const DIVISION_NAMES: readonly string[] = DIVISIONS.map(([division]) => division);

/** Old or other codes a link may carry. */
const OTHER: Readonly<Record<string, string>> = {
  JAC: "JAX",
  WSH: "WAS",
  LA: "LAR",
  STL: "LAR",
  SD: "LAC",
  OAK: "LV",
};

/** The club a link names (`#team/lar`); `null` for no club. */
export function clubOf(code: string): Club | null {
  const upper = code.toUpperCase();
  const known = OTHER[upper] ?? upper;
  return CLUBS.find((club) => club.code === known) ?? null;
}

/** What the address bar says: `#team/LAR` is a club's page, anything else the list. */
export function clubFromHash(hash: string): Club | null {
  const code = /^#team\/([A-Za-z]{2,3})$/.exec(hash)?.[1];
  return code === undefined ? null : clubOf(code);
}

/** `#free` is the table of every club's free work (#2716). */
export const isFreeWork = (hash: string): boolean => hash === "#free";

export const teamHref = (code: string): string => `#team/${code}`;
