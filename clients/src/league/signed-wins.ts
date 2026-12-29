/** "+1.2" / "-0.8" / "0.0": a signed one-decimal number. */
export function signed(value: number): string {
  const rounded = value.toFixed(1);
  return value > 0 && rounded !== "0.0" ? `+${rounded}` : rounded === "-0.0" ? "0.0" : rounded;
}
