/**
 * The live panel on the practice page, loaded after the page is up: it is a third of the
 * page's code and shows only once a draft has started. It is asked for as soon as the form is
 * on screen, so by the time someone presses Start it is there.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Loading } from "../league/Loading";
import type { LivePanel as LivePanelType } from "../ui/LivePanel";

type Props = Parameters<typeof LivePanelType>[0];
type Panel = typeof LivePanelType;

let panel: Panel | null = null;
let loading: Promise<Panel> | null = null;

/** Asks for the panel's code once; a lost one is asked for again the next time. */
export function loadPanel(): Promise<Panel> {
  loading ??= import("../ui/LivePanel").then(
    (module) => (panel = module.LivePanel),
    (error: unknown) => {
      loading = null;
      throw error;
    },
  );
  return loading;
}

export function PanelLater(props: Props): JSX.Element {
  const [, arrived] = useState(panel !== null);
  const [lost, setLost] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (panel !== null) return undefined;
    let live = true;
    setLost(false);
    loadPanel().then(
      () => live && arrived(true),
      () => live && setLost(true),
    );
    return () => {
      live = false;
    };
  }, [attempt]);
  if (panel !== null) {
    const Live = panel;
    return <Live {...props} />;
  }
  if (!lost) return <Loading shape="rows">Opening the draft panel…</Loading>;
  return (
    <div class="ots-status">
      <p class="otd-problem" role="alert">
        The draft panel didn't load. Your draft is safe: check your internet, then try again.
      </p>
      <button type="button" class="ot-btn" onClick={() => setAttempt((n) => n + 1)}>
        Try again
      </button>
    </div>
  );
}
