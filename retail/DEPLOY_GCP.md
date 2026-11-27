# Flagsmith Retail Edition on GCP

- [Flagsmith dashboard and API](http://136.87.173.89:8000/)
- [Live Retail Console](http://136.87.173.89:8080/) · [Offline demo](http://136.87.173.89:8080/?demo=1) · [Connect with your token](http://136.87.173.89:8080/?demo=0)

The VM is `flagsmith-retail` in `us-west1-b`, project `fb-ailogic26vrt-3334`.
It runs Debian 12 on an `e2-standard-2` with 2 vCPU, 8 GiB RAM and a 30 GB boot disk.
This deployment uses the approved lab project and its credits. The running VM, disk and external IPv4 address are billable GCP resources.

## Access and copy

Run these commands from the repository root. The token file is private. Refresh it with the same command if Google Cloud returns HTTP 401.

```sh
export CLOUDSDK_CONFIG=/workspace/tools/gcloud-config-3334
export PATH="/workspace/tools/google-cloud-sdk/bin:$PATH"
umask 077
gcloud auth application-default print-access-token > /tmp/tok3334
gcp_retail() {
  subcommand=$1
  shift
  gcloud compute "$subcommand" --zone us-west1-b \
    --project fb-ailogic26vrt-3334 --access-token-file=/tmp/tok3334 "$@"
}
gcp_retail ssh flagsmith-retail --command 'sudo docker --version && sudo docker compose version'
tar --exclude=__pycache__ -czf /tmp/flagsmith-retail.tar.gz \
  retail data/calibration.json examples runs/rehearsal-live-956/report.json
gcp_retail scp /tmp/flagsmith-retail.tar.gz flagsmith-retail:
gcp_retail ssh flagsmith-retail
```

Create `~/shopfloor-lab` on the VM and extract the archive there. Exclude any VM-generated `.env` or populated `console/demo-config.json` from subsequent upload/download archives. For this deployment the sandbox had no OpenSSH installation. An extracted Debian OpenSSH client on `PATH` restored gcloud SSH. SCP also needed `--scp-flag="-S/path/to/ssh"`.

## VM configuration

Run on the VM from `~/shopfloor-lab/retail`. Create `.env` with mode `0600` on initial setup. Generate `DJANGO_SECRET_KEY` and `WAREHOUSE_CREDENTIALS_SECRET` locally on the VM with `openssl rand -hex`, and preserve them on redeploy. Set the public endpoints and enable experimentation:

```dotenv
FLAGSMITH_DOMAIN=136.87.173.89:8000
DJANGO_ALLOWED_HOSTS=136.87.173.89,localhost,127.0.0.1
CORS_ALLOWED_ORIGINS=http://136.87.173.89:8080
RETAIL_BIND_ADDRESS=0.0.0.0
PREVENT_SIGNUP=true
EXPERIMENTATION_ENABLED=true
```

Bring up the API, PostgreSQL, nginx and ClickHouse:

```sh
sudo docker compose --profile experimentation up -d
sudo docker compose --profile experimentation ps
```

The admin is `admin@example.com`. Generate the password only once on the VM:

```sh
sudo sh -c 'umask 077; test -s /root/flagsmith-admin.txt || openssl rand -hex 32 > /root/flagsmith-admin.txt'
```

Use the container's `flagsmith shell` to create or retrieve the admin and set its password directly from standard input. Create the dashboard user's Admin API token with `rest_framework.authtoken.models.Token.objects.get_or_create(user=user)`. The deployed bootstrap used VM loopback so the password and token stayed off the public HTTP connection.

```sh
sudo cat /root/flagsmith-admin.txt | sudo docker compose exec -T flagsmith flagsmith shell -c '
import sys
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
user, _ = get_user_model().objects.get_or_create(email="admin@example.com", defaults={"is_active": True, "is_staff": True, "is_superuser": True})
user.set_password(sys.stdin.readline().strip())
user.save(update_fields=["password"])
Token.objects.get_or_create(user=user)
'
cd ..
sudo python3 - <<'PY'
import os
from pathlib import Path
from retail.bootstrap import main
os.environ.update(
    FLAGSMITH_BASE_URL="http://localhost:8000",
    FLAGSMITH_ADMIN_EMAIL="admin@example.com",
    FLAGSMITH_ADMIN_PASSWORD=Path("/root/flagsmith-admin.txt").read_text().strip(),
)
raise SystemExit(main())
PY
```

Install Debian's `python3-requests` package if needed for the bootstrap. The bootstrap is resumable and seeds 2,000 shoppers plus 18 console probes in each of `store-staging` and `store-prod`, with 13 segments and six project flags.

The recorded deployment used a scoped read-only demo token and verified HTTP
200 for flag and identity reads and HTTP 403 for flag writes. For current
deployments, serve only `{"defaultDemo":true}` in `console/demo-config.json`
and revoke any token previously published with the console. Open `?demo=0`
for an operator session over HTTPS, or use an SSH tunnel with local ports
8000 and 8080 for the API and console. For a tunnel, allow the exact console
origin (for example, `http://localhost:8080`) in `CORS_ALLOWED_ORIGINS`.

## ClickHouse experimentation

The API reads local ClickHouse through its built-in Flagsmith warehouse type. The upstream ingestion image uses its direct ClickHouse sink with a persistent write-ahead log. PostgreSQL and ClickHouse stay on the Compose network, and event ingestion listens on VM loopback at port 8001. [Flagsmith experimentation docs](https://docs.flagsmith.com/experimentation/self-hosting) · [Upstream direct ClickHouse sink](https://github.com/Flagsmith/ingestion-server/tree/v0.6.0#clickhouse-sink)

After applying the API migrations, create a PostgreSQL login for ingestion with a separately generated password. Grant it `CONNECT` on `flagsmith`, `USAGE` on `public`, and `SELECT` on `experimentation_environment_keys`. Put its PostgreSQL DSN in `EVENTS_DATABASE_URL` in the VM's `.env`. Set `EXPERIMENTATION_CLICKHOUSE_URL` there to a native ClickHouse DSN for `clickhouse:9000/flagsmith_exp` using the Compose database account.

The GCP overlay requires `EXPERIMENTATION_CLICKHOUSE_URL` and passes it into the API container. After setting or changing the DSN, apply the overlay to the API as well as ingestion. If the API was started before the DSN was set, recreate it to load the new environment:

```sh
sudo docker compose -f docker-compose.yml -f docker-compose.gcp.yml \
  --profile experimentation up -d --no-deps --force-recreate flagsmith
```

The API runs refresh handlers with `TASK_RUN_METHOD=SEPARATE_THREAD`. In the rehearsal, both handlers ran and recorded ClickHouse error 210 (`Connection refused (None:9000)`) while the API container had an empty DSN. Ingestion used its own ClickHouse settings and had already written the events.

Prepare the named WAL volume for the ingestion image's non-root user, then start the full lab stack with the GCP overlay:

```sh
sudo docker compose -f docker-compose.yml -f docker-compose.gcp.yml \
  --profile experimentation create ingestion
sudo docker run --rm --user 0 --entrypoint chown \
  -v retail_ingestion_wal:/wal flagsmith/events-ingestion-api:0.6.0 10001:10001 /wal
sudo docker compose -f docker-compose.yml -f docker-compose.gcp.yml \
  --profile experimentation up -d
curl -fsS http://127.0.0.1:8001/health
```

In `store-staging`, create a `flagsmith` warehouse connection named **Retail local ClickHouse** via the environment's `warehouse-connections/` Admin API. Create three metrics via `experiment-metrics/` using definitions of the form `{"version":1,"event":"purchase"}`, then create and start the experiment via `experiments/`. The test used the existing `weekly_promo` flag, 100% experiment traffic and a 50/50 split between control and `bogo_half`. The additional variant has a 0% default allocation. The experiment rollout applies to staging.

The rehearsal used a staging server-side SDK key and connected to the VM through SSH port forwarding. Use a credentialed shell for `FLAGSMITH_ENVIRONMENT_KEY`, `FLAGSMITH_ENVIRONMENT_ID` and `FLAGSMITH_API_TOKEN`.

```sh
gcp_retail ssh flagsmith-retail -- -N \
  -L 18000:127.0.0.1:8000 -L 18001:127.0.0.1:8001
```

In a second terminal from the repository root:

```sh
FLAGSMITH_API_URL=http://127.0.0.1:18000/api/v1/ \
FLAGSMITH_ADMIN_API_URL=http://127.0.0.1:18000/api/v1/ \
FLAGSMITH_EVENTS_API_URL=http://127.0.0.1:18001/ \
NO_PROXY=127.0.0.1,localhost \
python -m shopfloor rehearse --backend flagsmith \
  --config examples/weekly_promo.yaml --shoppers 5000 --days 14
```

Refresh and read experiment `2` through the Admin API under `environments/<staging-environment-id>/experiments/2/`. POST to `results/refresh/` and GET `results/`. POST to `exposures/refresh/` and GET `exposures/` for counts. See the [Flagsmith experiment docs](https://docs.flagsmith.com/experimentation/run).

The warehouse test at `warehouse-connections/<id>/test-warehouse-connection/` returned HTTP 200 with `status=connected` and `total_events_received=22948` after the API was recreated. A direct ClickHouse count found 4,507 `$flag_exposure` rows and 6,147 rows each for `purchase`, `gross_margin` and `store_visit`. Each refresh endpoint enforces a five-minute cooldown. On HTTP 429, wait for its `Retry-After` before retrying.

### Experiment 2 results

Both refresh requests returned HTTP 202. The Admin API returned exposure and results payloads with `last_error_at=null` on 2026-11-27 at 16:47 UTC. The running **Weekly promo · GCP rehearsal** experiment counted 2,259 exposed synthetic shoppers in `control` and 2,248 in `bogo_half`, with zero exclusions.

| Metric | Relative lift of `bogo_half` vs. control | 95% interval |
| --- | ---: | ---: |
| Revenue per exposed shopper | −3.07% | [−12.62%, +6.47%] |
| Gross margin per exposed shopper | −25.06% | [−32.28%, −17.84%] |
| Share of exposed shoppers with a store visit | −1.23% | [−5.76%, +3.30%] |

## Live staging kill-switch proof

On 2026-11-27 the VM authenticated to the loopback Admin API and issued the
same kill-switch PUT as the console. Three staging identity flag reads resolved
to effective promo `none` while the switch was engaged and returned to their
baseline assignments after the restore PUT. Engage and disengage took 0.190 s
and 0.219 s respectively, including Admin GET checks. The full VM run took
20.195 s. [Timed VM transcript](evidence/kill-switch-live.md)

## Verification

The two public entry points returned HTTP 200. The dashboard showed Retail Store's six flags. The console showed the live promo assignments, calendar, and bundled rehearsal margin report. Playwright also exercised the operator token form and the offline kill-switch confirmation. Playwright used headless Chromium with `--no-sandbox --no-proxy-server` in this sandbox. The plain HTTP dashboard is available publicly and the authenticated screenshot was taken through an SSH tunnel to keep the admin session off the public HTTP connection.

- [Authenticated Flagsmith dashboard](shots-live/flagsmith-dashboard.png)
- [Live read-only Retail Console](shots-live/retail-console.png)

Check VM utilisation with `free -h`, `nproc` and `sudo docker stats --no-stream`. The Flagsmith image used for this deployment was `flagsmith/flagsmith@sha256:48905c664152d8ae2c843ec9cee72ff197e7caff6e91b959bb851a235915ea35`.
