# Flagsmith Retail Edition

Run a self-hosted Flagsmith workspace and a static Retail Console for store targeting, promo operations, and Shopfloor margin review.

## Self-host with Docker Compose

From the repository root, run:

```sh
docker compose -f retail/docker-compose.yml up
```

Open Flagsmith at <http://localhost:8000> and the console at <http://localhost:8080>. The default admin email is `admin@example.com`. On first startup, Flagsmith logs a password setup link for that account. Set `FLAGSMITH_ADMIN_EMAIL` before first startup to use a different address. Use the setup link, then run the retail bootstrap below. The services bind to loopback and the default secrets are for local use.

The stack uses the official unified Flagsmith image with `migrate-and-serve`, a health-checked PostgreSQL 16 database, and the documented initialization settings. [Flagsmith Docker guide](https://docs.flagsmith.com/deployment-self-hosting/hosting-guides/docker) · [First admin setup](https://docs.flagsmith.com/deployment-self-hosting/core-configuration/initial-setup)

### Optional experimentation

Enable experimentation and provision the local ClickHouse warehouse with the Compose profile:

```sh
EXPERIMENTATION_ENABLED=true \
  docker compose -f retail/docker-compose.yml --profile experimentation up
```

For an end-to-end local SDK events trial, select **Flagsmith database** in **Environment Settings → Warehouse** and use the events URL shown there. This uses the existing PostgreSQL service. The optional ClickHouse container has a persistent volume and initializes the upstream events schema in `flagsmith_exp`. A customer-warehouse experiment using ClickHouse also requires HTTPS for the warehouse connection and the upstream event ingestion, Kafka, and delivery services. [Self-hosting experimentation](https://docs.flagsmith.com/experimentation/self-hosting) · [ClickHouse setup](https://docs.flagsmith.com/experimentation/connect-clickhouse)

See the [GCP deployment](DEPLOY_GCP.md) for a VM stack that feeds its local ClickHouse directly.

## Render Blueprint

Connect this repository in Render under **New → Blueprint**, choose `main`, and set **Blueprint Path** to `retail/render.yaml`. Select **Deploy Blueprint** to provision the image-backed Flagsmith web service and static console together. Supply the following values when Render prompts:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Connection URL for an existing PostgreSQL database reachable from Render |
| `FLAGSMITH_DOMAIN` | Flagsmith service hostname, such as `retail-flagsmith.onrender.com`, without a scheme |
| `ADMIN_EMAIL` | First Flagsmith admin’s email |
| `CORS_ALLOWED_ORIGINS` | Exact console origin, such as `https://retail-console.onrender.com`, without a trailing slash |

Use the final service hostnames assigned by Render. The Flagsmith image migrates the database on startup and prints the password setup link in its logs. Render Free web services lack persistent disks, so the Blueprint leaves Experimentation and ClickHouse off. PostgreSQL persists Flagsmith configuration independently of the web service. [Blueprint setup](https://render.com/docs/infrastructure-as-code) · [Render Free limitations](https://render.com/docs/free)

## Bootstrap the retail workspace

Install the pinned dependencies from [Shopfloor setup](../docs/SETUP.md). Preview the plan offline:

```sh
python retail/bootstrap.py --dry-run
```

For a real run, set `FLAGSMITH_BASE_URL`, `FLAGSMITH_ADMIN_EMAIL`, and `FLAGSMITH_ADMIN_PASSWORD` in the shell environment, or use `FLAGSMITH_ADMIN_TOKEN` with the base URL. The base URL can include `/api/v1`. Use a Flagsmith dashboard user token with permission to create the organisation and manage the retail project. With MFA enabled, supply an authenticated token instead of using password login.

```sh
FLAGSMITH_BASE_URL=http://localhost:8000 python retail/bootstrap.py
```

The bootstrap creates the Retail Store organisation and project, `store-staging` and `store-prod`, 13 trait segments, and six flags. Weekly promo uses JSON offer values with a 50% control and two 25% variants. The checkout flag is enabled for supercenters and neighborhood stores, and double points is enabled for gold loyalty. The promo calendar is JSON with UTC start and end timestamps.

Each environment gets the same 2,000 deterministic synthetic shoppers and 18 named console probes. Household sizes are sampled from the calibration distribution and mapped to basket bands as 1 → `under_25`, 2 → `25_50`, and 3+ → `over_50`. Deal share follows the calibrated Beta distribution and matches `promo_sensitive` at 0.5 or above. Region, format, and loyalty use illustrative distributions. Re-running adds missing resources and traits while preserving existing values and operator changes.

## Retail Console

Open **Open demo** or add `?demo=1` to try it with bundled data. For a local demo without Compose:

```sh
python -m http.server 8080 --bind 127.0.0.1 --directory retail/console
```

For a connected session, enter the Flagsmith URL and a dashboard user token from the `key` field of `POST /api/v1/auth/login/`. An organisation Admin API key can also be entered with the `Api-Key ` prefix if it has the required permissions. The console keeps credentials in the browser tab’s session storage and clears them on **Disconnect**. Serve both endpoints over HTTPS or use loopback for local access. Set `CORS_ALLOWED_ORIGINS` to the exact console origin, including its scheme and port. Keep administrator passwords and tokens out of shell history, deployment logs, and static console files. Load them from a private secret store or a mode-0600 file.

- **Store map** shows Flagsmith's evaluated assignments for gold and non-loyalty probes in each region and format. Shoppers within a tile can receive different multivariate assignments.
- **Promo calendar** shows what is scheduled in the selected environment. A schedule is informational. It does not apply flag changes automatically.
- **Promo kill switch** previews the target environment, request, and enabled-value change before submitting it. Retail clients must check `promo_kill_switch` before applying `weekly_promo`. Turning it on preserves the underlying promo allocation.
- **Margin risk** reads `segments.*.effects` and the gross-margin guardrail from a Shopfloor rehearsal report. A segment is at risk when the adverse 95% confidence bound exceeds the configured tolerance. Reports are processed in the browser.

[Desktop](console/shots/retail-console.png) · [Kill-switch confirmation](console/shots/kill-switch-confirmation.png) · [Mobile](console/shots/retail-console-mobile.png)
