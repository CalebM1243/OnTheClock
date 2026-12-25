/** What to say when what was typed can't be a Sleeper username, or null when it can.
 * `where`: offer to say where the username is. */
export function usernameProblem(
  input: string,
): { readonly message: string; readonly where?: true } | null {
  const text = input.trim();
  if (/^[A-Za-z0-9_]{1,40}$/.test(text)) return null;
  if (text === "") return { message: "Enter your Sleeper username." };
  if (text.includes("@")) return { message: "That's an email, not a username." };
  if (/\s/.test(text))
    return {
      message: "Sleeper usernames have no spaces. Is that your team or league name?",
      where: true,
    };
  return { message: "Usernames have only letters, numbers and _.", where: true };
}
