// The other half of focus-sweep.e2e.mjs: the screens it leaves out, pressed the same way.
// Run after both builds, as that file.
process.env.OTC_SWEEP_HALF = "1";
await import("./focus-sweep.e2e.mjs");
