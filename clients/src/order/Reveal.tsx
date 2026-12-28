/** The show: the order is already decided; it is shown from the last pick up to the first. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { CopyText } from "../league/CopyText";
import type { Drawn } from "./keep";
import { ballsText, drawnAt, kindOf, orderText, timesDrawn } from "./words";

export const STEP_MS = 2000;

/** The sheet with the picture is fetched when it is first asked for. */
function Share(props: { readonly drawn: Drawn }): JSX.Element {
  const [Sheet, setSheet] = useState<(() => JSX.Element) | null>(null);
  const [failed, setFailed] = useState(false);
  const open = (): void => {
    setFailed(false);
    void Promise.all([import("../share/ShareSheet"), import("./card")]).then(
      ([{ ShareSheet }, { orderCard }]) => {
        const card = orderCard(props.drawn);
        setSheet(() => () => <ShareSheet card={card} onClose={() => setSheet(null)} />);
      },
      () => setFailed(true),
    );
  };
  return (
    <>
      <button type="button" class="ot-btn" onClick={open}>
        Share a picture
      </button>
      {failed && <p role="alert">The picture didn't load. Check your internet and try again.</p>}
      {Sheet !== null && <Sheet />}
    </>
  );
}

function Picks(props: { readonly drawn: Drawn }): JSX.Element {
  const { names, balls, shown } = props.drawn;
  return (
    <ol class="oto-order">
      {names.map((name, i) => {
        const open = i >= names.length - shown;
        const b = balls?.[i];
        return (
          <li key={i} data-open={open}>
            <b aria-hidden="true">{i + 1}</b>
            <span>{open ? name : <span class="ot-sr">Not shown yet</span>}</span>
            {open && b !== undefined && <small>{ballsText(b)}</small>}
          </li>
        );
      })}
    </ol>
  );
}

/** The show's own buttons. */
function Playing(props: {
  readonly auto: boolean;
  readonly onNext: () => void;
  readonly onAuto: () => void;
  readonly onAll: () => void;
}): JSX.Element {
  return (
    <div class="oto-buttons">
      <button type="button" class="ot-btn" data-kind="primary" onClick={props.onNext}>
        Next
      </button>
      <button type="button" class="ot-btn" onClick={props.onAuto}>
        {props.auto ? "Pause" : "Every 2 seconds"}
      </button>
      <button type="button" class="ot-btn" onClick={props.onAll}>
        Show all
      </button>
    </div>
  );
}

export function Reveal(props: {
  readonly drawn: Drawn;
  readonly onShow: (shown: number) => void;
  readonly onAgain: () => void;
  readonly onChange: () => void;
}): JSX.Element {
  const { drawn, onShow } = props;
  const { names, shown } = drawn;
  const done = shown >= names.length;
  const [auto, setAuto] = useState(false);
  // What a screen reader hears: only what was just shown, never on arriving.
  const [said, setSaid] = useState("");
  const next = (): void => {
    const place = names.length - shown;
    setSaid(`Pick ${place}: ${names[place - 1]}`);
    onShow(shown + 1);
  };
  const all = (): void => {
    setAuto(false);
    setSaid(
      names
        .slice(0, names.length - shown)
        .map((name, i) => `Pick ${i + 1}: ${name}`)
        .join(". "),
    );
    onShow(names.length);
  };
  useEffect(() => {
    if (!auto || done) return;
    const timer = setTimeout(next, STEP_MS);
    return () => clearTimeout(timer);
  }, [auto, shown, drawn.at]);
  const latest = shown === 0 ? null : names.length - shown + 1;
  return (
    <section class="ots-card oto-card" aria-labelledby="oto-result">
      <h2 id="oto-result">{done ? "Draft order" : "The draw"}</h2>
      {!done && (
        <div class="oto-latest" aria-hidden="true">
          <small>{latest === null ? "The order is drawn" : `Pick ${latest}`}</small>
          <strong>{latest === null ? "Last pick first" : names[latest - 1]}</strong>
        </div>
      )}
      <p class="ot-sr" role="status">
        {said}
      </p>
      {!done && <Playing auto={auto} onNext={next} onAuto={() => setAuto(!auto)} onAll={all} />}
      <Picks drawn={drawn} />
      <p class="oto-note">
        {`Drawn ${drawnAt(drawn.at)}. ${kindOf(drawn)}. `}
        <strong>{timesDrawn(drawn.count)}</strong>
        {" for these names in this browser."}
      </p>
      {done && (
        <div class="oto-buttons">
          <CopyText text={orderText(drawn)} label="Copy" name="The draft order" />
          <Share drawn={drawn} />
        </div>
      )}
      <div class="oto-buttons">
        <button
          type="button"
          class="ot-btn"
          data-kind="quiet"
          onClick={() => {
            setAuto(false);
            setSaid("");
            props.onAgain();
          }}
        >
          Draw again
        </button>
        <button type="button" class="ot-btn" data-kind="quiet" onClick={props.onChange}>
          Change teams
        </button>
      </div>
    </section>
  );
}
