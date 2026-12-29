/** The try page's draft carried to the Practice page across a sign-in
 * (`/app/practice/?try=<pack>.<path>`). Small on its own: every sign-in link reads it. */
export interface TryPlace {
  readonly pack: string;
  readonly path: string;
}

const TRY = /^[0-9a-f]{16}\.[0-3]{4}$/;

export function tryPlace(search: string): TryPlace | null {
  const found = new URLSearchParams(search).get("try") ?? "";
  if (!TRY.test(found)) return null;
  const [pack, path] = found.split(".") as [string, string];
  return { pack, path };
}

export function practiceAfterTry(place: TryPlace): string {
  return `/app/practice/?try=${place.pack}.${place.path}`;
}
