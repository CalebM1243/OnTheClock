import type { Plugin } from "vite";

export const DESCRIPTIONS: Readonly<Record<string, string>>;
export function withDescription(html: string, path: string): string;
export interface FrontWords {
    readonly HEADLINE: string;
    readonly LEDE: string;
    readonly WORKS_WITH: string;
    readonly LIMITS: string;
    readonly RESULT: {
        readonly championships: {
            readonly value: string;
            readonly label: string;
            readonly rates: string;
        };
        readonly playoffs: {
            readonly title: string;
            readonly ours: { readonly value: string; readonly label: string };
            readonly without: { readonly value: string; readonly label: string };
        };
        readonly qualifier: string;
        readonly how: { readonly label: string; readonly href: string };
    };
    readonly COVERS: readonly {
        readonly title: string;
        readonly text: string;
        readonly number?: { readonly line: string; readonly note: string };
    }[];
}
export function plainFront(words: FrontWords): string;
export function frontWords(): Promise<FrontWords>;
export function withOnward(
    html: string,
    path: string,
    pages?: readonly { readonly file: string; readonly label: string; readonly opens?: string }[],
): string;
export function searchHeadPlugin(): Plugin;
