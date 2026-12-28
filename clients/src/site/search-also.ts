/**
 * The other things people type into site search (issue #2499): phrases for a place, by its
 * address, and the places search had left out. A phrase typed whole puts its place first;
 * each of its words also counts on its own. Never shown.
 */
import type { Place } from "./jump-list";

const L = "/app/league/#";

/** Phrases split by commas, by the place's address (or name, where it has none). */
export const ALSO: Readonly<Record<string, string>> = {
  [`${L}week`]: "my team,roster,matchup,matchups,opponent",
  [`${L}lineup`]: "my team,roster,my roster,start sit,projections",
  [`${L}waivers`]: "faab,budget,waiver wire,free agents,add drop,watch list,watchlist,following",
  [`${L}trade`]: "trade deadline",
  [`${L}leagues`]: "add league,link league,switch league",
  [`${L}nfl-games`]: "what channel,live scores,nfl scores,tv,red zone",
  [`${L}defenses`]: "defense vs position,easy matchups,streaming defense,points against",
  [`${L}players`]: "available players,best available,followed",
  [`${L}odds`]: "playoff picture,seeding,magic number,odds to win,who won the league",
  [`${L}league-rules`]: "trade deadline,league settings",
  [`${L}standings`]: "rosters,other teams",
  [`${L}weeks-ahead`]: "byes,bye weeks",
  [`${L}regret`]: "bench points,points left on bench",
  [`${L}moves`]: "trade history,recent moves,activity,lately",
  [`${L}whatif`]: "swap schedules,what if schedule",
  [`${L}league-history`]: "champion,last years winner,who won the league",
  [`${L}week-recap`]: "weekly recap,recap",
  [`${L}draft`]: "draft grade,draft grades,how did my draft do,my draft",
  "/app/board/": "adp,average pick,paste rankings,my rankings,rankings,projections",
  "/app/practice/": "auction,mock",
  "/app/cheatsheet/": "auction,print",
  "/app/draft-order/": "randomizer,draft lottery",
  "/app/teams/": "injuries,injury report,injured,who is hurt,depth charts",
  "/app/schedule/": "strength of schedule,sos",
  "/app/outlook/": "weather,vegas lines,over under",
  "/app/roles/": "snap counts,snaps,target share,usage",
  "/app/start/": "start or sit",
  "/app/guillotine/": "survivor,guillotine",
  "/app/account/":
    "notifications,phone alerts,push,sign out,log out,logout,delete account," +
    "download my data,install app,home screen,settings",
  "/app/guide/": "how does it work,help",
};

export const MISSING_PLACES: readonly Place[] = [
  {
    label: "Get the extension",
    where: "Page",
    icon: "plus",
    href: "/app/extension/",
    words: "chrome espn connect install computer",
  },
  {
    label: "Your best possible draft",
    where: "How it did",
    icon: "award",
    href: "/app/hindsight/",
    words: "perfect hindsight",
  },
  {
    label: "Your season",
    where: "How it did",
    icon: "award",
    href: "/app/season/",
    words: "cards year wrapped",
  },
  {
    label: "Privacy",
    where: "Page",
    icon: "book-open",
    href: "/app/privacy/",
    words: "policy data",
  },
];
