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
/** Where it is mounted (ONTHECLOCK_ACCOUNTS_DB=/data/accounts.sqlite3). */
export const DATA_MOUNT_PATH = "/data";
/** Served by the API without a key; deploy/smoke-test.sh checks it in CI. */
export const HEALTHCHECK_PATH = "/healthz";

export default defineRailway(() => {
  // The attachment is a setting of the service: leaving it out would plan detaching
  // the volume from /data, and the server would lose every account. A previewed plan
  // against the live service showed exactly that, so it is declared here. Its size
  // stays as Railway has it (no sizeMB: shrinking a volume is destructive).
  const data = volume(VOLUME_NAME);

  // No source: the service is deployed from the operator's PC with `railway up`
  // (deploy/railway-deploy.ps1), because the trained models are never committed.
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
    replicas: { "us-east4-eqdc4a": 1 },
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
