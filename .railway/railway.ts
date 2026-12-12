// Railway Infrastructure as Code for the OnTheClock server. It replaces railway.json
// (Config as Code), which Railway stops reading on 2027-01-01. It started as the file
// `railway config migrate --variables=unmanaged` generated from the live service, plus
// the restart and draining settings railway.json had.
//
// Railway does NOT read this file when it deploys. `railway config apply` (run in the
// repository folder linked with `railway link`) writes these settings onto the
// service, and every later `railway up` (deploy/railway-deploy.ps1) builds and runs
// with them. The deploy script refuses to deploy while the service differs from this
// file. Step by step: docs/DEPLOY.md.
import { defineRailway, project, service, volume } from "railway/iac";

// A named partial owns only what it declares: anything else in the Railway project is
// left alone. Without this line, every resource missing from the file would be
// planned for deletion.
export const partial = "OnTheClock";

/** The service's name as Railway shows it. */
export const SERVICE_NAME = "OnTheClock";
/** The volume holding the accounts file, as `railway volume list` shows it. */
export const VOLUME_NAME = "ontheclock-volume";
/** Its size in Railway now (the Free/Trial plan's 0.5 GB). Changing it here resizes
 * it; a smaller number is a destructive change. */
export const VOLUME_SIZE_MB = 500;
/** Where the service and its volume run now. */
export const REGION = "us-east4-eqdc4a";
/** Where it is mounted (ONTHECLOCK_ACCOUNTS_DB=/data/accounts.sqlite3). */
export const DATA_MOUNT_PATH = "/data";
/** Served by the API without a key; deploy/smoke-test.sh checks it in CI. */
export const HEALTHCHECK_PATH = "/healthz";

export default defineRailway(() => {
  // The attachment is a setting of the service: leaving it out would plan detaching
  // the volume from /data, and the server would lose every account. Its size and
  // region are declared too: left out, the plan clears them (a destructive change).
  // Both were checked with a plan against the live service.
  // Once applied, this file OWNS the volume: deleting or renaming this line plans
  // deleting the volume itself (every account), not only detaching it. To stop
  // managing it here, first run `railway config partials release OnTheClock
  // --resource volume.ontheclock-volume` (ownership only, nothing changes on Railway),
  // then remove the line and check that `railway config plan` deletes nothing.
  const data = volume(VOLUME_NAME, { region: REGION, sizeMB: VOLUME_SIZE_MB });

  // No source: the service is deployed with `railway up`, from the operator's PC
  // (deploy/railway-deploy.ps1, with the models, which are never committed) and from
  // CI after a merge (deploy/ci-deploy.sh, code only). A GitHub source would build
  // every push without the checks or the health check and rollback.
  const server = service(SERVICE_NAME, {
    build: {
      buildEnvironment: "V3",
      builder: "DOCKERFILE",
      // Built from the repository root: the image also builds the dashboard.
      dockerfilePath: "backend/Dockerfile",
      watchPatterns: ["backend/**", "clients/**", "deploy/**", ".dockerignore"],
    },
    healthcheck: HEALTHCHECK_PATH,
    // Seconds. The first start loads the models.
    healthcheckTimeout: 120,
    deploy: {
      restartPolicyType: "ON_FAILURE",
      restartPolicyMaxRetries: 5,
      // Seconds an old deployment keeps running after the new one is live, so a
      // request in progress is not cut off.
      drainingSeconds: 15,
    },
    // One replica: sessions, limits and the accounts file live in one process and on
    // one volume (docs/ARCHITECTURE.md, Deployment). The region is where it runs now.
    replicas: { [REGION]: 1 },
    networking: { privateNetworkEndpoint: "ontheclock" },
    volumeMounts: { [DATA_MOUNT_PATH]: data },
  });

  return project("ontheclock", {
    resources: [server, data],
    // Variables (the admin token, the accounts file path, ...) stay as they are set in
    // the Railway dashboard: this file never reads or writes them, and secrets stay
    // out of the public repository.
    variables: { managed: false },
  });
});
