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

type Props = Parameters<typeof GetReadyLineLater>[0];

const parts = () =>
  Promise.all([
    import("./GetReady"),
    import("./league-setup"),
    import("./ready"),
    import("./summer-wait"),
  ]);
type Parts = Awaited<ReturnType<typeof parts>>;

let here: Parts | null = null;

/** Fetches the line's code while the page is still reading, so the line comes with the form
 * and doesn't push it down after. */
export function readyLineSoon(): void {
  parts().then(
    (got) => (here = got),
    () => undefined, // asked again by the line itself
  );
}

function lineOf([page, setup, ready, summer]: Parts, props: Props, readings?: Readings) {
  const league = setup.loadSetup(props.storage);
  if (summer.waitsForSummer(league, props.storage)) {
    return <p class="ots-ready-line">{summer.OPENS_IN_SUMMER}</p>;
  }
  return (
    <page.GetReadyLine
      setup={league}
      ready={ready.loadReady(props.storage)}
      readings={readings}
      {...(props.name === undefined ? {} : { name: props.name })}
    />
  );
}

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
  const [line, setLine] = useState<JSX.Element | null>(() =>
    here === null ? null : lineOf(here, props),
  );
  const back = useComeBack();
  useEffect(() => {
    let live = true;
    const draw = (readings?: Readings): void =>
      void parts().then(
        (got) => live && setLine(lineOf(got, props, readings)),
        () => undefined,
      ); // a chunk that can't load: no line, the page works without it
    const asked = token === null ? undefined : load?.(token);
    // Not held back for the server's answer, which only changes its words.
    if (asked === undefined || line === null) draw();
    void asked?.then(draw, () => undefined); // no answer: the line drawn above stays
    return () => {
      live = false;
    };
  }, [props.storage, props.name, load, token, back]);
  return line;
}
