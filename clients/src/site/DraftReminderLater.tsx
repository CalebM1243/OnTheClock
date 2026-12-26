/** The reminder switch in the to-do list, loaded when the list is opened. */
import type { ComponentType, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { DraftReminderProps } from "./DraftReminder";

export function DraftReminderLater(props: DraftReminderProps): JSX.Element | null {
  const [Reminder, setReminder] = useState<ComponentType<DraftReminderProps> | null>(null);
  useEffect(() => {
    void import("./DraftReminder").then(
      (found) => setReminder(() => found.DraftReminder),
      () => undefined, // a script that can't load: the list works without the switch
    );
  }, []);
  return Reminder === null ? null : <Reminder {...props} />;
}
