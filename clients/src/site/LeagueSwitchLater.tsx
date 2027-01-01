/** The league switch, in a script of its own: the pages' first download stays as it was. */
import type { ComponentType, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PartProps } from "./LeagueBar";

export function LeagueSwitchLater(props: PartProps): JSX.Element | null {
  const [Switch, setSwitch] = useState<ComponentType<PartProps> | null>(null);
  useEffect(() => {
    void import("./LeagueSwitch").then(
      (found) => setSwitch(() => found.LeagueSwitch),
      () => undefined, // a chunk that can't load: Change still picks a league
    );
  }, []);
  return Switch === null ? null : <Switch {...props} />;
}
