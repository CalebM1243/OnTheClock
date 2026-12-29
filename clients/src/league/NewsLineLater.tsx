/** The news line (NewsLine.tsx); its script is fetched only once This week has its answers. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { NewsLineProps } from "./NewsLine";

type Code = typeof import("./NewsLine");

export function NewsLineLater(props: NewsLineProps & { readonly ready: boolean }) {
  const { ready } = props;
  const [code, setCode] = useState<Code | null>(null);
  useEffect(() => {
    if (!ready) return undefined;
    let live = true;
    // Without the script there is no line, and the page is as it was.
    import("./NewsLine").then(
      (page) => live && setCode(page),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [ready]);
  const line: JSX.Element | null = ready && code !== null ? <code.NewsLine {...props} /> : null;
  return line;
}
