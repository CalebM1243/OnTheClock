/** Whether a value is an object with each of these fields (a kept answer may be an older
 * version's). */
export const has = (value: unknown, fields: readonly string[]): boolean =>
  typeof value === "object" && value !== null && fields.every((field) => field in value);
