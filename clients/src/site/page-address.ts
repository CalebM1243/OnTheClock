/** A page's address by its folder under /app/ ("" for the front page). */
export const addressOf = (folder: string): string => (folder === "" ? "/app/" : `/app/${folder}/`);
