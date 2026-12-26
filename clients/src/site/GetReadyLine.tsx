/**
 * The Draft page's one line, "Get ready: 2 things left". The code that works it out (the
 * league setup, the dates) loads after the page is up, so the page the person lands on
 * is no heavier for it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { useComeBack } from "./come-back";
import type { Readings } from "./draft-reading";

export function GetReadyLineLater(props: {
  readonly storage: TextStore;
  /** The league's name, said when there are several. */
  readonly name?: string;
  /** Asks the server when draft rooms were last read, with this way in; without both,
   * that item is left out. */
  readonly load?: ((token: string) => Promise<Readings | undefined>) | undefined;
  /** The key to ask with ("" for a sign-in), or null while there is no way in. */
  readonly token?: string | null;
}): JSX.Element | null {
  const { load, token = null } = props;
  const [line, setLine] = useState<JSX.Element | null>(null);
  const back = useComeBack();
  useEffect(() => {
    let live = true;
    void Promise.all([
      import("./GetReady"),
      import("./league-setup"),
      import("./ready"),
      token === null ? undefined : load?.(token),
    ]).then(
      ([page, setup, ready, readings]) => {
        if (!live) return;
        setLine(
          <page.GetReadyLine
            setup={setup.loadSetup(props.storage)}
            ready={ready.loadReady(props.storage)}
            readings={readings}
            {...(props.name === undefined ? {} : { name: props.name })}
          />,
        );
      },
      () => undefined,
    ); // a chunk that can't load: no line, the page works without it
    return () => {
      live = false;
    };
  }, [props.storage, props.name, load, token, back]);
  return line;
}
