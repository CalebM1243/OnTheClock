export function buildIdPlugin(root: string): {
    name: string;
    generateBundle(this: {
        emitFile(file: { type: "asset"; fileName: string; source: string }): void;
    }): void;
};
