export interface CssRule {
    head: string;
    body: string;
}
/** A first screen drawn as text, with the styles its page uses. */
export interface Drawn {
    html: string;
    css: string;
}
export const FIRST_CSS: string;
export const TITLE_CSS: string;
export function rules(css: string): CssRule[];
export function couldMatch(
    selector: string,
    classes: ReadonlySet<string>,
    tags: ReadonlySet<string>,
): boolean;
export function usedCss(css: string, html: string): string;
export function withoutUnusedVars(css: string): string;
export function withFirstScreen(page: string, drawn: Drawn): string;
export function drawFirstScreens(): Promise<Record<string, Drawn>>;
export function firstScreenPlugin(): {
    name: string;
    buildStart(): Promise<void>;
    transformIndexHtml: {
        order: "post";
        handler(html: string, context: { path: string }): string;
    };
};
