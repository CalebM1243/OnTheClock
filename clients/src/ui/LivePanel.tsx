/** The panel wired to a store: it follows the store's state and ticks once a second
 * while it is shown, so the clock estimate moves. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DraftStore } from "../core/state";
import { buildView } from "../core/view";
import { Panel, Pill, type SayPresence, type TabId } from "./Panel";

export interface LivePanelProps {
  readonly store: DraftStore;
  readonly slot: number | null;
  readonly collapsed?: boolean;
  readonly onChooseSlot: (slot: number) => void;
  readonly onSayPresence?: SayPresence;
  readonly onRetry: () => void;
  readonly onCopyDiagnostics?: () => Promise<boolean>;
  readonly onCollapse?: (collapsed: boolean) => void;
  readonly onOpenSettings?: () => void;
  readonly initialTab?: TabId;
  /** The keeper page's address, for the hint before a keeper league's draft. */
  readonly keepersPage?: string;
  /** For tests and still pictures: the time to show instead of the real one. */
  readonly now?: () => number;
}

export function LivePanel(props: LivePanelProps): JSX.Element {
  const { store } = props;
  const now = props.now ?? Date.now;
  const [state, setState] = useState(store.state);
  const [time, setTime] = useState(now());
  useEffect(() => {
    setState(store.state);
    return store.subscribe(setState);
  }, [store]);
  useEffect(() => {
    const timer = setInterval(() => setTime(now()), 1000);
    return () => clearInterval(timer);
  }, [now]);
  const view = buildView(state, props.slot, time);
  const onCollapse = props.onCollapse;
  if (props.collapsed && onCollapse) {
    return <Pill view={view} onExpand={() => onCollapse(false)} />;
  }
  return (
    <Panel
      view={view}
      onChooseSlot={props.onChooseSlot}
      onRetry={props.onRetry}
      {...(props.onCopyDiagnostics ? { onCopyDiagnostics: props.onCopyDiagnostics } : {})}
      {...(props.onSayPresence ? { onSayPresence: props.onSayPresence } : {})}
      {...(onCollapse ? { onCollapse: () => onCollapse(true) } : {})}
      {...(props.onOpenSettings ? { onOpenSettings: props.onOpenSettings } : {})}
      {...(props.initialTab ? { initialTab: props.initialTab } : {})}
      {...(props.keepersPage ? { keepersPage: props.keepersPage } : {})}
    />
  );
}
