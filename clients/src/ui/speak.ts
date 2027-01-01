/** The browser's own voice, for the draft TV and for "you're on the clock". */

export const canSpeak = (): boolean =>
  typeof window.speechSynthesis?.speak === "function" &&
  typeof window.SpeechSynthesisUtterance === "function";

/** The newest words only: what was being said is cut off. */
export function speak(words: string): void {
  if (!canSpeak()) return;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(new SpeechSynthesisUtterance(words));
}

/** Stop what is being said. */
export function hush(): void {
  if (canSpeak()) window.speechSynthesis.cancel();
}
