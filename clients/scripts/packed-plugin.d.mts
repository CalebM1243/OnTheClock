import type { Plugin } from "vite";

export const PACKED_SUFFIX: string;
export const PACKED_FROM_BYTES: number;
export function packed(code: string): Buffer;
export function packedScripts(bundle: Record<string, unknown>): [name: string, bytes: Buffer][];
export function packedPlugin(): Plugin & {
    apply: "build";
    writeBundle(options: { dir: string }, bundle: Record<string, unknown>): void;
};
