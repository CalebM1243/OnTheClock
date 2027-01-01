/**
 * The other things people type into site search (issue #2499): phrases for a place, by its
 * address. A phrase typed whole puts its place first;
 * each of its words also counts on its own. Never shown.
 */
const L = "/app/league/#";

/** Phrases split by commas, by the place's address (or name, where it has none). */
export const ALSO: Readonly<Record<string, string>> = {
  [`${L}week`]:
    "who do i play week 1," +
    "my team,roster,matchup,matchups,opponent,am i winning,what do i need to win," +
    "what do i need,win this week,what do i need on sunday,who do i play,who am i playing," +
    "my score",
  [`${L}lineup`]:
    "my team,roster,my roster,start sit,projections,who should i sit,flex,who do i start," +
    "set my lineup,start",
  [`${L}waivers`]:
    "faab,budget,waiver wire,free agents,add drop,watch list,watchlist,following,pick up," +
    "who should i pick up,who should i drop,who can i drop,worst player on my team,drop,add a player,waiver money,money left," +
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
    "how many bench spots,bench spots,roster spots,how many starters,starting spots,is this ppr,league scoring,roster size," +
    "trade deadline,league settings,how does scoring work,scoring,scoring rules," +
    "my league rules,playoff weeks",
  [`${L}standings`]:
    "final standings,how did we finish," +
    "rosters,other teams,first place,last place,my record,seed",
  [`${L}weeks-ahead`]:
    "byes,bye weeks,who do i play next,who do i play next week,next opponent,my schedule",
  [`${L}regret`]: "bench points,points left on bench",
  [`${L}moves`]:
    "trade history,recent moves,activity,lately,who made a trade,trades in my league," +
    "who dropped him,who picked him up,transactions,league trades",
  [`${L}whatif`]: "swap schedules,what if schedule",
  [`${L}league-history`]:
    "who won last year,last year,last season," +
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
    "who should i take first,first pick,first overall,who goes first,who goes first overall,best pick,breakouts,breakout players,undervalued players,undervalued,bargains,values,value picks,late round picks," +
    "adp,average pick,paste rankings,my rankings,rankings,projections,draft board,sleepers," +
    "who should i draft,top players,draft rankings,cheat sheet rankings",
  "/app/practice/": "auction,mock,mock draft",
  "/app/cheatsheet/":
    "print my list,auction values,auction prices,auction budget,dollar values,how much should i spend," +
    "auction,print",
  "/app/draft-order/":
    "who picks first,random draft order,set the draft order," + "randomizer,draft lottery",
  "/app/teams/": "injuries,injury report,injured,who is hurt,depth charts,starters",
  "/app/schedule/":
    "when does the season start,season opener,first game,schedule release," +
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
  "/app/":
    "draft date,draft time,what day is the draft,my draft spot,draft spot,draft position,my draft position,what pick do i have,follow my draft,draft assistant,draft helper,draft room,connect to my draft room," +
    "when is my draft,who should i draft,live draft,draft advice",
  "/app/rankings/":
    "best players this year," +
    "top players,best players,rest of season,ros,ros rankings,week rankings,projections",
  "/app/player-stats/":
    "last years stats,most points last year,stats last year,points last year,who scored the most points," +
    "game log,game logs,leaders,season stats",
  "/app/injuries/": "injury report,is he playing,who is out,inactives,suspended,practice",
  "/app/today/": "nfl news," + "news,player news,injury news,suspension,suspended,whats happening",
  "/app/trending/":
    "hot players,who is everyone adding,who is everybody adding,most added,popular," + "who to add",
  "/app/streamers/":
    "best defense,defense,which defense should i pick up,streamers,streaming defense," +
    "kicker,dst",
  "/app/nfl-playoffs/": "nfl playoffs,playoff bracket,super bowl",
  "/app/survivor/": "survivor",
  "/app/trade-check/": "is this trade fair,trade calculator,who wins this trade",
  "/app/trade-chart/":
    "how much is he worth,what is he worth,trade value,trade values,player value," +
    "trade chart,trade check,is this trade fair,trade calculator,who wins this trade",
  "/app/sunday-plan/": "what should i watch,which game should i watch,what do i need on sunday",
  "/app/career/":
    "how did i finish,my finishes,career stats," +
    "my championships,how many titles do i have,all my seasons",
  "/app/handcuffs/": "backup,backups,who is the backup",
  "/app/how-long-out/": "when is he back,when does he come back,return date",
  "/app/rewind/": "last years draft",
  [`${L}rivalries`]: "rivals,rival,my rival",
  "/app/board/#my-plan":
    "my plan,draft plan,plan my draft,plan my picks,auction plan,my auction plan",
  "/app/extension/": "how do i draft on espn,draft on espn,espn draft",
  "/app/moves/":
    "who changed teams,changed teams,new team,new teams,free agency,nfl free agency,free agent signings,signings,offseason moves,traded players,nfl trades,who signed",
  "/app/rookies/": "best rookies,rookie rankings,top rookies",
  "/app/next-season/":
    "early rankings,way too early rankings,way too early,first round next year,next years rankings,next year",
  "/app/season-values/": "best players last year,best picks last year,league winners",
  "/app/strategies/": "draft strategy,strategy,how should i draft",
  "/app/rounds/":
    "when to take a qb,when should i take a qb,when to draft a qb,when to draft a running back," +
    "when should i take a kicker,when to take a kicker,when should i draft a kicker,when to draft a defense",
  "/app/this-or-that/": "my list,queue,my queue,players i like,rank players",
  "/app/scouting/":
    "how does my league draft,what do my leaguemates do,draft habits,draft tendencies,how do they draft",
  "/app/depth-watch/": "who won the job,position battles,new starter",
  "/app/ages/": "age,ages,how old is he,player ages",
  "/app/season/": "my season,season summary,how was my season",
  "/app/stats/":
    "did your advice work,did the advice work,how good is the advice,is the advice any good,can i trust this",
  "/app/dynasty/": "dynasty rankings,dynasty values",
  "Dark colors": "dark mode,night mode",
  "Light colors": "light mode",
};
