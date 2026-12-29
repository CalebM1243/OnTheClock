/**
 * Draw your league's draft order (issue #2068), at /app/draft-order/. It works without an
 * account and asks the server for nothing unless the person fills in from their league.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";
import { HOST_DRAFT } from "../site/links-to";
import { draw, labelled, secureSource, type Source } from "./draw";
import type { Door } from "../site/FillFromLeague";
import { Entry, named } from "./Entry";
import { countDraw, loadKept, saveKept, type Kept } from "./keep";
import { Reveal } from "./Reveal";
import { COMMISSIONER } from "./words";

export interface OrderAppProps extends Door {
  /** The numbers drawn from (tests fix them). */
  readonly source?: Source;
  readonly now?: () => number;
}

/** Draws the whole order now; the show only uncovers it. */
function drawOrder(props: OrderAppProps, kept: Kept): Kept {
  const teams = named(kept.teams);
  const labels = labelled(teams.map((team) => team.name));
  const balls = teams.map((team) => (kept.weighted ? team.balls : 1));
  const order = draw(balls, props.source ?? secureSource);
  return {
    ...kept,
    drawn: {
      names: order.map((i) => labels[i] ?? ""),
      balls: kept.weighted ? order.map((i) => balls[i] ?? 0) : null,
      at: (props.now ?? Date.now)(),
      count: countDraw(
        props.storage,
        teams.map((team) => team.name),
      ),
      shown: 0,
    },
  };
}

export function OrderApp(props: OrderAppProps): JSX.Element {
  const [kept, setKept] = useState(() => loadKept(props.storage));
  const keep = (next: Kept): void => {
    saveKept(props.storage, next);
    setKept(next);
  };
  const { drawn } = kept;
  return (
    <div class="ots-frame">
      <PageHeader
        page="draft-order"
        heading="Draft order"
        line="Draw your league's order in front of everyone."
      />
      <div class={drawn === null ? "ots-page oto-page oto-entry" : "ots-page oto-page"}>
        {drawn === null ? (
          <Entry
            {...props}
            kept={kept}
            onChange={keep}
            onDraw={() => keep(drawOrder(props, kept))}
          />
        ) : (
          <Reveal
            drawn={drawn}
            onShow={(shown) => keep({ ...kept, drawn: { ...drawn, shown } })}
            onAgain={() => keep(drawOrder(props, kept))}
            onChange={() => keep({ ...kept, drawn: null })}
          />
        )}
        <p class="oto-note">{COMMISSIONER}</p>
        <p class="oto-note">
          <a class="ots-asked" href={HOST_DRAFT}>
            Run the draft here
          </a>
        </p>
      </div>
      <SiteFooter />
    </div>
  );
}
