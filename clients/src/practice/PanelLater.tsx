/**
 * The started draft on the practice page (board and live panel), loaded after the page is up:
 * it is much of the page's code and shows only once a draft has started. It is asked for as soon as the form is
 * on screen, so by the time someone presses Start it is there.
 */
import { AgainButton } from "../site/AgainButton";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Loading } from "../league/Loading";

type Panel = typeof import("./Advice").ActiveDraft;

let panel: Panel | null = null;
let loading: Promise<Panel> | null = null;

/** Asks for the panel's code once; a lost one is asked for again the next time. */
export function loadPanel(): Promise<Panel> {
  loading ??= import("./Advice").then(
    (module) => {
      const styles = document.querySelector("style[data-panel]");
      if (styles !== null) styles.textContent = module.PANEL_CSS;
      return (panel = module.ActiveDraft);
    },
    (error: unknown) => {
      loading = null;
      throw error;
    },
  );
  return loading;
}

export function DraftLater(props: Parameters<Panel>[0]): JSX.Element {
  const [, arrived] = useState(panel !== null);
  const [lost, setLost] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    // It can arrive after the loading line is drawn and before this runs: draw again, for
    // nothing else may.
    if (panel !== null) {
      arrived(true);
      return undefined;
    }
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
  if (!lost) return <Loading shape="rows">Opening your draft…</Loading>;
  return (
    <div class="ots-status">
      <p class="otd-problem" role="alert">
        The draft didn't load. Your draft is safe: check your internet, then try again.
      </p>
      <AgainButton what="draft" onClick={() => setAttempt((n) => n + 1)} />
    </div>
  );
}
