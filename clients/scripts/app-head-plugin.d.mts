export const SCREENS: [number, number, number][];
export function splashName(screen: [number, number, number]): string;
export function withAppHead(html: string, path: string): string;
export function appHeadPlugin(): {
    name: string;
    transformIndexHtml: {
        order: "post";
        handler(html: string, context: { path: string }): string;
    };
};
