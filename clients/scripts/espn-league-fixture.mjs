// Rebuild the real-league snapshots (backend/tests/fixtures/espn/league/snapshots/) from
// the captured ESPN answers, by running the extension's reader on them
// (tests/espn-league-real.test.ts). Run after changing what the extension sends.
import { spawnSync } from "node:child_process";

const result = spawnSync("npx", ["vitest", "run", "tests/espn-league-real.test.ts"], {
    stdio: "inherit",
    shell: process.platform === "win32",
    env: { ...process.env, UPDATE_ESPN_LEAGUE: "1" },
});
process.exit(result.status ?? 1);
