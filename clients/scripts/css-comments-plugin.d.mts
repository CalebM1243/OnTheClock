export function cssCommentsPlugin(): {
    name: string;
    enforce: "pre";
    transform(code: string, id: string): { code: string; map: null } | null;
};
