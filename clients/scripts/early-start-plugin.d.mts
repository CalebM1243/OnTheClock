/** What the plugin reads of a built file. */
export interface BuiltFile {
    type: string;
    name?: string;
    fileName: string;
    imports?: string[];
    dynamicImports?: string[];
}
export function files(bundle: Record<string, BuiltFile>, name: string, later?: boolean): string[];
export function nextPages(bundle: Record<string, BuiltFile>): Record<string, string[]>;
export function withEarlyStart(html: string, path: string, names: readonly string[]): string;
export function withFilesForKnown(html: string, path: string, names: readonly string[]): string;
export function earlyStartPlugin(): {
    name: string;
    generateBundle(options: unknown, bundle: unknown): void;
    transformIndexHtml: {
        order: "post";
        handler(
            html: string,
            context: { path: string; bundle?: Record<string, unknown> | undefined },
        ): string;
    };
};
export function pageParts(
    bundle: Record<string, BuiltFile>,
    path: string,
): Record<string, string[]>;
export function withParts(
    html: string,
    path: string,
    parts: Readonly<Record<string, readonly string[]>>,
): string;

/** The parts the build made no script for. */
export function partsNotBuilt(bundle: Bundle, path: string): string[];

/** What a page asks for first: a list, or on the League page one for each page under More. */
type Asks = readonly string[] | Readonly<Record<string, readonly string[]>>;
export function withAsks(html: string, path: string, asks: Asks): string;
export function pageAsks(
    path: string,
    pages?: readonly { file: string; early?: readonly string[] }[],
): Asks;
