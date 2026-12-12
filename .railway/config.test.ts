// Checks .railway/railway.ts without Railway: it evaluates the file the way the CLI does
// (the default export, given a context) and checks the result against the repository.
// What it can't check, the live service, `railway config plan` checks before every
// deploy (deploy/railway-deploy.ps1).
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { createRailwayContext, type ServiceNode } from "railway/iac";

import program, {
  DATA_MOUNT_PATH,
  HEALTHCHECK_PATH,
  REGION,
  SERVICE_NAME,
  VOLUME_SIZE_MB,
  VOLUME_NAME,
  partial,
} from "./railway.ts";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path: string): string => readFileSync(join(ROOT, path), "utf8");

const definition = await program(
  createRailwayContext({ environment: "production" }),
  (name, rest) => ({ name, ...rest }),
);
const services = (definition.resources ?? []).flat();

function theService(): ServiceNode {
  const found = services.filter((resource) => resource.type === "service");
  assert.equal(found.length, 1, "exactly one service: the server");
  const [only] = found;
  assert.ok(only !== undefined && only.type === "service");
  return only;
}

test("one service, named as Railway shows it", () => {
  const server = theService();
  assert.equal(server.name, SERVICE_NAME);
  assert.equal(server.name, "OnTheClock");
});

test("a named partial, so nothing undeclared is planned for deletion", () => {
  assert.equal(partial, "OnTheClock");
  assert.deepEqual(
    services.map((resource) => `${resource.type}.${resource.name}`).sort(),
    ["service.OnTheClock", "volume.ontheclock-volume"],
  );
});

test("the accounts volume stays attached at /data, under its live name", () => {
  // Without the attachment the plan detaches the volume (seen on the live service).
  assert.equal(VOLUME_NAME, "ontheclock-volume");
  assert.equal(DATA_MOUNT_PATH, "/data");
  const attachment = theService().volumeAttachments?.[VOLUME_NAME];
  assert.ok(attachment, "the volume must be attached to the service");
  assert.equal(attachment.mountPath, "/data");
  assert.equal(attachment.volume, `volume.${VOLUME_NAME}`);
  const declared = services.find((resource) => resource.type === "volume");
  assert.ok(declared && declared.type === "volume");
  // Left out, the plan clears both (seen on the live service): they must match it.
  assert.equal(declared.config?.sizeMB, VOLUME_SIZE_MB);
  assert.equal(VOLUME_SIZE_MB, 500);
  assert.equal(declared.config?.region, REGION);
  assert.equal(declared.config?.isDeleted, undefined);
  assert.deepEqual(Object.keys(theService().deploy?.multiRegionConfig ?? {}), [REGION]);
  const env = read("docs/DEPLOY.md");
  assert.match(env, /ONTHECLOCK_ACCOUNTS_DB=\/data\//, "the accounts file lives on the volume");
});

test("no source: deploys come from the PC with the models, never from GitHub", () => {
  const server = theService();
  assert.equal(server.kind, "empty");
  assert.equal(server.source, undefined);
});

test("the Dockerfile build from the repository root", () => {
  const build = theService().build;
  assert.ok(build);
  assert.equal(build.builder, "DOCKERFILE");
  assert.equal(build.dockerfilePath, "backend/Dockerfile");
  assert.ok(existsSync(join(ROOT, "backend/Dockerfile")));
  assert.equal(build.buildCommand, undefined, "the Dockerfile is the build");
});

test("watch patterns name folders that exist, and not the retired railway.json", () => {
  const patterns = theService().build?.watchPatterns ?? [];
  assert.ok(patterns.length > 0);
  for (const pattern of patterns) {
    assert.ok(!pattern.includes("railway.json"), pattern);
    const top = pattern.split("/")[0] ?? "";
    assert.ok(existsSync(join(ROOT, top)), `${pattern}: ${top} is missing`);
  }
});

test("the health check is the route the server serves and CI's smoke test calls", () => {
  const deploy = theService().deploy;
  assert.ok(deploy);
  assert.equal(deploy.healthcheckPath, HEALTHCHECK_PATH);
  assert.equal(HEALTHCHECK_PATH, "/healthz");
  assert.match(read("backend/src/ontheclock/main.py"), /@app\.get\("\/healthz"/);
  assert.match(read("deploy/smoke-test.sh"), /\/healthz/);
  assert.equal(deploy.healthcheckTimeout, 120);
});

test("restart on failure a bounded number of times, and drain before stopping", () => {
  const deploy = theService().deploy;
  assert.ok(deploy);
  assert.equal(deploy.restartPolicyType, "ON_FAILURE");
  assert.equal(deploy.restartPolicyMaxRetries, 5);
  assert.equal(deploy.drainingSeconds, 15);
  assert.equal(deploy.startCommand, undefined, "the image's entrypoint starts the server");
  assert.equal(deploy.sleepApplication, undefined);
  assert.equal(deploy.cronSchedule, undefined);
});

test("one replica: sessions, limits and the accounts file live in one process", () => {
  const deploy = theService().deploy;
  assert.ok(deploy);
  const regions = Object.values(deploy.multiRegionConfig ?? {});
  const replicas = regions.reduce((sum, region) => sum + (region?.numReplicas ?? 0), 0);
  assert.equal(deploy.numReplicas ?? replicas, 1);
});

test("variables are left to the dashboard: no secrets in the public repository", () => {
  assert.deepEqual(definition.variables, { managed: false });
  assert.equal(theService().variables, undefined);
});

test("Config as Code is gone, so only one config can apply", () => {
  assert.ok(!existsSync(join(ROOT, "railway.json")));
  assert.ok(!existsSync(join(ROOT, "railway.toml")));
});

test("the SDK version is pinned exactly", () => {
  const pkg = JSON.parse(read(".railway/package.json")) as {
    dependencies: Record<string, string>;
  };
  assert.match(pkg.dependencies["railway"] ?? "", /^\d+\.\d+\.\d+$/);
});
