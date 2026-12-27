import type { Plugin } from "vite";

export function packed(bytes: Uint8Array): Promise<Buffer>;
export function packScripts(folder: string): Promise<void>;
export function packedPlugin(): Plugin;
