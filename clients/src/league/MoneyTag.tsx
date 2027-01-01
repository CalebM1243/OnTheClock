/**
 * The money left to bid on the Waivers tab, or your place in the claim order where there
 * is no money. Tapping it opens every team's (WaiverMoney.tsx, loaded with `import()`).
 */
import type { ComponentChildren, FunctionComponent, JSX } from "preact";
import { createContext } from "preact";
import { useContext, useState } from "preact/hooks";

import type { WaiverAdvice } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { Tag } from "./PlayerRow";
import type { MoneyPlace, WaiverMoneyProps } from "./WaiverMoney";

const Open = createContext<((from: HTMLElement) => void) | null>(null);

/** Holds the sheet for the tags inside; `place` is null where there is nothing to ask. */
export function MoneySheet(props: {
  readonly place: MoneyPlace | null;
  readonly children: ComponentChildren;
}): JSX.Element {
  const { place, children } = props;
  const [Sheet, setSheet] = useState<FunctionComponent<WaiverMoneyProps> | null>(null);
  const [from, setFrom] = useState<HTMLElement | null>(null);
  const [failed, setFailed] = useState(false);
  const open = (opener: HTMLElement): void => {
    setFailed(false);
    void import("./WaiverMoney").then(
      (module) => {
        setSheet(() => module.WaiverMoneySheet);
        setFrom(opener);
      },
      () => setFailed(true),
    );
  };
  return (
    <Open.Provider value={place === null ? null : open}>
      {children}
      {failed && (
        <p class="otl-note" role="alert">
          That list didn't load. Check your internet, then tap again.
        </p>
      )}
      {Sheet !== null && from !== null && place !== null && (
        <Sheet {...place} from={from} onClose={() => setFrom(null)} />
      )}
    </Open.Provider>
  );
}

/** What the tag says: the money, else your claim place; neither in a free-for-all. */
function words(advice: WaiverAdvice): { short: string; full: string } | null {
  if (advice.budgetLeft !== null)
    return {
      short: `$${advice.budgetLeft} left to bid`,
      full: `Waiver money (FAAB) left: $${advice.budgetLeft}.`,
    };
  if (advice.claimPlace === undefined) return null;
  const said = `You claim ${ordinal(advice.claimPlace)}`;
  return { short: said, full: `${said} in the waiver order.` };
}

export function MoneyTag(props: { readonly advice: WaiverAdvice }): JSX.Element | null {
  const open = useContext(Open);
  const said = words(props.advice);
  if (said === null) return null;
  if (open === null) return <Tag {...said} />;
  return (
    <button
      type="button"
      class="otl-tag-tap otl-money-tag"
      aria-haspopup="dialog"
      onClick={(event) => open(event.currentTarget)}
    >
      <span class="otl-tag">
        {said.short}
        <span class="ot-sr">{said.full}</span>
      </span>
    </button>
  );
}
