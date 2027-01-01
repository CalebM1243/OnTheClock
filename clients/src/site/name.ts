/** The product's name as people read it, and the one pattern for tab titles. */
export const PRODUCT_NAME = "Handcuff";

/** A tab title: the page first, then the product ("Prep board · Handcuff"). A page
 * inside another names both, inner first ("Lineup · League · Handcuff"). */
export function pageTitle(...names: readonly string[]): string {
  return [...names, PRODUCT_NAME].join(" · ");
}
