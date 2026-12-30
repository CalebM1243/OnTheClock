import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

/** The box for a look at one's own league without an account (issue #3217), fetched only
 * where it is drawn. */
export function LookLater(): JSX.Element | null {
  const [part, setPart] = useState<typeof import("../site/LookFirst") | null>(null);
  useEffect(() => {
    void import("../site/LookFirst").then(setPart, () => undefined);
  }, []);
  if (part === null) return null;
  return (
    <>
      <style>{part.LOOK_CSS}</style>
      <part.LookFirst />
    </>
  );
}
