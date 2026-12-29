/** A stand-in canvas for the share card tests: the test DOM draws nothing. Every letter is
 * as wide as a generous 0.55 of the font size, wider than Barlow Condensed is. */
import type { Ctx } from "../src/share/canvas";

export interface Drawn {
  readonly text: string;
  readonly left: number;
  readonly right: number;
  /** The baseline: texts at one height must not run into each other. */
  readonly base: number;
}

export function fakeContext(): { readonly context: Ctx; readonly drawn: Drawn[] } {
  const drawn: Drawn[] = [];
  const state = { font: "", textAlign: "left" };
  const width = (text: string): number =>
    Array.from(text).length * Number(/(\d+)px/.exec(state.font)?.[1] ?? 10) * 0.55;
  const context = new Proxy<Record<string, unknown>>(state, {
    get(target, key: string) {
      if (key in target) return target[key];
      if (key === "measureText") return (text: string) => ({ width: width(text) });
      if (key === "fillText") {
        return (text: string, x: number, y: number) => {
          const w = width(text);
          const back = state.textAlign === "right" ? w : state.textAlign === "center" ? w / 2 : 0;
          drawn.push({ text, left: x - back, right: x - back + w, base: y });
        };
      }
      // Gradients take their stops and show nothing.
      if (key.startsWith("create")) return () => ({ addColorStop: () => undefined });
      return () => undefined;
    },
  });
  return { context: context as unknown as Ctx, drawn };
}
