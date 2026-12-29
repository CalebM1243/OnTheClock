/** Types for webstore.mjs (a plain Node script, imported by the tests). */
export const PERMISSIONS: Record<string, string>;
export const OPTIONAL_PERMISSIONS: Record<string, string>;
export const PAGE_HOSTS: string[];
export const SERVER_HOST: string;
export const ESPN_API_HOST: string;
export const ESPN_WRITE_HOST: string;
export const SITE_PAGES: string[];
export const INSTALL_HOSTS: string[];
export const MAX_NAME: number;
export const MAX_SHORT_NAME: number;
export const MAX_DESCRIPTION: number;
export const STORE_TITLE: string;
export function forWebStore<M extends object>(manifest: M): M;
export function validVersion(version: unknown): boolean;
export function versionAfter(later: string, earlier: string): boolean;
export function storeProblems(
    manifest: object,
    files: string[],
    iconSizes?: Record<string, number>,
): string[];
export function codeProblems(name: string, text: string): string[];
