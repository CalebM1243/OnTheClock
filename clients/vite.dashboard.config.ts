import { resolve } from "node:path";

import preact from "@preact/preset-vite";
import { defineConfig } from "vite";

import { appHeadPlugin } from "./scripts/app-head-plugin.mjs";
import { bootGuardPlugin } from "./scripts/boot-guard-plugin.mjs";
import { earlyStartPlugin } from "./scripts/early-start-plugin.mjs";
import { firstScreenPlugin } from "./scripts/first-screen-plugin.mjs";
import { staticPagesPlugin } from "./scripts/static-pages-plugin.mjs";
import { cssCommentsPlugin } from "./scripts/css-comments-plugin.mjs";
import { fontsPlugin } from "./scripts/fonts-plugin.mjs";
import { packedPlugin } from "./scripts/packed-plugin.mjs";
import { pageFadePlugin } from "./scripts/page-fade-plugin.mjs";
import { themeInitPlugin } from "./scripts/theme-init-plugin.mjs";
import { drawnPagePlugin } from "./scripts/drawn-page-plugin.mjs";
import { siteChromePlugin } from "./scripts/site-chrome-plugin.mjs";
import { searchHeadPlugin } from "./scripts/search-head-plugin.mjs";
import { buildIdPlugin } from "./scripts/build-id-plugin.mjs";

// The dashboard page, built into dist/dashboard: static files for the backend to
// serve from its own origin. Eighteen pages: the draft panel (index.html, at /app/), the
// stats page (stats/index.html, at /app/stats/), the strategies page
// (strategies/index.html, at /app/strategies/), the waiver page (league/index.html,
// at /app/league/), the dynasty trade values (dynasty/index.html, at /app/dynasty/), the keeper page (keepers/index.html, at /app/keepers/), "Who should I start?" (start/index.html, at
// /app/start/), touchdown luck (touchdowns/index.html, at /app/touchdowns/), who changed clubs (moves/index.html, at /app/moves/), the
// backup cheat sheet (cheatsheet/index.html, at /app/cheatsheet/), the privacy notice
// (privacy/index.html, at /app/privacy/: plain HTML that reads without script, as anyone
// may be sent its link) and the user guide (guide/index.html, at /app/guide/, the same; its
// pictures come from scripts/guide-screenshots.mjs), the terms of use (terms/index.html, at
// /app/terms/, the same) and the account page (account/index.html, at /app/account/:
// see or delete what is kept for your account), the practice draft
// (practice/index.html, at /app/practice/: a draft against computer leaguemates) and
// the draft rewind (rewind/index.html, at /app/rewind/: a past draft replayed with
// the advice) and the scouting report (scouting/index.html, at /app/scouting/:
// leaguemates' habits before a draft), the handcuffs page (handcuffs/index.html, at
// /app/handcuffs/: every team's backup running back), the NFL teams page (teams/index.html,
// at /app/teams/: each club's depth chart), what your scoring changes (scoring/index.html,
// at /app/scoring/), Trending (trending/index.html, at
// /app/trending/: whom everybody adds and drops), the problem report form
// (problem/index.html, at /app/problem/: "Report a problem", linked from every footer),
// score corrections (corrections/index.html, at /app/corrections/),
// your career (career/index.html, at /app/career/),
// What's new (new/index.html, at /app/new/) and
// the try-a-draft page (try/index.html, at /app/try/: four picks without an account) and
// Sunday on the TV (sunday/index.html, at /app/sunday/: the league's matchups on a big screen).
// your season in cards (season/index.html, at /app/season/).
// defenses and kickers ahead (streamers/index.html, at /app/streamers/).
const root = resolve(import.meta.dirname, "src/dashboard");

export default defineConfig({
  root,
  base: "./",
  plugins: [
    cssCommentsPlugin(),
    preact(),
    buildIdPlugin(import.meta.dirname),
    bootGuardPlugin(),
    firstScreenPlugin(),
    drawnPagePlugin(),
    siteChromePlugin(),
    appHeadPlugin(),
    staticPagesPlugin(),
    themeInitPlugin(),
    // After the color script: it names files on its tag.
    earlyStartPlugin(),
    fontsPlugin(),
    searchHeadPlugin(),
    pageFadePlugin(),
    // Last: it packs the scripts as every plugin before it left them.
    packedPlugin(),
  ],
  build: {
    outDir: "../../dist/dashboard",
    emptyOutDir: true,
    target: "es2022",
    // Pages fetch a piece with import() (the first page does). The polyfill that would add
    // is only for browsers older than the ones this runs on, and it costs every page 389 B.
    modulePreload: { polyfill: false },
    rolldownOptions: {
      input: {
        main: resolve(root, "index.html"),
        stats: resolve(root, "stats/index.html"),
        strategies: resolve(root, "strategies/index.html"),
        guillotine: resolve(root, "guillotine/index.html"),
        league: resolve(root, "league/index.html"),
        board: resolve(root, "board/index.html"),
        rookies: resolve(root, "rookies/index.html"),
        dynasty: resolve(root, "dynasty/index.html"),
        rankings: resolve(root, "rankings/index.html"),
        "how-long-out": resolve(root, "how-long-out/index.html"),
        keepers: resolve(root, "keepers/index.html"),
        picks: resolve(root, "picks/index.html"),
        "trade-check": resolve(root, "trade-check/index.html"),
        start: resolve(root, "start/index.html"),
        touchdowns: resolve(root, "touchdowns/index.html"),
        moves: resolve(root, "moves/index.html"),
        cheatsheet: resolve(root, "cheatsheet/index.html"),
        scouting: resolve(root, "scouting/index.html"),
        scoring: resolve(root, "scoring/index.html"),
        corrections: resolve(root, "corrections/index.html"),
        career: resolve(root, "career/index.html"),
        privacy: resolve(root, "privacy/index.html"),
        guide: resolve(root, "guide/index.html"),
        terms: resolve(root, "terms/index.html"),
        account: resolve(root, "account/index.html"),
        extension: resolve(root, "extension/index.html"),
        practice: resolve(root, "practice/index.html"),
        handcuffs: resolve(root, "handcuffs/index.html"),
        roles: resolve(root, "roles/index.html"),
        teams: resolve(root, "teams/index.html"),
        recap: resolve(root, "recap/index.html"),
        try: resolve(root, "try/index.html"),
        leaders: resolve(root, "leaders/index.html"),
        sunday: resolve(root, "sunday/index.html"),
        host: resolve(root, "host/index.html"),
        streamers: resolve(root, "streamers/index.html"),
        rewind: resolve(root, "rewind/index.html"),
        hindsight: resolve(root, "hindsight/index.html"),
        outlook: resolve(root, "outlook/index.html"),
        trending: resolve(root, "trending/index.html"),
        problem: resolve(root, "problem/index.html"),
        new: resolve(root, "new/index.html"),
        season: resolve(root, "season/index.html"),
        // Not a page: the small script earlyStartPlugin puts at the top of every page.
        early: resolve(import.meta.dirname, "src/site/early-start.ts"),
      },
    },
  },
});
