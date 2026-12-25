/** The form "Change" opens in the league row (LeagueForm.tsx), fetched a moment after the page
 * is up, or at once when it is opened: every draft prep page has the row, few visits need it. */
import { useEffect, useState } from "preact/hooks";

type Form = typeof import("./LeagueForm").LeagueForm;

let form: Form | null = null;

export const FETCH_AFTER_MS = 1500;

export async function loadLeagueForm(): Promise<Form> {
  form ??= (await import("./LeagueForm")).LeagueForm;
  return form;
}

/** The form once it is here. `lost`: it was wanted and didn't arrive. */
export function useLeagueForm(wanted: boolean): {
  readonly form: Form | null;
  readonly lost: boolean;
  readonly again: () => void;
} {
  const [, arrived] = useState(form !== null);
  const [lost, setLost] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (form !== null) {
      arrived(true);
      return undefined;
    }
    let live = true;
    setLost(false);
    const get = (): void =>
      void loadLeagueForm().then(
        () => live && arrived(true),
        () => live && setLost(wanted),
      );
    const timer = setTimeout(get, wanted ? 0 : FETCH_AFTER_MS);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [wanted, attempt]);
  return { form, lost, again: () => setAttempt((n) => n + 1) };
}
