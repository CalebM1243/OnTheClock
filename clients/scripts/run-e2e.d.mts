/** The browser-check runner: see run-e2e.mjs. */
export const OWN_PARTS: Record<string, string[]>;
export const PARTS: string[];
export const WEBKIT_FILES: string[];
export function filesOf(part: string, names: readonly string[]): string[];
export function runFiles(
    files: readonly string[],
    options?: {
        dir?: string;
        atOnce?: number;
        limitMs?: number;
        log?: (text: string) => void;
        command?: string;
        env?: NodeJS.ProcessEnv;
    },
): Promise<{ failed: string[]; seconds: number }>;
