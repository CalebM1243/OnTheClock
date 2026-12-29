/** The page before a league's draft, fetched only for a league that hasn't drafted: the
 * weekly pages keep their weight all season (`npm run check:weight`). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { BeforeDraftProps } from "./BeforeDraft";
import { Loading } from "./Loading";

type Page = typeof import("./BeforeDraft");

export function BeforeDraftLater(props: BeforeDraftProps): JSX.Element {
  const [code, setCode] = useState<Page | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    import("./BeforeDraft").then(
      (page) => live && setCode(page),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, []);
  if (failed)
    return (
      <p class="otd-problem" role="alert">
        Couldn't load this page. Reload and try again.
      </p>
    );
  if (code === null) return <Loading>Reading your draft…</Loading>;
  const Page = props.tab === "week" ? code.BeforeDraft : code.BeforeDraftTab;
  return <Page {...props} />;
}
