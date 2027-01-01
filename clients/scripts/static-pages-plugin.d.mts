export function withoutIndent(html: string): string;
export function staticPagesPlugin(): {
    name: string;
    transformIndexHtml: {
        order: "post";
        handler(html: string, context: { path: string }): string;
    };
};
