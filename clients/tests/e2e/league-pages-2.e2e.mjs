// The other half of league-pages.e2e.mjs: the screens it leaves out, audited the same way.
// Run after the dashboard's build, as that file.
process.env.OTC_LEAGUE_HALF = "1";
await import("./league-pages.e2e.mjs");
