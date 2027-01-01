/** The page's side of a `saveTag`: each save gets its number, and its answer back. */
import { TAGS_TIMEOUT_MS } from "../core/tags";

export class Saves {
  private asked = 0;
  private readonly waiting = new Map<number, (ok: boolean) => void>();

  /** `send` says false when there is nobody to ask. No answer in time is a failed save:
   * the star goes back, and the person can press it again. */
  ask(send: (ask: number) => boolean): Promise<boolean> {
    const ask = ++this.asked;
    return new Promise((resolve) => {
      const timer = setTimeout(() => this.answer(ask, false), TAGS_TIMEOUT_MS + 1000);
      this.waiting.set(ask, (ok) => {
        clearTimeout(timer);
        resolve(ok);
      });
      if (!send(ask)) this.answer(ask, false);
    });
  }

  answer(ask: number, ok: boolean): void {
    const resolve = this.waiting.get(ask);
    this.waiting.delete(ask);
    resolve?.(ok);
  }

  /** The worker went away: every save still waiting has failed. */
  lost(): void {
    for (const ask of [...this.waiting.keys()]) this.answer(ask, false);
  }
}
