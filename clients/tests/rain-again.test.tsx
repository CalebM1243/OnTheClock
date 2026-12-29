/** The Lineup tab asks once more for a rain forecast that was still being read. The answer
 * can redraw the page before the ask itself comes back; it still counts (issue #1095). */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { useState } from "preact/hooks";
import { afterEach, describe, expect, it } from "vitest";

import type { Asked, LiveRead } from "../src/league/keep-current";
import { useRainAgain } from "../src/league/Lineup";
import type { LoadedLineup } from "../src/league/lineup-load";

afterEach(cleanup);

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const pendingAnswer = () =>
  ({ kind: "ok", lineup: { rainPending: true } }) as unknown as LoadedLineup;

/** A stand-in for the page's read. `gap`: how long after the new answer is on screen the
 * ask itself comes back. `skips`: how many asks find another read under way. */
function Probe(props: { readonly gap: number; readonly counts: { asks: number; skips: number } }) {
  const [loaded, setLoaded] = useState(pendingAnswer);
  const ask = async (): Promise<Asked> => {
    props.counts.asks += 1;
    if (props.counts.skips > 0) {
      props.counts.skips -= 1;
      return "skipped";
    }
    await wait(5);
    // A new answer, still pending: the page is redrawn and the hook's effect runs again.
    setLoaded(pendingAnswer());
    await wait(props.gap);
    return "done";
  };
  const read = { loaded, ask } as unknown as LiveRead<LoadedLineup>;
  return <p>{useRainAgain(read, 30) ? "asked" : "waiting"}</p>;
}

describe("asking once more for the rain forecast", () => {
  it("counts the ask when its answer redrew the page first", async () => {
    const counts = { asks: 0, skips: 0 };
    // The redraw and its effects are done well inside 20 ms; the old code then started a
    // new timer, threw the ask's result away and asked again.
    render(<Probe gap={20} counts={counts} />);
    await waitFor(() => expect(screen.getByText("asked")).toBeTruthy());
    await wait(150);
    expect(counts.asks).toBe(1);
  });

  it("counts it when the ask comes back at once", async () => {
    const counts = { asks: 0, skips: 0 };
    render(<Probe gap={0} counts={counts} />);
    await waitFor(() => expect(screen.getByText("asked")).toBeTruthy());
    await wait(100);
    expect(counts.asks).toBe(1);
  });

  it("tries again after a skipped ask, and counts that one", async () => {
    // Skipped: another read was under way. Its answer redraws the page, as here.
    const counts = { asks: 0, skips: 1 };
    const { rerender } = render(<Probe gap={0} counts={counts} />);
    await waitFor(() => expect(counts.asks).toBe(1));
    expect(screen.getByText("waiting")).toBeTruthy();
    rerender(<Probe gap={0} counts={counts} />);
    await waitFor(() => expect(screen.getByText("asked")).toBeTruthy());
    await wait(100);
    expect(counts.asks).toBe(2);
  });
});
