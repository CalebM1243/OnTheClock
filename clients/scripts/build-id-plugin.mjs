// A Vite plugin for the dashboard build: writes /app/build-id.json, the fingerprint of the
// client source this server was built from, which an old copy of the extension compares
// with its own (src/extension/freshness.ts).
import { sourceFingerprint } from "./source-fingerprint.mjs";

export function buildIdPlugin(root) {
    return {
        name: "ontheclock-build-id",
        generateBundle() {
            this.emitFile({
                type: "asset",
                fileName: "build-id.json",
                source: `${JSON.stringify({ source: sourceFingerprint(root) })}\n`,
            });
        },
    };
}
