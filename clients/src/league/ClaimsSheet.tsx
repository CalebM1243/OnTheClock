/**
 * "My claims" (issue #3123): the waiver-night list in order, what could come of it, and the
 * steps to type into ESPN or Sleeper. It never makes a claim.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { PlayerOwner, WaiverAdvice } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { showDialog, useOverPage, useSlide } from "../site/over-page";
import type { OwnersOf } from "../site/owners";
import { Picker, type Finder } from "../tradecheck/Picker";
import { ClaimRow } from "./ClaimRow";
import {
  couldHappen,
  faults,
  MOST_LINES,
  results,
  stepWords,
  type ClaimFacts,
} from "./claims-model";
import { lineFor } from "./claims-start";
import { useClaims, useOwners } from "./claims-state";
import { CLAIMS_CSS } from "./claims-sheet.styles";
import { CopyText } from "./CopyText";
import { HAND_CSS } from "./hand-off.styles";
import { LEAGUE_SHEET_CSS } from "./league-sheet.styles";
import type { Whose } from "./marked-done";
import { siteName } from "./platform-link";
import { browserTabHistory, type TabHistory } from "./tab-history";

export interface ClaimsSheetProps {
  readonly whose: Whose;
  readonly advice: WaiverAdvice;
  /** Who has whom; `null` to say nothing of it. */
  readonly owners: OwnersOf | null;
  readonly finder: Finder;
  /** Players the roster holds, injured reserve aside; `null` where unknown. */
  readonly spots: number | null;
  readonly minBid: number;
  /** The page's own "read at" line for a league that may be old. */
  readonly readLine?: string | undefined;
  readonly tabHistory?: TabHistory | undefined;
  readonly onClose: () => void;
}

type Claims = ReturnType<typeof useClaims>;

function factsOf(props: ClaimsSheetProps): ClaimFacts {
  const { advice, spots, minBid } = props;
  const roster = new Set(advice.roster.map((p) => p.playerId));
  return { budgetLeft: advice.budgetLeft, roster, spots, minBid };
}

function Outlook(props: ClaimsSheetProps & { readonly claims: Claims }): JSX.Element {
  const could = couldHappen(props.claims.lines, factsOf(props));
  const { budgetLeft, claimPlace } = props.advice;
  return (
    <p class="otl-claim-could" role="status">
      {budgetLeft !== null && `Most you could spend: $${could.spend} of $${budgetLeft}. `}
      {budgetLeft === null && claimPlace !== undefined && `Your place in line: ${claimPlace}. `}
      Most players you could add: {could.adds}.
      {could.size !== null && ` Roster after that: ${could.size} of ${props.spots}.`}
    </p>
  );
}

function Lines(
  props: ClaimsSheetProps & {
    readonly claims: Claims;
    readonly owned: ReadonlyMap<string, PlayerOwner>;
  },
): JSX.Element {
  const { claims, advice } = props;
  const facts = factsOf(props);
  const wrong = faults(claims.lines, facts);
  const out = results(claims.lines, facts.roster, advice.claims?.claims.map(claimed) ?? null);
  return (
    <ol class="otl-claims">
      {claims.lines.map((line, at) => (
        <ClaimRow
          key={line.id}
          line={line}
          at={at}
          lines={claims.lines}
          roster={advice.roster}
          faults={wrong.get(line.id) ?? []}
          owner={props.owned.get(line.id)?.status}
          result={out.get(line.id) ?? null}
          site={siteName(props.whose.platform)}
          move={claims.move}
          change={claims.change}
          remove={claims.remove}
        />
      ))}
    </ol>
  );
}

const claimed = (c: { readonly player: { readonly playerId: string }; readonly won: boolean }) => ({
  playerId: c.player.playerId,
  won: c.won,
});

function Steps(props: { readonly claims: Claims; readonly site: string }): JSX.Element {
  const { lines, typed, tick } = props.claims;
  const words = lines.map((l) => stepWords(l, lines));
  return (
    <section aria-labelledby="otl-claims-steps">
      <h3 id="otl-claims-steps">Type them into {props.site}, in this order</h3>
      <ol class="otl-claim-steps">
        {lines.map((line, i) => (
          <li key={line.id}>
            <label>
              <input
                type="checkbox"
                checked={typed.includes(line.id)}
                onChange={() => tick(line.id)}
              />
              <span>{words[i]}</span>
            </label>
          </li>
        ))}
      </ol>
      <p class="otl-note">
        Check the order on {props.site}: two claims with the same drop, and your place after a win,
        may not go as you expect.
      </p>
      <CopyText
        label="Copy as text"
        name="Your claims, ready to copy"
        text={words.map((w, i) => `${i + 1}. ${w}`).join("\n")}
      />
    </section>
  );
}

function Body(props: ClaimsSheetProps): JSX.Element {
  const claims = useClaims(props.whose, props.advice);
  const owned = useOwners(props.owners, claims.lines);
  const facts = factsOf(props);
  const out = results(claims.lines, facts.roster, props.advice.claims?.claims.map(claimed) ?? null);
  const money = props.advice.budgetLeft !== null;
  return (
    <div class="otl-sheet-body">
      {props.readLine !== undefined && <p class="otl-note">{props.readLine}</p>}
      {claims.lines.length === 0 && <p>No claims yet. Add a player to start your list.</p>}
      <Lines {...props} claims={claims} owned={owned} />
      {claims.untied.length > 0 && (
        <p class="otl-note" role="status">
          No longer tied: {claims.untied.join(", ")}.
        </p>
      )}
      {claims.lines.length < MOST_LINES && (
        <Picker
          finder={props.finder}
          title="Add a player"
          label="Find a player"
          picked={[]}
          most={1}
          onChange={([p]) => {
            if (p !== undefined) claims.add(lineFor(p, money ? props.minBid : null));
          }}
        />
      )}
      {claims.lines.length > 0 && (
        <>
          <Outlook {...props} claims={claims} />
          <Steps claims={claims} site={siteName(props.whose.platform)} />
          <button type="button" class="ot-btn" data-kind="quiet" onClick={claims.clear}>
            {[...out.values()].some((r) => r !== null)
              ? "Waivers ran: clear the list"
              : "Clear the list"}
          </button>
        </>
      )}
    </div>
  );
}

export function ClaimsSheet(props: ClaimsSheetProps): JSX.Element {
  const [history] = useState(() => props.tabHistory ?? browserTabHistory(window));
  const { box, close } = useOverPage({
    tabHistory: history,
    from: document.activeElement as HTMLElement | null,
    onClose: props.onClose,
    show: (dialog) => {
      showDialog(dialog);
      dialog?.focus({ preventScroll: true });
    },
  });
  const slide = useSlide(box, () => close());
  return (
    <dialog
      ref={box}
      class="ots-card otl-sheet otl-hand"
      tabIndex={-1}
      aria-labelledby="otl-claims-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === box.current) close();
      }}
    >
      <style>{LEAGUE_SHEET_CSS + HAND_CSS + CLAIMS_CSS}</style>
      <div class="otl-sheet-head" {...slide}>
        <span class="otl-sheet-grab" aria-hidden="true" />
        <h2 id="otl-claims-title">My claims</h2>
        <button type="button" class="otl-sheet-close" aria-label="Close" onClick={() => close()}>
          <Icon name="x" />
        </button>
      </div>
      <Body {...props} />
    </dialog>
  );
}
