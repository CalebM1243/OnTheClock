// Builds tests/chaos/client.ts into one Node file for the backend's draft-night chaos
// test (backend/tests/chaos/test_draft_night_chaos.py), which runs it against a real
// server process.
//
//     node scripts/build-chaos-client.mjs OUT_DIR    -> OUT_DIR/client.mjs
import { resolve } from "node:path";
import { build } from "vite";

const out = process.argv[2];
if (!out) {
    console.error("usage: node scripts/build-chaos-client.mjs OUT_DIR");
    process.exit(2);
}
await build({
    configFile: false,
    logLevel: "warn",
    root: resolve(import.meta.dirname, ".."),
    build: {
        ssr: "tests/chaos/client.ts",
        outDir: resolve(out),
        emptyOutDir: true,
        minify: false,
        rollupOptions: { output: { entryFileNames: "client.mjs", format: "es" } },
    },
    ssr: { noExternal: true },
});
