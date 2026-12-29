/** The Prizes form's words and numbers, to and from what the server keeps (issue #2207). */
import type { PrizeSetup, PrizesOut } from "../core/api.gen";
import { KINDS, type Kind } from "./prizes-words";

export type Currency = NonNullable<PrizeSetup["currency"]>;
export const CURRENCIES: readonly Currency[] = ["$", "£", "€"];
export type Place = "champion" | "second" | "third";
export const PLACES: readonly Place[] = ["champion", "second", "third"];

export interface Form {
  /** As typed: empty is none. */
  readonly fee: string;
  readonly currency: Currency;
  readonly paid: ReadonlySet<number>;
  readonly amounts: Readonly<Partial<Record<Kind, string>>>;
  readonly playoffWeeks: boolean;
  readonly finish: Readonly<Partial<Record<Place, number>>>;
}

const EMPTY: PrizeSetup = {
  fee: 0,
  currency: "$",
  paid: [],
  prizes: [],
  playoffWeeks: false,
  finish: { champion: null, second: null, third: null },
};

export function formOf(prizes: PrizesOut): Form {
  const setup = prizes.setup ?? EMPTY;
  const amounts: Partial<Record<Kind, string>> = {};
  for (const prize of setup.prizes) amounts[prize.kind] = String(prize.amount);
  const finish: Partial<Record<Place, number>> = {};
  for (const place of PLACES) {
    const team = setup.finish[place];
    if (team !== null) finish[place] = team;
  }
  return {
    fee: setup.fee > 0 ? String(setup.fee) : "",
    currency: setup.currency,
    paid: new Set(setup.paid),
    amounts,
    playoffWeeks: setup.playoffWeeks,
    finish,
  };
}

/** A whole amount from what was typed: nothing and nonsense are 0. */
export function whole(typed: string): number {
  const amount = Math.floor(Number(typed));
  return Number.isFinite(amount) && amount > 0 ? Math.min(amount, 1_000_000) : 0;
}

export function setupOf(form: Form): PrizeSetup {
  return {
    fee: whole(form.fee),
    currency: form.currency,
    paid: [...form.paid].sort((a, b) => a - b),
    prizes: KINDS.flatMap((kind) => {
      const amount = whole(form.amounts[kind] ?? "");
      return amount > 0 ? [{ kind, amount }] : [];
    }),
    playoffWeeks: form.playoffWeeks,
    finish: {
      champion: form.finish.champion ?? null,
      second: form.finish.second ?? null,
      third: form.finish.third ?? null,
    },
  };
}
