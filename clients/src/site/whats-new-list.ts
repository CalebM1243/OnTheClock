/**
 * What's new, in plain words: the one list behind /app/new/. A change people will notice adds
 * its line here, at the top (docs/BACKLOG.md); one that is `big` also puts its day in
 * `BIG_NEWS` (whats-new.ts), which is all that the other pages load of it.
 * Every line follows docs/CLAIMS.md. No version numbers and no fixes nobody noticed.
 */
export interface WhatsNew {
  /** The day it went in, as YYYY-MM-DD. */
  readonly date: string;
  /** Six words at most. */
  readonly title: string;
  /** One sentence. */
  readonly text: string;
  readonly href: string;
  /** Puts the dot beside Account for two weeks. */
  readonly big?: boolean;
}

/** Newest first. */
export const WHATS_NEW: readonly WhatsNew[] = [
  {
    date: "2026-12-27",
    title: "Who is next at his position",
    text: "Tap a player on the Board page to see the drop to the next ones at his position.",
    href: "/app/board/",
  },
  {
    date: "2026-12-27",
    title: "See your picks in draft order",
    text: "The Board page can list players where they usually go, with your picks marked.",
    href: "/app/board/",
  },
  {
    date: "2026-12-27",
    title: "Star players on the Board",
    text: "One tap on a star puts a player on My list before your draft.",
    href: "/app/board/",
  },
  {
    date: "2026-12-27",
    title: "Share your season",
    text: "Season recap makes a picture of your finish, record and awards.",
    href: "/app/league/#recap",
  },
  {
    date: "2026-12-27",
    title: "Team logos for past weeks",
    text: "ESPN leagues now show each player's team on the pages about past weeks.",
    href: "/app/league/#moves",
  },
  {
    date: "2026-12-27",
    title: "See the games you have left",
    text: "Playoff odds lists who you still play, with your chance in each.",
    href: "/app/league/#odds",
  },
  {
    date: "2026-12-26",
    title: "Both lineups side by side",
    text: "See your team and your opponent's, spot by spot, from the Lineup tab.",
    href: "/app/league/#lineup",
  },
  {
    date: "2026-12-26",
    title: "Choose your phone alerts",
    text: "Pick the messages you want, with reminders before your drafts.",
    href: "/app/account/#alerts",
  },
  {
    date: "2026-12-26",
    title: "All your leagues together",
    text: "One page shows what each of your leagues needs from you this week.",
    href: "/app/league/",
  },
  {
    date: "2026-12-26",
    title: "Your draft, counted down",
    text: "Before the draft, the League page lists what is left to do.",
    href: "/app/league/",
  },
  {
    date: "2026-12-26",
    title: "A page for guillotine leagues",
    text: "See your chance of lasting another week when the lowest score goes out.",
    href: "/app/guillotine/",
  },
  {
    date: "2026-12-24",
    title: "A new name and look",
    text: "We have a new name, a new logo and clearer pages.",
    href: "/app/guide/",
    big: true,
  },
  {
    date: "2026-12-24",
    title: "Light and dark colors",
    text: "Pick light, dark or the same as your device, and every page follows.",
    href: "/app/account/",
  },
  {
    date: "2026-12-24",
    title: "Player pictures on the Board",
    text: "Faces and team colors make the list quicker to scan.",
    href: "/app/board/",
  },
  {
    date: "2026-12-24",
    title: "A clearer week page",
    text: "Your matchup, what to do before kickoff and your best lineup come first.",
    href: "/app/league/",
  },
  {
    date: "2026-12-24",
    title: "A simpler Trades tab",
    text: "Both sides of a trade sit together with the answer in one line.",
    href: "/app/league/",
  },
  {
    date: "2026-12-24",
    title: "Report a problem",
    text: "If something went wrong, the short form linked from every page tells us.",
    href: "/app/problem/",
  },
  {
    date: "2026-12-23",
    title: "Phone alerts before kickoff",
    text: "Turn them on and your phone tells you when your lineup needs a look.",
    href: "/app/league/#lineup",
  },
  {
    date: "2026-12-22",
    title: "Matchup odds in your lineup",
    text: "See your chance this week and any open spot in your lineup.",
    href: "/app/league/#lineup",
  },
  {
    date: "2026-12-11",
    title: "Practice drafts",
    text: "Draft against computer teams before the real one.",
    href: "/app/practice/",
  },
];
