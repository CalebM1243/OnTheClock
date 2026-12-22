/* global window, location, fetch, btoa, navigator, Blob, Response, CompressionStream, AbortSignal */
/*
 * Keep a copy of a real ESPN league, sanitized (read-only on ESPN). Two uses: the last copy of
 * a finished season, and the test fixture of the League pages (docs/REAL-LEAGUE-TEST.md).
 *
 * Run it on a league page you are signed in to
 * (https://fantasy.espn.com/football/league?leagueId=...), as a bookmark or pasted into the
 * console. It reads nothing more unless the signed-in account owns a team in that league.
 * Then it asks ESPN, one request at a time with a pause between, for every view the
 * extension and the League page read (league views, free agents, the schedule, the Recent
 * Activity feed, the draft, standings) and, for every week so far, the rosters, the moves
 * with their bids, and the most-owned players with that week's projection and result, on a
 * team or not. A refused request is reported and the rest goes on; after several in a row it
 * stops asking. The box it draws says whether the copy is COMPLETE.
 *
 * Before anything leaves the page the answers are SANITIZED:
 *
 *  - the league id becomes 11111111 everywhere (numbers, text and paths);
 *  - every ESPN account id ({GUID}, with or without braces) becomes a made-up one, the same
 *    made-up id for the same account, so "which team is mine" still works (the person's own
 *    SWID becomes OWNER_SWID below);
 *  - team names, nicknames, places and abbreviations become "Team N"; managers become
 *    "Manager N"; the league name becomes "Test League", divisions "Division N"; logos
 *    become a placeholder;
 *  - client addresses and notification settings are dropped;
 *  - to keep the file small, ESPN's editorial text and expert rankings (`rankings`,
 *    `outlooks`, `seasonOutlook`) are dropped everywhere, each stat line's raw category
 *    tables (`stats`, `appliedStats`) are dropped from the week 2+ roster reads and the
 *    matchup read (week 1, the league views and free agents keep them whole), and the
 *    weekly player lists keep only who the player is and that week's two totals;
 *  - then a leak check refuses to save if any team name, manager name, display name, league
 *    name, the league id or an unmapped account id is still in the text.
 *
 * Player ids, names and stats (public NFL data) and team numbers are kept as ESPN sent them.
 * Nothing is saved until you press a button: "Save the file" downloads the gzipped copy,
 * "Copy as text" puts it on the clipboard as base64. The summary is in `window.__otcCapture`
 * (no names in it).
 */
window.__otcDone = (async () => {
    const PAUSE_MS = 1500;
    const TIMEOUT_MS = 30000;
    /** This many failed requests in a row and ESPN is left alone. */
    const GIVE_UP_AFTER = 4;
    /** Signed out, not allowed or too fast: nothing more is asked after one of these. */
    const REFUSALS = [401, 403, 429];
    /** Players asked for each week (and the smaller ask when ESPN refuses it). A 12-team
     * league has about 200 on rosters, so this reaches well into the free agents. */
    const WEEK_PLAYERS = [500, 250];
    /** Fewer players than this with both numbers and the week counts as missing. */
    const ENOUGH = 100;
    const OWNER_SWID = "{00000000-0000-4000-8000-000000000001}";
    const FAKE_LEAGUE = 11111111;
    const READS = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons";

    if (window.__otcRunning) return window.__otcCapture;
    window.__otcRunning = true;
    window.__otcCapture = null;
    if (window.__otcBox) window.__otcBox.remove();
    const box = document.createElement("div");
    window.__otcBox = box;
    box.style.cssText =
        "position:fixed;top:12px;left:12px;z-index:2147483647;max-width:560px;max-height:90vh;" +
        "overflow:auto;padding:16px;font:15px/1.4 sans-serif;background:#fff;color:#111;" +
        "border:3px solid #111;border-radius:8px";
    const status = line("OnTheClock: starting");
    document.body.appendChild(box);

    function line(text) {
        const el = document.createElement("div");
        el.textContent = text;
        box.appendChild(el);
        return el;
    }
    function button(text, onClick) {
        const el = document.createElement("button");
        el.textContent = text;
        el.style.cssText = "margin:8px 8px 8px 0;padding:10px 16px;font-size:17px";
        el.addEventListener("click", () => onClick(el));
        box.appendChild(el);
    }
    function refuse(why) {
        throw new Error(why);
    }

    try {
        return await copy();
    } catch (error) {
        status.textContent = `OnTheClock: nothing saved. ${error.message}`;
        throw error;
    } finally {
        window.__otcRunning = false;
    }

    async function copy() {
        const params = new URL(location.href).searchParams;
        const leagueId = params.get("leagueId");
        if (location.hostname !== "fantasy.espn.com" || !/^\d{1,12}$/.test(leagueId || "")) {
            refuse("Open your ESPN league's page first.");
        }
        const swid = decodeURIComponent(
            (document.cookie.match(/(?:^|;\s*)SWID=([^;]+)/) || [])[1] || "",
        );
        if (!swid) refuse("Sign in to ESPN first.");
        const now = new Date();
        // Before August the newest season with games is last year's.
        const season =
            Number(params.get("seasonId")) ||
            (now.getMonth() < 7 ? now.getFullYear() - 1 : now.getFullYear());
        const base = `${READS}/${season}/segments/0/leagues/${leagueId}`;

        let asked = 0;
        let failedInARow = 0;
        /** Why ESPN is no longer asked, once it isn't. */
        let stopped = null;
        async function read(path, url, filter) {
            if (stopped !== null) return { path, filter, status: 0, body: null };
            if (asked > 0) await new Promise((done) => setTimeout(done, PAUSE_MS));
            asked += 1;
            status.textContent = `OnTheClock: reading ESPN, request ${asked}. Keep this tab open.`;
            let code = 0;
            let body = null;
            try {
                const reply = await fetch(url, {
                    credentials: "include",
                    headers: filter === null ? {} : { "X-Fantasy-Filter": filter },
                    signal: AbortSignal.timeout(TIMEOUT_MS),
                });
                code = reply.status;
                if (reply.ok) body = await reply.json();
            } catch {
                // Timed out, offline, or not JSON: reported like a refusal.
            }
            failedInARow = body === null ? failedInARow + 1 : 0;
            if (REFUSALS.includes(code)) stopped = `ESPN answered ${code}`;
            else if (failedInARow >= GIVE_UP_AFTER)
                stopped = `${GIVE_UP_AFTER} requests in a row failed`;
            return { path, filter, status: code, body };
        }
        const get = (path, filter) => read(path, base + path, filter);

        const league = await get("?view=mSettings&view=mRoster&view=mTeam&view=mStatus", null);
        if (league.body === null) refuse(`ESPN answered ${league.status || "nothing"}.`);
        const bare = (g) => g.replace(/[{}]/g, "").toUpperCase();
        const mine = (league.body.teams || []).some((team) =>
            (team.owners || []).some((owner) => bare(String(owner)) === bare(swid)),
        );
        if (!mine) refuse("This account has no team in this league.");

        const period = league.body.scoringPeriodId;
        const state = league.body.status || {};
        const finalWeek = state.finalScoringPeriod || period;
        const lastWeek = Math.min(period, finalWeek, 18);
        const requests = [league];
        const freeAgentFilter = JSON.stringify({
            players: {
                filterStatus: { value: ["FREEAGENT", "WAIVERS"] },
                limit: 250,
                sortPercOwned: { sortPriority: 1, sortAsc: false },
                filterStatsForTopScoringPeriodIds: {
                    value: 2,
                    additionalValue: [`10${season}`, `11${season}${period}`],
                },
            },
        });
        const weekFilter = (week, limit) =>
            JSON.stringify({
                players: {
                    limit,
                    sortPercOwned: { sortPriority: 1, sortAsc: false },
                    filterStatsForTopScoringPeriodIds: {
                        value: 2,
                        additionalValue: [`01${season}${week}`, `11${season}${week}`],
                    },
                },
            });
        const activityFilter = JSON.stringify({
            topics: {
                filterType: { value: ["ACTIVITY_TRANSACTIONS"] },
                limit: 500,
                limitPerMessageSet: { value: 500 },
                offset: 0,
                sortMessageDate: { sortPriority: 1, sortAsc: false },
                sortFor: { sortPriority: 2, sortAsc: false },
                filterIncludeMessageTypeIds: { value: [244] },
            },
        });
        requests.push(
            await get(`?view=kona_player_info&scoringPeriodId=${period}`, freeAgentFilter),
        );
        const weeks = [];
        const fellBack = [];
        for (let week = 1; week <= lastWeek; week++) {
            const rosters = await get(`?view=mRoster&scoringPeriodId=${week}`, null);
            const moves = await get(`?view=mTransactions2&scoringPeriodId=${week}`, null);
            const path = `?view=kona_player_info&scoringPeriodId=${week}`;
            let players = await get(path, weekFilter(week, WEEK_PLAYERS[0]));
            if (players.body === null && stopped === null) {
                players = await get(path, weekFilter(week, WEEK_PLAYERS[1]));
                if (players.body !== null) fellBack.push(week);
            }
            requests.push(rosters, moves, players);
            weeks.push({ week, rosters, moves, players });
        }
        for (const path of [
            "?view=mMatchupScore",
            "?view=mMatchup&view=mMatchupScore",
            "?view=mDraftDetail",
            "?view=mStandings",
            "?view=mTeam",
            // The league as the scouting report reads it (teams, owners, the draft).
            "?view=mSettings&view=mTeam&view=mDraftDetail",
        ]) {
            requests.push(await get(path, null));
        }
        // The drafted players' names for the scouting report (the draft room reads them the
        // same way): ESPN's player list, narrowed to the ids on this season's draft board.
        const board = requests.find((r) => r.path === "?view=mDraftDetail");
        const picks = board?.body?.draftDetail?.picks || [];
        const draftedIds = [
            ...new Set(
                picks
                    .map((p) => p.playerId)
                    .filter((id) => Number.isInteger(id) && id !== -1 && id !== 0),
            ),
        ].slice(0, 1000);
        if (draftedIds.length > 0) {
            const filter = JSON.stringify({ filterIds: { value: draftedIds } });
            const url = `${READS}/${season}/players?view=players_wl`;
            requests.push(await read(url, url, filter));
        }
        requests.push(await get("/communication/?view=kona_league_communication", activityFilter));

        // --- what must not leave the page
        const lb = league.body;
        const secrets = new Set();
        const add = (value) => {
            // A bare number is not a name, and would be found in every date.
            if (typeof value === "string" && value.trim().length >= 2 && /[^\d\s.:+-]/.test(value))
                secrets.add(value.trim().toLowerCase());
        };
        add(lb.settings && lb.settings.name);
        for (const team of lb.teams || []) {
            add(team.name);
            add(team.location);
            add(team.nickname);
            add(team.abbrev);
            add(`${team.location || ""} ${team.nickname || ""}`);
        }
        for (const member of lb.members || []) {
            add(member.displayName);
            add(member.firstName);
            add(member.lastName);
            add(`${member.firstName || ""} ${member.lastName || ""}`);
        }
        const guidRe =
            /\{?[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}?/g;
        const guids = new Map();
        guids.set(bare(swid), OWNER_SWID.slice(1, -1));
        const fakeGuid = (g) => {
            const key = bare(g);
            if (!guids.has(key)) {
                guids.set(
                    key,
                    `00000000-0000-4000-8000-${String(guids.size + 2).padStart(12, "0")}`,
                );
            }
            const fake = guids.get(key);
            return g.startsWith("{") ? `{${fake}}` : fake;
        };
        /** Names rewritten beyond the usual renaming, by the field they were in. */
        const rewritten = {};
        const note = (key) => (rewritten[key] = (rewritten[key] || 0) + 1);

        // The league id as a whole number: not six digits in the middle of a stat's decimals.
        const idRe = () => new RegExp(`(?<![\\d.])${leagueId}(?!\\d)`, "g");
        // What this script itself writes.
        const PLACEHOLDER =
            /^(Team( \d+)?|T\d+|Test League|Division \d+|manager\d+|Manager|\d{1,2}|Redacted|https:\/\/example\.invalid\/logo\.png)$/;
        /** Fields that hold a name wherever they are, except on an NFL player. */
        const NAME_KEYS = ["name", "location", "nickname", "abbrev", "firstName", "lastName"];
        /** Fields people write in. Anywhere else, capitals are ESPN's own code words (WINNER,
         * WAIVERS_TRADITIONAL), whatever a team is called. */
        const FREE_TEXT = [...NAME_KEYS, "displayName", "message", "content", "text"];
        // Whole words only, the longest name first: a team called "Al" leaves "Allen" alone.
        const words = [...secrets]
            .sort((a, b) => b.length - a.length)
            .map((secret) => secret.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
        const namesRe = new RegExp(
            words.length > 0
                ? `(?<![\\p{L}\\p{N}])(?:${words.join("|")})(?![\\p{L}\\p{N}])`
                : "(?!)",
            "giu",
        );
        const TIME_KEY = /^\d{4}-\d\d-\d\dT[\d:.]+(Z|[+-]\d\d:?\d\d)?$/;
        const isPlayer = (object) => "defaultPositionId" in object;
        /** A value that is never searched for names: the public name of an NFL player, a
         * code word, or something this script wrote. */
        const exempt = (value, key, player) =>
            PLACEHOLDER.test(value) ||
            (player && ["fullName", "firstName", "lastName"].includes(key)) ||
            (!FREE_TEXT.includes(key) && /^[A-Z0-9_]+$/.test(value));

        function cleanIds(text) {
            return text.replace(guidRe, (g) => fakeGuid(g)).replace(idRe(), String(FAKE_LEAGUE));
        }
        function cleanString(text, key, player) {
            const out = cleanIds(text);
            if (exempt(out, key, player)) return out;
            // By the field's name, at any depth; the search of the text is the second line.
            const named = key === "displayName" || (!player && NAME_KEYS.includes(key));
            const replaced =
                named && out.trim() !== "" ? "Redacted" : out.replace(namesRe, "Redacted");
            if (replaced !== out) note(key);
            return replaced;
        }
        function clean(value, key, player) {
            if (Array.isArray(value)) return value.map((v) => clean(v, key, player));
            if (typeof value === "number") return value === Number(leagueId) ? FAKE_LEAGUE : value;
            if (typeof value === "string") return cleanString(value, key, player);
            if (value === null || typeof value !== "object") return value;
            const out = {};
            for (const [k, v] of Object.entries(value)) {
                if (k === "clientAddress" || k === "notificationSettings") continue;
                // Keys are ESPN's field names and numbers, never renamed.
                out[cleanIds(k)] = clean(v, k, isPlayer(value));
            }
            return out;
        }
        function renameTeamsAndMembers(body) {
            if (body === null || typeof body !== "object") return;
            if (body.settings && typeof body.settings.name === "string")
                body.settings.name = "Test League";
            const schedule = body.settings && body.settings.scheduleSettings;
            for (const division of (schedule && schedule.divisions) || []) {
                if ("name" in division) division.name = `Division ${division.id}`;
            }
            for (const team of Array.isArray(body.teams) ? body.teams : []) {
                if (typeof team !== "object" || team === null || !Number.isInteger(team.id))
                    continue;
                if ("name" in team) team.name = `Team ${team.id}`;
                if ("location" in team) team.location = "Team";
                if ("nickname" in team) team.nickname = String(team.id);
                if ("abbrev" in team) team.abbrev = `T${team.id}`;
                if ("logo" in team) team.logo = "https://example.invalid/logo.png";
            }
            (Array.isArray(body.members) ? body.members : []).forEach((member, i) => {
                if ("displayName" in member) member.displayName = `manager${i + 1}`;
                if ("firstName" in member) member.firstName = "Manager";
                if ("lastName" in member) member.lastName = String(i + 1);
            });
        }
        const EDITORIAL = new Set(["rankings", "outlooks", "seasonOutlook"]);
        const RAW_STATS = new Set(["stats", "appliedStats"]);
        function trim(value, rawStats) {
            if (Array.isArray(value)) return value.map((v) => trim(v, rawStats));
            if (value === null || typeof value !== "object") return value;
            const isStatLine = "statSourceId" in value && "statSplitTypeId" in value;
            const out = {};
            for (const [k, v] of Object.entries(value)) {
                if (EDITORIAL.has(k) || (!rawStats && isStatLine && RAW_STATS.has(k))) continue;
                out[k] = trim(v, rawStats);
            }
            return out;
        }
        const keepsRawStats = (path) =>
            !/view=mMatchup&/.test(path) && !/view=mRoster&scoringPeriodId=(?!1$)\d+$/.test(path);
        /** A weekly player list, down to who each player is and that week's two totals. */
        function slim(body, week) {
            return {
                players: (body.players || []).map((entry) => {
                    const p = entry.player || {};
                    return {
                        id: entry.id,
                        onTeamId: entry.onTeamId,
                        status: entry.status,
                        player: {
                            id: p.id,
                            fullName: p.fullName,
                            defaultPositionId: p.defaultPositionId,
                            proTeamId: p.proTeamId,
                            injuryStatus: p.injuryStatus,
                            percentOwned: p.ownership && p.ownership.percentOwned,
                            stats: (p.stats || [])
                                .filter((s) => isWeek(s, week))
                                .map((s) => ({
                                    seasonId: s.seasonId,
                                    scoringPeriodId: s.scoringPeriodId,
                                    statSourceId: s.statSourceId,
                                    statSplitTypeId: s.statSplitTypeId,
                                    appliedTotal: s.appliedTotal,
                                })),
                        },
                    };
                }),
            };
        }
        function isWeek(s, week) {
            return s.seasonId === season && s.scoringPeriodId === week && s.statSplitTypeId === 1;
        }
        const weekOfList = new Map(weeks.map((w) => [w.players, w.week]));
        const cleaned = requests.map((r) => {
            let body = r.body;
            if (body !== null && weekOfList.has(r)) body = slim(body, weekOfList.get(r));
            else if (body !== null) body = trim(body, keepsRawStats(r.path));
            renameTeamsAndMembers(body);
            return {
                path: r.path,
                filter: r.filter,
                status: r.status,
                body: clean(body, "", false),
            };
        });
        const bundle = {
            format: 1,
            note: "Real ESPN league responses, sanitized by clients/scripts/espn-league-capture.mjs",
            captured: now.toISOString().slice(0, 10),
            season,
            leagueId: String(FAKE_LEAGUE),
            ownerSwid: OWNER_SWID,
            period,
            requests: cleaned,
        };

        // --- leak check: nothing named, no real league id, no unmapped account id
        const text = JSON.stringify(bundle);
        const leaks = [];
        const named = (value) => {
            for (const found of value.match(namesRe) || [])
                leaks.push(`a name (${found.length} chars)`);
        };
        // Only ESPN's answers: the paths and filters are this script's own words.
        const look = (value, key, player) => {
            if (typeof value === "string") {
                if (!exempt(value, key, player)) named(value);
            } else if (value !== null && typeof value === "object") {
                const list = Array.isArray(value);
                for (const [k, v] of Object.entries(value)) {
                    // ESPN's field names and ids are plain words; anything else could be a name.
                    // ESPN also keys some maps by time (waiverProcessStatus).
                    if (!list && !/^[A-Za-z0-9_]+$/.test(k) && !TIME_KEY.test(k)) named(k);
                    look(v, list ? key : k, list ? player : isPlayer(value));
                }
            }
        };
        for (const r of bundle.requests) look(r.body, "", false);
        if (idRe().test(text)) leaks.push("the league id");
        for (const g of text.match(guidRe) || []) {
            if (!bare(g).startsWith("00000000-0000-4000-8000-")) leaks.push("an account id");
        }

        // --- is it all there?
        const onRoster = (entry) => entry.playerPoolEntry && entry.playerPoolEntry.player;
        function tally(w) {
            const rostered = new Map();
            for (const team of (w.rosters.body && w.rosters.body.teams) || []) {
                for (const entry of (team.roster && team.roster.entries) || []) {
                    const p = onRoster(entry);
                    if (p) rostered.set(p.id, p);
                }
            }
            const all = new Map(rostered);
            for (const entry of (w.players.body && w.players.body.players) || []) {
                if (entry.player && !all.has(entry.player.id))
                    all.set(entry.player.id, entry.player);
            }
            let both = 0;
            let free = 0;
            for (const [id, p] of all) {
                const has = (source) =>
                    (p.stats || []).some(
                        (s) =>
                            isWeek(s, w.week) &&
                            s.statSourceId === source &&
                            typeof s.appliedTotal === "number",
                    );
                if (has(0) && has(1)) {
                    both += 1;
                    if (!rostered.has(id)) free += 1;
                }
            }
            return { week: w.week, players: both, freeAgents: free };
        }
        const counts = weeks.map(tally);
        const problems =
            stopped === null ? [] : [`${stopped}, so it stopped asking. Try again later.`];
        const firstWeek = state.firstScoringPeriod || 1;
        /** A team the week should have a roster for: it hadn't been knocked out yet. */
        const playing = (team, week) =>
            week >= firstWeek &&
            !(team.eliminationMatchupPeriod > 0 && team.eliminationMatchupPeriod <= week);
        const filled = (w) =>
            (lb.teams || []).every(
                (team) =>
                    !playing(team, w.week) ||
                    (w.rosters.body.teams || []).some(
                        (t) => t.id === team.id && t.roster?.entries?.length > 0,
                    ),
            );
        weeks.forEach((w, i) => {
            const missing = [];
            if (w.rosters.body === null || !filled(w)) missing.push("rosters");
            if (!Array.isArray(w.moves.body?.transactions)) missing.push("moves and bids");
            if (w.players.body === null) missing.push("player list");
            else if (counts[i].players < ENOUGH || counts[i].freeAgents === 0)
                missing.push(
                    `projections and results (${counts[i].players} players, ${counts[i].freeAgents} free agents)`,
                );
            if (missing.length > 0) problems.push(`Week ${w.week}: missing ${missing.join(", ")}.`);
        });
        for (const r of requests) {
            const weekly = weeks.some((w) => r === w.rosters || r === w.moves || r === w.players);
            if (!weekly && r.body === null)
                problems.push(`ESPN refused ${r.path.split("?view=")[1]} (${r.status}).`);
        }
        const moved = weeks.some((w) => w.moves.body?.transactions?.length > 0);
        if (weeks.length > 0 && !moved) problems.push("ESPN listed no moves in any week.");
        const answer = (path) => requests.find((r) => r.path === path)?.body;
        const drafted = answer("?view=mDraftDetail");
        if (drafted && !(drafted.draftDetail?.picks?.length > 0))
            problems.push("The draft is empty.");
        const games = answer("?view=mMatchupScore");
        if (games && !(games.schedule?.length > 0)) problems.push("The schedule is empty.");
        // The last week is over once ESPN moves past it, or, if it never does, well after the
        // NFL season ends.
        const over =
            period > finalWeek || (period === finalWeek && now >= new Date(season + 1, 0, 13));
        if (!over) {
            const from = Math.min(period, finalWeek);
            const weeksLeft =
                from === finalWeek ? `Week ${from} isn't` : `Weeks ${from} to ${finalWeek} aren't`;
            problems.push(`${weeksLeft} over yet. Run this again afterwards.`);
        }
        if (leaks.length > 0)
            problems.unshift("A name or id is still in it, so nothing can be saved.");

        const teams = lb.teams || [];
        const claims = weeks.flatMap((w) =>
            ((w.moves.body && w.moves.body.transactions) || []).filter((t) => t.type === "WAIVER"),
        );
        const complete = problems.length === 0;
        window.__otcCapture = {
            complete,
            problems,
            season,
            period,
            finalWeek,
            weeks: counts,
            teams: teams.length,
            claims: claims.length,
            requests: cleaned.map((r) => `${r.status} ${r.path}${r.filter ? " +filter" : ""}`),
            bytes: text.length,
            accounts: guids.size,
            rewritten,
            fellBack,
            leaks,
        };
        status.textContent = complete ? "COMPLETE: this copy has everything." : "INCOMPLETE";
        status.style.cssText = `font-size:20px;font-weight:bold;color:${complete ? "#0a6b2d" : "#b00020"}`;
        for (const problem of problems) line(problem);
        if (fellBack.length > 0)
            line(
                `Week ${fellBack.join(", ")}: ESPN refused the long player list, so only the ` +
                    `${WEEK_PLAYERS[1]} most-owned (fewer free agents).`,
            );
        const fields = Object.entries(rewritten).map(([key, n]) => `${key} (${n})`);
        if (fields.length > 0) line(`Names were also rewritten in: ${fields.join(", ")}.`);
        if (leaks.length > 0)
            throw new Error(`not saved: ${leaks.length} leaks (${leaks.slice(0, 3).join(", ")})`);
        line(
            `${season}, ${teams.length} teams, ${claims.length} waiver claims. Players with a projection ` +
                `and a result (free agents in brackets), by week:`,
        );
        line(counts.map((c) => `${c.week}: ${c.players} (${c.freeAgents})`).join(", "));

        const gz = new Blob([text]).stream().pipeThrough(new CompressionStream("gzip"));
        const blob = await new Response(gz).blob();
        window.__otcCapture.gzipBytes = blob.size;
        const kind = state.createdAsLeagueType === 6 ? "guillotine" : "league";
        const name = `ontheclock-espn-${season}-${kind}-${teams.length}-teams.json.gz`;
        button(`Save the file (${Math.ceil(blob.size / 1024)} KB)`, (el) => {
            const link = document.createElement("a");
            link.href = URL.createObjectURL(blob);
            link.download = name;
            link.click();
            el.textContent = `Saved ${name} to your Downloads`;
        });
        // For a browser where downloading is off (docs/REAL-LEAGUE-TEST.md).
        const bytes = new Uint8Array(await blob.arrayBuffer());
        let binary = "";
        for (let i = 0; i < bytes.length; i += 0x8000) {
            binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
        }
        const base64 = btoa(binary);
        window.__otcCapture.base64Chars = base64.length;
        button("Copy as text", async (el) => {
            await navigator.clipboard.writeText(base64);
            el.textContent = `Copied ${base64.length} characters`;
        });
        return window.__otcCapture;
    }
})();
