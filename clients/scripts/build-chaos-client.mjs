// Builds the Node drivers for the backend's draft-night chaos tests (backend/tests/chaos),
// which run them against a real server process: tests/chaos/client.ts (the channel
// client) and tests/chaos/espn-client.ts (the ESPN relay and its channels), each into
// one file.
//
//     node scripts/build-chaos-client.mjs OUT_DIR
//         -> OUT_DIR/client.mjs, OUT_DIR/espn-client.mjs
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { build } from "vite";

const out = process.argv[2];
if (!out) {
    console.error("usage: node scripts/build-chaos-client.mjs OUT_DIR");
    process.exit(2);
}
// The types are not committed. In a process of its own: it exits when they are current.
execFileSync(process.execPath, [resolve(import.meta.dirname, "gen-api.mjs")], { stdio: "inherit" });
await build({
    configFile: false,
    logLevel: "warn",
    root: resolve(import.meta.dirname, ".."),
    build: {
        ssr: true,
        outDir: resolve(out),
        emptyOutDir: true,
        minify: false,
        rollupOptions: {
            input: {
                client: "tests/chaos/client.ts",
                "espn-client": "tests/chaos/espn-client.ts",
            },
            output: { entryFileNames: "[name].mjs", format: "es" },
        },
    },
    ssr: { noExternal: true },
});
