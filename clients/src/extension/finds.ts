/** The page's side of a `find`: each question gets its number, and its answer back. */
import type { AuctionOption } from "../core/api.gen";
import { FIND_TIMEOUT_MS } from "../core/find-past";

type Rows = readonly AuctionOption[] | null;

export class Finds {
  private asked = 0;
  private readonly waiting = new Map<number, (rows: Rows) => void>();

  /** `send` says false when there is nobody to ask. */
  ask(send: (ask: number) => boolean): Promise<Rows> {
    const ask = ++this.asked;
    return new Promise((resolve) => {
      const timer = setTimeout(() => this.answer(ask, null), FIND_TIMEOUT_MS + 1000);
      this.waiting.set(ask, (rows) => {
        clearTimeout(timer);
        resolve(rows);
      });
      if (!send(ask)) this.answer(ask, null);
    });
  }

  answer(ask: number, rows: Rows): void {
    const resolve = this.waiting.get(ask);
    this.waiting.delete(ask);
    resolve?.(rows);
  }
}
