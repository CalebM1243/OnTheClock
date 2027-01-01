/** The colour a draft grade is shown in. */
export type GradeTone = "a" | "b" | "c" | "d";

export function gradeTone(grade: string): GradeTone {
  const letter = grade.charAt(0);
  if (letter === "A") return "a";
  if (letter === "B") return "b";
  if (letter === "C") return "c";
  return "d";
}
