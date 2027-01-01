// a11y.e2e.mjs with a light device (that file has the dark one): see its foot.
process.env.OTC_COLOR_SCHEME = "light";
await import("./a11y.e2e.mjs");
