/**
 * A page or a part of it that breaks says so, offers Reload and tells the owner (#1345),
 * instead of showing old content as if it were current, or nothing.
 */
import type { ComponentChild, ComponentChildren, JSX, VNode } from "preact";

import { reportCrash, setOutbox, watchStrays } from "../core/reports";
import { webOutbox } from "../core/web-outbox";
import { Boundary } from "../ui/Boundary";
import { Mark, ALERT } from "./Problem";
import { render } from "./mount";
import { fromForPath, problemPath } from "./problem-path";
import type { ProblemFrom } from "./problem-from";

/** "Lineup stopped working": the part is named, so nobody has to guess which. */
export const brokenTitle = (what: string): string => `${what} stopped working`;
const WHOLE = "This page";
export const BROKEN_WORDS = "Reload the page. If it happens again, tell us.";

function Broken(props: {
  readonly what: string;
  readonly from: ProblemFrom;
  readonly reload: () => void;
}): JSX.Element {
  return (
    <div class="ots-problem ots-broken" role="alert">
      <Mark d={ALERT} size={40} />
      <h2 class="ots-problem-title">{brokenTitle(props.what)}</h2>
      <p>{BROKEN_WORDS}</p>
      <button type="button" class="ot-btn" data-kind="primary" onClick={props.reload}>
        Reload
      </button>
      <a href={problemPath(props.from)}>Report a problem</a>
    </div>
  );
}

/** If the block itself can't be drawn: plain words and a link, which draws nothing that
 * could fail again. */
const PLAIN = (): JSX.Element => (
  <p role="alert">
    {brokenTitle(WHOLE)}. <a href="">Reload the page</a>
  </p>
);

export function Guard(props: {
  readonly children?: ComponentChildren;
  /** The part's name as the person knows it ("Lineup"); left out, "This page". */
  readonly what?: string;
  /** The name reported; left out, the page's folder. */
  readonly from?: ProblemFrom | undefined;
  /** For tests: what Reload does. */
  readonly reload?: (() => void) | undefined;
}): JSX.Element {
  const from = (): ProblemFrom => props.from ?? (fromForPath(location.pathname) as ProblemFrom);
  const reload = props.reload ?? (() => location.reload());
  return (
    <Boundary
      onError={(error) => reportCrash(error, from())}
      fallback={() => (
        <Boundary fallback={PLAIN}>
          <Broken what={props.what ?? WHOLE} from={from()} reload={reload} />
        </Boundary>
      )}
    >
      {props.children}
    </Boundary>
  );
}

let stopWatching: (() => void) | undefined;

/** A page's app with the guard around it, once faults are being told to the owner. */
export function guarded(page: ComponentChild): VNode {
  setOutbox(webOutbox());
  // The front page gives way to the app in the same window: listen once.
  stopWatching?.();
  stopWatching = watchStrays(window);
  return <Guard>{page}</Guard>;
}

/** Draw a page's app with the guard around it. */
export function mountPage(page: ComponentChild, host: HTMLElement): void {
  render(guarded(page), host);
}
