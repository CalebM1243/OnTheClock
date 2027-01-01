/** The check that no update drops what open pages read: see api-kept.mjs. */
export interface Description {
    paths: Record<string, unknown>;
    components: { schemas: Record<string, unknown> };
}
export interface Found {
    name: string;
    said: string;
    warning: boolean;
}
export interface Allowed {
    file: string;
    name?: string;
    reason?: string;
    safeFrom?: string;
}
export function load(path: string): Description;
export function compare(before: Description, after: Description): Found[];
export function exceptions(folder: string): Allowed[];
export function judge(
    found: Found[],
    allowed: Allowed[],
    today: string,
): { errors: string[]; warnings: string[] };
