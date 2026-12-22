/* global window, location, fetch, btoa, navigator, Blob, Response, CompressionStream */
/*
 * Capture a real ESPN league's responses as a sanitized test fixture (read-only on ESPN).
 *
 * Run it in the browser console of an ESPN fantasy football league page you are signed in
 * to (https://fantasy.espn.com/football/league?leagueId=...). It asks ESPN for every view
 * the extension and the League page read (league views, free agents, each week's rosters
 * and moves, the schedule, the Recent Activity feed, the draft, standings), with the page's
 * own login, exactly as the extension does. Then it SANITIZES the answers before anything
 * leaves the page:
 *
 *  - the league id becomes 11111111 everywhere (numbers, text and paths);
 *  - every ESPN account id ({GUID}, with or without braces) becomes a made-up one, the same
 *    made-up id for the same account, so "which team is mine" still works (the person's own
 *    SWID becomes OWNER_SWID below);
 *  - team names, nicknames, places and abbreviations become "Team N"; managers become
 *    "Manager N"; the league name becomes "Test League"; logos become a placeholder;
 *  - client addresses and notification settings are dropped;
 *  - to keep the file small, ESPN's editorial text and expert rankings (`rankings`,
 *    `outlooks`, `seasonOutlook`) are dropped everywhere, and each stat line's raw category
 *    tables (`stats`, `appliedStats`) are dropped from the week 2+ roster reads and the
 *    matchup read (week 1, the league views and free agents keep them whole);
 *  - then a leak check refuses to save if any team name, manager name, display name, league
 *    name, the league id or an unmapped account id is still anywhere in the text.
 *
 * Player ids, names and stats (public NFL data) and team numbers are kept as ESPN sent them.
 * Nothing is downloaded: click the button it adds to copy the gzipped file (base64) to the
 * clipboard; the summary is in `window.__otcCapture` (no names in it). Put the file at
 * backend/tests/fixtures/espn/league/espn-league-fixture.json.gz and run
 * `npm run fixture:espn-league` in clients/ to rebuild the snapshots the tests check.
 */
(async () => {
    const OWNER_SWID = "{00000000-0000-4000-8000-000000000001}";
    const FAKE_LEAGUE = 11111111;
    const READS = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons";
    const params = new URL(location.href).searchParams;
    const leagueId = params.get("leagueId");
    if (leagueId === null || !/^\d{1,12}$/.test(leagueId)) throw new Error("open a league page");
    const now = new Date();
    const season =
        Number(params.get("seasonId")) ||
        (now.getMonth() < 2 ? now.getFullYear() - 1 : now.getFullYear());
    const base = `${READS}/${season}/segments/0/leagues/${leagueId}`;

    async function get(path, filter) {
        const headers = filter === null ? {} : { "X-Fantasy-Filter": filter };
        const reply = await fetch(base + path, { credentials: "include", headers });
        return { path, filter, status: reply.status, body: reply.ok ? await reply.json() : null };
    }

    const league = await get("?view=mSettings&view=mRoster&view=mTeam&view=mStatus", null);
    if (league.body === null) throw new Error(`ESPN answered ${league.status}`);
    const period = league.body.scoringPeriodId;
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
    requests.push(await get(`?view=kona_player_info&scoringPeriodId=${period}`, freeAgentFilter));
    for (let week = 1; week < period; week++) {
        requests.push(
            ...(await Promise.all([
                get(`?view=mRoster&scoringPeriodId=${week}`, null),
                get(`?view=mTransactions2&scoringPeriodId=${week}`, null),
            ])),
        );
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
    const picks = (board && board.body && board.body.draftDetail.picks) || [];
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
        const reply = await fetch(url, {
            credentials: "include",
            headers: { "X-Fantasy-Filter": filter },
        });
        requests.push({
            path: url,
            filter,
            status: reply.status,
            body: reply.ok ? await reply.json() : null,
        });
    }
    requests.push(await get("/communication/?view=kona_league_communication", activityFilter));

    // --- what must not leave the page
    const lb = league.body;
    const secrets = new Set();
    const add = (value) => {
        if (typeof value === "string" && value.trim().length >= 4)
            secrets.add(value.trim().toLowerCase());
    };
    add(lb.settings && lb.settings.name);
    for (const team of lb.teams || []) {
        add(team.name);
        add(team.location);
        add(team.nickname);
        add(`${team.location || ""} ${team.nickname || ""}`);
    }
    for (const member of lb.members || []) {
        add(member.displayName);
        add(`${member.firstName || ""} ${member.lastName || ""}`);
    }
    const guidRe =
        /\{?[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}?/g;
    const guids = new Map();
    const swid = (document.cookie.match(/(?:^|;\s*)SWID=([^;]+)/) || [])[1];
    const bare = (g) => g.replace(/[{}]/g, "").toUpperCase();
    if (swid) guids.set(bare(decodeURIComponent(swid)), OWNER_SWID.slice(1, -1));
    const fakeGuid = (g) => {
        const key = bare(g);
        if (!guids.has(key)) {
            guids.set(key, `00000000-0000-4000-8000-${String(guids.size + 2).padStart(12, "0")}`);
        }
        const fake = guids.get(key);
        return g.startsWith("{") ? `{${fake}}` : fake;
    };
    const fakes = new Set();
    let redactions = 0;

    function cleanString(text) {
        let out = text.replace(guidRe, (g) => {
            const fake = fakeGuid(g);
            fakes.add(bare(fake));
            return fake;
        });
        out = out.split(leagueId).join(String(FAKE_LEAGUE));
        for (const secret of secrets) {
            const pattern = new RegExp(secret.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi");
            const replaced = out.replace(pattern, "Redacted");
            if (replaced !== out) redactions += 1;
            out = replaced;
        }
        return out;
    }
    function clean(value, key) {
        if (Array.isArray(value)) return value.map((v) => clean(v, key));
        if (typeof value === "number") return value === Number(leagueId) ? FAKE_LEAGUE : value;
        if (typeof value === "string") return cleanString(value);
        if (value === null || typeof value !== "object") return value;
        const out = {};
        for (const [k, v] of Object.entries(value)) {
            if (k === "clientAddress" || k === "notificationSettings") continue;
            out[cleanString(k)] = clean(v, k);
        }
        return out;
    }
    function renameTeamsAndMembers(body) {
        if (body === null || typeof body !== "object") return;
        if (body.settings && typeof body.settings.name === "string")
            body.settings.name = "Test League";
        for (const team of Array.isArray(body.teams) ? body.teams : []) {
            if (typeof team !== "object" || team === null || !Number.isInteger(team.id)) continue;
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
    const cleaned = requests.map((r) => {
        const body = r.body === null ? null : trim(r.body, keepsRawStats(r.path));
        renameTeamsAndMembers(body);
        return {
            path: r.path,
            filter: r.filter,
            status: r.status,
            body: clean(body, ""),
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
    const lower = text.toLowerCase();
    const leaks = [];
    for (const secret of secrets)
        if (lower.includes(secret)) leaks.push(`a name (${secret.length} chars)`);
    if (text.includes(leagueId)) leaks.push("the league id");
    for (const g of text.match(guidRe) || []) {
        if (!bare(g).startsWith("00000000-0000-4000-8000-")) leaks.push("an account id");
    }
    window.__otcCapture = {
        season,
        period,
        requests: cleaned.map((r) => `${r.status} ${r.path}${r.filter ? " +filter" : ""}`),
        bytes: text.length,
        accounts: guids.size,
        redactions,
        leaks,
    };
    if (leaks.length > 0)
        throw new Error(`not saved: ${leaks.length} leaks (${leaks.slice(0, 3).join(", ")})`);
    const gz = new Blob([text]).stream().pipeThrough(new CompressionStream("gzip"));
    const blob = await new Response(gz).blob();
    window.__otcCapture.gzipBytes = blob.size;
    // No download: a button on the page copies the gzipped file, base64-encoded, to the
    // clipboard (copying needs a click). Save it as text and decode it, e.g. in PowerShell:
    //   [IO.File]::WriteAllBytes("espn-league-fixture.json.gz",
    //     [Convert]::FromBase64String((Get-Clipboard -Raw).Trim()))
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) {
        binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    }
    const base64 = btoa(binary);
    window.__otcCapture.base64Chars = base64.length;
    const button = document.createElement("button");
    button.textContent = "Copy the OnTheClock test file";
    button.style.cssText =
        "position:fixed;top:12px;left:12px;z-index:2147483647;padding:16px;font-size:18px";
    button.addEventListener("click", async () => {
        await navigator.clipboard.writeText(base64);
        button.textContent = `Copied ${base64.length} characters`;
    });
    document.body.appendChild(button);
    return window.__otcCapture;
})();
