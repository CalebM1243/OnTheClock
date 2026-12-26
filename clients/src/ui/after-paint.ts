/** Runs `next` once the browser has painted what was just drawn, so that a tap is answered
 * before slow work starts. Returns how to call it off. */
export function afterPaint(next: () => void): () => void {
  let soon: ReturnType<typeof setTimeout> | undefined;
  // A frame's callback comes before its paint; a timeout set in it comes after.
  const frame = requestAnimationFrame(() => {
    soon = setTimeout(next);
  });
  return () => {
    cancelAnimationFrame(frame);
    clearTimeout(soon);
  };
}
