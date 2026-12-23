export const BOOT_CSS: string;
export const BOOT_APP: string;
export function withBootGuard(html: string, path: string): string;
export function bootGuardPlugin(): {
    name: string;
    transformIndexHtml: {
        order: "post";
        handler(html: string, context: { path: string }): string;
    };
};
