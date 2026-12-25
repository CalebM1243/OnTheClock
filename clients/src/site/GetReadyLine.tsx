/**
 * The Draft page's one line, "Get ready: 2 things left". The code that works it out (the
 * league setup, the dates) loads after the page is up, so the page the person lands on
 * is no heavier for it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { useComeBack } from "./come-back";

export function GetReadyLineLater(props: {
  readonly storage: TextStore;
  /** The league's name, said when there are several. */
  readonly name?: string;
}): JSX.Element | null {
  const [line, setLine] = useState<JSX.Element | null>(null);
  const back = useComeBack();
  useEffect(() => {
    let live = true;
    void Promise.all([import("./GetReady"), import("./league-setup"), import("./ready")]).then(
      ([page, setup, ready]) => {
        if (!live) return;
        setLine(
          <page.GetReadyLine
            setup={setup.loadSetup(props.storage)}
            ready={ready.loadReady(props.storage)}
            {...(props.name === undefined ? {} : { name: props.name })}
          />,
        );
      },
      () => undefined,
    ); // a chunk that can't load: no line, the page works without it
    return () => {
      live = false;
    };
  }, [props.storage, props.name, back]);
  return line;
}
