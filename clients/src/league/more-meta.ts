/** What the League page needs to know about each page under More before that page's code
 * has loaded (more-pages.ts). Ids never change, so alert links keep working. */
export const MORE = {
  nfl: { id: "nfl-games", label: "NFL games" },
  allowed: { id: "defenses", label: "What defenses give up" },
  hurt: { id: "who-is-hurt", label: "Who is hurt" },
  players: { id: "players", label: "All players" },
  who: { id: "whos-left", label: "Who's left" },
  rules: { id: "league-rules", label: "League rules" },
  standings: { id: "standings", label: "Standings", needsOpponents: true },
  weeks: { id: "weeks-ahead", label: "Weeks ahead" },
  odds: { id: "odds", label: "Playoff odds", needsOpponents: true },
  power: { id: "power", label: "Power rankings", needsOpponents: true },
  luck: { id: "luck", label: "Luck", needsOpponents: true },
  injuries: { id: "injury-luck", label: "Injury luck" },
  rivalries: { id: "rivalries", label: "Rivalries", needsOpponents: true },
  history: { id: "league-history", label: "League history", needsOpponents: true },
  records: { id: "records", label: "Record book", needsOpponents: true },
  claims: { id: "waiver-results", label: "Waiver results" },
  built: { id: "built", label: "How teams were built" },
  awards: { id: "awards", label: "Awards" },
  story: { id: "week-recap", label: "Week recap" },
  moves: { id: "moves", label: "Trades and pickups" },
  whatif: { id: "whatif", label: "What if", needsOpponents: true },
  regret: { id: "regret", label: "Lineup regret" },
  recap: { id: "recap", label: "Season recap" },
  stars: { id: "all-league", label: "All-league team" },
  managers: { id: "managers", label: "Managers" },
  draft: { id: "draft", label: "Draft vs reality" },
  compare: { id: "two-teams", label: "Two teams", needsOpponents: true },
  roster: { id: "dynasty-roster", label: "Your dynasty roster" },
} as const;

export type MoreId = keyof typeof MORE;
