/** How an ESPN league gets here, in the same words and order before signing in (the page
 * /app/extension/) and after (league/EspnSteps.tsx). */
export const NEEDS_COMPUTER = {
  first: "ESPN needs a computer, once.",
  then: "After that your league is on this phone too.",
} as const;

export const SEND_LINK = "Send the link to my computer";

export const ESPN_STEPS = {
  get: { title: "Get the Chrome extension", text: "It takes about two minutes, once." },
  signIn: { title: "Sign in to it", text: "With the same Google account as here." },
  open: {
    title: "Open your league on ESPN",
    text: "Your team or the league home. A few seconds later it is here too.",
  },
} as const;
