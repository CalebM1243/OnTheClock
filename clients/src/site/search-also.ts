/**
 * The other things people type into site search (issue #2499): phrases for a place, by its
 * address. A phrase typed whole puts its place first;
 * each of its words also counts on its own. Never shown.
 */
const L = "/app/league/#";

/** Phrases split by commas, by the place's address (or name, where it has none). */
export const ALSO: Readonly<Record<string, string>> = {
  [`${L}week`]:
    "my team,roster,matchup,matchups,opponent,am i winning,what do i need to win," +
    "what do i need,win this week,what do i need on sunday,who do i play,who am i playing," +
    "my score",
  [`${L}lineup`]:
    "my team,roster,my roster,start sit,projections,who should i sit,flex,who do i start," +
    "set my lineup,start",
  [`${L}waivers`]:
    "faab,budget,waiver wire,free agents,add drop,watch list,watchlist,following,pick up," +
    "who should i pick up,who should i drop,drop,add a player,waiver money,money left," +
    "how much money do i have left,when do waivers clear,who is available",
  [`${L}trade`]:
    "trade deadline,who should i trade for,is this trade fair,is this trade good," +
    "offer a trade",
  [`${L}leagues`]:
    "add league,link league,switch league,add another league,change league,connect espn," +
    "connect sleeper,connect my league,sync,other league",
  [`${L}nfl-games`]:
    "what channel,live scores,nfl scores,tv,red zone,tv schedule,what games are on," +
    "what time is the game,kickoff times,scores",
  [`${L}defenses`]:
    "defense vs position,easy matchups,streaming defense,points against,best matchup," +
    "best matchups,matchups",
  [`${L}players`]:
    "available players,best available,followed,is he available,who has him," + "who is he owned by",
  [`${L}odds`]:
    "playoff picture,seeding,magic number,odds to win,who won the league," +
    "will i make the playoffs,am i in the playoffs,clinch,clinched,eliminated,my playoffs",
  [`${L}league-rules`]:
    "trade deadline,league settings,how does scoring work,scoring,scoring rules," +
    "my league rules,playoff weeks",
  [`${L}standings`]: "rosters,other teams,first place,last place,my record,seed",
  [`${L}weeks-ahead`]:
    "byes,bye weeks,who do i play next,who do i play next week,next opponent,my schedule",
  [`${L}regret`]: "bench points,points left on bench",
  [`${L}moves`]:
    "trade history,recent moves,activity,lately,who made a trade,trades in my league," +
    "who dropped him,who picked him up,transactions,league trades",
  [`${L}whatif`]: "swap schedules,what if schedule",
  [`${L}league-history`]:
    "champion,last years winner,who won the league,trophy,trophies,past champions",
  [`${L}week-recap`]: "weekly recap,recap,who won last week,last weeks scores",
  [`${L}draft`]:
    "draft grade,draft grades,how did my draft do,my draft,how did my draft turn out," +
    "draft results,did i draft well,grade my draft",
  [`${L}waiver-results`]: "who got him,winning bids,claim results,who picked him up,failed claim",
  [`${L}all-rosters`]: "other teams rosters,other rosters,rosters,everyones team",
  [`${L}power`]: "who has the best team,best team,how good is my team,rank teams",
  [`${L}prizes`]: "dues,buy in,who owes,pot",
  [`${L}who-is-hurt`]: "is my player hurt,who got hurt,who is out,injuries on my team",
  [`${L}past-drafts`]: "last years draft,draft results,old drafts",
  [`${L}luck`]: "unlucky,was i unlucky,am i lucky",
  [`${L}recap`]: "season awards,season is over",
  "/app/board/":
    "adp,average pick,paste rankings,my rankings,rankings,projections,draft board,sleepers," +
    "who should i draft,top players,draft rankings,cheat sheet rankings",
  "/app/practice/": "auction,mock,mock draft",
  "/app/cheatsheet/": "auction,print",
  "/app/draft-order/": "randomizer,draft lottery",
  "/app/teams/": "injuries,injury report,injured,who is hurt,depth charts,starters",
  "/app/schedule/":
    "strength of schedule,sos,easy schedule,schedule,playoff schedule,who plays who",
  "/app/outlook/":
    "weather,vegas lines,over under,wind,snow,rain,spread,point spread,game odds," +
    "betting lines,bet",
  "/app/roles/": "snap counts,snaps,target share,usage",
  "/app/start/": "start or sit",
  "/app/guillotine/": "guillotine,chopped,survivor league",
  "/app/account/":
    "notifications,phone alerts,push,sign out,log out,logout,delete account," +
    "download my data,install app,home screen,settings,turn off alerts,turn on alerts," +
    "password,email",
  "/app/guide/": "how does it work,help",
  "/app/": "when is my draft,who should i draft,live draft,draft advice",
  "/app/rankings/":
    "top players,best players,rest of season,ros,ros rankings,week rankings,projections",
  "/app/player-stats/": "game log,game logs,leaders,season stats",
  "/app/injuries/": "injury report,is he playing,who is out,inactives,suspended,practice",
  "/app/today/": "news,player news,injury news,suspension,suspended,whats happening",
  "/app/trending/":
    "hot players,who is everyone adding,who is everybody adding,most added,popular," + "who to add",
  "/app/streamers/":
    "best defense,defense,which defense should i pick up,streamers,streaming defense," +
    "kicker,dst",
  "/app/nfl-playoffs/": "nfl playoffs,playoff bracket,super bowl",
  "/app/survivor/": "survivor",
  "/app/trade-check/": "is this trade fair,trade calculator,who wins this trade",
  "/app/trade-chart/":
    "trade value,trade values,player value,trade chart,trade check,is this trade fair," +
    "trade calculator,who wins this trade",
  "/app/sunday-plan/": "what should i watch,which game should i watch,what do i need on sunday",
  "/app/career/": "my championships,how many titles do i have,all my seasons",
  "/app/handcuffs/": "backup,backups,who is the backup",
  "/app/how-long-out/": "when is he back,when does he come back,return date",
  "/app/rewind/": "last years draft",
  "Dark colors": "dark mode,night mode",
  "Light colors": "light mode",
};
