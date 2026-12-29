// row-taps.e2e.mjs on a phone (that file has the laptop): see its head.
process.env.OTC_TAPS_ON = "phone";
await import("./row-taps.e2e.mjs");
