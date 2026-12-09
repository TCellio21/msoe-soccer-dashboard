# MSOE men’s soccer dashboard

Streamlit displays season records and match results from a Flask API backed by PostgreSQL. The Demo page requests a retrospective match prediction from BigQuery ML.

## Using the dashboard

Open **Season overview** for team trends, **Match center** for scores and scorers, or **Players** for cross-season comparisons. On the private GCP deployment, open **Demo** and select a 2026 match to request a live BigQuery ML prediction.

Open **Usage** to see saved Locust median and p95 latency. Enter the deployment’s admin key to see live request counts by endpoint and HTTP status. **Refresh counts** retrieves a new snapshot.

## System architecture

```mermaid
flowchart TD
    browser["Browser on your Mac · 127.0.0.1:8502"]
    subgraph gcp["Google Cloud · msoe-soccer-dashboard"]
        iap["Identity-Aware Proxy (IAP)"]
        subgraph vm["Private Compute Engine VM · Docker Compose"]
            ui["Streamlit dashboard"]
            api["Flask REST API"]
            db[("PostgreSQL · matches, pre-match features, usage counts")]
            stats["Player and match statistics · JSON snapshot in API image"]
            ui <-->|"HTTP requests and JSON responses"| api
            api <-->|"Read match data and track requests"| db
            stats -->|"Season statistics"| api
        end
        subgraph bq["BigQuery ML"]
            data[("Historical match features")]
            model["Logistic regression · soccer_model.win"]
            data -.->|"Train on 2024–25 and evaluate on 2026"| model
        end
    end
    browser <-->|"Authenticated SSH tunnel"| iap
    iap <-->|"SSH on port 22 forwards to VM loopback port 8501"| ui
    api <-->|"ML.PREDICT with VM service account · returns win probability"| model
```

When a viewer clicks **Predict**, Streamlit requests a prediction from Flask. Flask reads that match’s pre-kickoff features from PostgreSQL, sends them to the trained BigQuery model, and returns the estimated win probability to Streamlit. Administrators can read the API request counts through the key-protected `GET /admin/usage` endpoint.

## Local installation

From this directory run the following with Docker Compose installed. Generate local secrets once and keep the ignored .env file on the host.

```sh
test -e .env || (umask 077; { echo "POSTGRES_PASSWORD=$(openssl rand -hex 32)"; echo "ADMIN_KEY=$(openssl rand -hex 32)"; } > .env)
python3 prepare.py
docker compose up -d --build
curl http://localhost:5000/matches
```

Open http://localhost:8501. PostgreSQL imports data/features.csv on its first volume initialization. With cloud configuration absent, the Demo request returns HTTP 503 and browsing still uses PostgreSQL. GET /admin/usage requires the X-Admin-Key header and reports calls by Flask route and HTTP status, including prediction failures.

## Data and retrospective design

| Official schedule | Completed rows | Use |
|---|---:|---|
| [2024](https://msoeraiders.com/sports/mens-soccer/schedule/2024) | 22 | Train |
| [2025](https://msoeraiders.com/sports/mens-soccer/schedule/2025?grid=true) | 23 | Train and display |
| [2026](https://msoeraiders.com/sports/mens-soccer/schedule/2026) | 23 | Evaluate and display |

All 68 scored fixtures from these schedules are included, with zero excluded records. Match dates are unique in this snapshot and serve as IDs. The score is MSOE goals first. Include conference and NCAA postseason games. Count overtime goals, treat a tied match decided on penalties as a draw, and omit shootout kicks from both goal totals. Win is 1 when MSOE scores more goals and otherwise 0. Home, away and neutral describe the match site.

prepare.py resets form each season. For each match it averages wins, goals for and goals against across up to five previous completed games, then adds the current result to the history for subsequent games. Opening matches have missing numerical form, handled by BigQuery ML’s training-mean imputation. During a held-out season, earlier completed test matches supply information available by kickoff. The model inputs exclude dates, final scores, and the current label during inference.

## Private GCP deployment and evaluation

The deployment project is `msoe-soccer-dashboard`. Billable operations require approval. Use an operator identity for provisioning and training. The runtime identity needs project-level bigquery.jobs.create and dataset-scoped bigquery.models.getData on soccer_model, which contains only the deployed model. Grant these via custom roles. The app passes four scalar parameters and needs no access to soccer_data. Attach the service account to the VM with cloud-platform OAuth scope and use Application Default Credentials. [BigQuery ML permissions](https://docs.cloud.google.com/bigquery/docs/access-control)

Run these commands after billing approval. The BigQuery location is US.

```sh
export PROJECT=msoe-soccer-dashboard
export CLOUDSDK_CORE_PROJECT="$PROJECT"
gcloud services enable compute.googleapis.com bigquery.googleapis.com
bq --location=US mk -d "$PROJECT:soccer_data"
bq --location=US mk -d "$PROJECT:soccer_model"
bq --location=US load --replace --source_format=CSV --skip_leading_rows=1 "$PROJECT:soccer_data.matches" data/features.csv 'match_id:STRING,opponent:STRING,venue:STRING,gf:INTEGER,ga:INTEGER,season:INTEGER,win:INTEGER,recent_win:FLOAT,recent_gf:FLOAT,recent_ga:FLOAT'
bq --project_id="$PROJECT" --location=US query --use_legacy_sql=false < sql/train.sql
bq --project_id="$PROJECT" --location=US --format=prettyjson query --use_legacy_sql=false < sql/evaluate.sql > results/evaluation.json
```

### Private VM configuration

The deployed VM is `soccer-dashboard` (e2-medium, 15 GB boot disk) in `us-central1-a`, on the dedicated `soccer-private` network and `soccer-central` subnet. Private Google Access reaches BigQuery without an external IP. SSH ingress is restricted to IAP (35.235.240.0/20). The VM runs Container-Optimized OS. The service account `soccer-runtime@msoe-soccer-dashboard.iam.gserviceaccount.com` has the custom project role soccerQueryRunner and the custom dataset role soccerModelPredictor on soccer_model.

The following provisioning commands reproduce the network and permissions in a fresh project after the two datasets exist. The operator needs permission to create each resource.

```sh
export CLOUDSDK_CORE_PROJECT="$PROJECT"
SA="soccer-runtime@$PROJECT.iam.gserviceaccount.com"
gcloud services enable compute.googleapis.com bigquery.googleapis.com iam.googleapis.com iap.googleapis.com
gcloud iam service-accounts create soccer-runtime
gcloud iam roles create soccerQueryRunner --project="$PROJECT" --title="Soccer query jobs" --permissions=bigquery.jobs.create --stage=GA
gcloud iam roles create soccerModelPredictor --project="$PROJECT" --title="Soccer model inference" --permissions=bigquery.models.getData --stage=GA
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role="projects/$PROJECT/roles/soccerQueryRunner" --condition=None
bq --project_id="$PROJECT" query --use_legacy_sql=false "GRANT \`projects/$PROJECT/roles/soccerModelPredictor\` ON SCHEMA soccer_model TO 'serviceAccount:$SA'"
gcloud compute networks create soccer-private --subnet-mode=custom
gcloud compute networks subnets create soccer-central --region=us-central1 --network=soccer-private --range=10.42.0.0/28 --enable-private-ip-google-access
gcloud compute firewall-rules create soccer-iap-ssh --network=soccer-private --allow=tcp:22 --source-ranges=35.235.240.0/20 --target-tags=soccer-iap
gcloud compute instances create soccer-dashboard --zone=us-central1-a --subnet=soccer-central --no-address --machine-type=e2-medium --service-account="$SA" --scopes=cloud-platform --image-family=cos-stable --image-project=cos-cloud --tags=soccer-iap --boot-disk-size=15GB --metadata=block-project-ssh-keys=TRUE
```

The VM runs the same compose.yaml with compose.gce.yaml to select the prebuilt image and restart containers on boot. For a fresh deployment, build soccer-gce-app:v1 for linux/amd64, pull postgres:16 and locustio/locust:2.32.10 for that platform, and create a docker save archive. In this deployment the VM fetched that archive via Private Google Access from a temporary private regional bucket with object-viewer access for the runtime identity. The archive and the Linux x86_64 Compose v2 standalone binary were SHA-256 verified. Transfer the Compose binary, both Compose files, dashboard.py, init.sql, data/, locustfile.py and results/api-*_stats.csv to the VM. Preserve the results/ directory for the Usage page. On the VM, docker load the image archive, install the Compose binary at /var/lib/docker/soccer-compose, and generate the ignored .env as described above with GOOGLE_CLOUD_PROJECT=msoe-soccer-dashboard. From the transferred project directory run:

```sh
sudo /var/lib/docker/soccer-compose -p soccer -f compose.yaml -f compose.gce.yaml up -d --no-build --pull never
```

To use the private deployment after a shutdown, start the instance and forward port 8502 on your workstation. Port 8501 remains available to your local dashboard. Open http://127.0.0.1:8502 while the SSH session is active.

```sh
gcloud compute instances start soccer-dashboard --project=msoe-soccer-dashboard --zone=us-central1-a
gcloud compute ssh soccer-dashboard --project=msoe-soccer-dashboard --zone=us-central1-a --tunnel-through-iap -- -N -L 127.0.0.1:8502:127.0.0.1:8501
```

After a demo, stop the VM with `gcloud compute instances stop soccer-dashboard --project=msoe-soccer-dashboard --zone=us-central1-a`. Stopping the VM ends running compute charges. The boot disk, datasets and model are retained.

## Demo and performance evidence

Open Demo, select the 2026-09-11 match against Nebraska Wesleyan, and click Predict. Streamlit calls Flask, which submits ML.PREDICT, extracts the probability for label 1 and returns JSON with match_id and win_probability. The page displays the returned percentage beside the actual 2–0 win. To exercise the same route directly on the VM:

```sh
curl -sS -w '\nHTTP %{http_code}, %{time_total} s\n' http://localhost:5000/matches/2026-09-11/prediction
```

Time several individual predictions this way and record status, elapsed seconds and whether BigQuery served cached results if known. Keep these timings separate from regular API traffic. With Locust installed on the load generator and the API reachable via loopback or SSH forwarding, use:

```sh
for users in 1 10 30; do
  locust --headless -f locustfile.py --host http://localhost:5000 -u "$users" -r 5 -t 60s --csv "results/api-$users"
done
```

Report users, request count, throughput, failures, median and p95 latency, and where the generator ran. Capture the Demo and usage endpoint after a successful prediction.

## Results

The training set contains 26 wins in 45 matches. Predicting the training majority (win) scores 14/23 or 60.87% accuracy on 2026. Predicting a constant 26/45 win probability yields held-out log loss 0.671302. BigQuery ML evaluated the trained logistic regression on all 23 held-out matches. It classified 15 correctly (65.22%), one more than the training-majority baseline. Its log loss was 0.684621, worse than 0.671302 for the constant training probability. This small sample gives little precision: one match changes accuracy by 4.35 percentage points. [Actual BigQuery evaluation output](results/evaluation.json).

### Verified private demo

On the GCE VM, the Demo button sent GET /matches/2026-09-11/prediction from Streamlit to Flask. Flask used the attached service account to run ML.PREDICT in BigQuery. The browser displayed **53.0%** beside **Win 2–0** against Nebraska Wesleyan. The API returned `{"match_id":"2026-09-11","win_probability":0.5302333257086336}`.

### Regular API load and prediction latency

Locust ran on the same e2-medium VM as the application. Each 60-second stage mixed GET /matches and GET /seasons/2026/statistics, with a 0.2–1 second simulated wait and a ramp of 5 users per second. The timings include application and database work over VM loopback. The generator shared CPU with the services. Values below are the last saved Locust statistics CSV samples in each stage.

| Users | Requests | Failures | Requests/s | Median ms | p95 ms |
|---:|---:|---:|---:|---:|---:|
| 1 | 94 | 0 | 1.60 | 24 | 41 |
| 10 | 937 | 0 | 15.86 | 29 | 58 |
| 30 | 2528 | 0 | 42.71 | 57 | 160 |

Three separate live prediction calls took 2.114 s, 1.294 s and 0.857 s. All returned HTTP 200. This is a three-request timing sample. Cache status was not recorded. [Individual prediction timings](results/prediction-timings.txt) · [Admin counters](results/admin-usage.json).

## Application and API

Streamlit is the consuming application. Its Python server makes HTTP GET requests over the private Compose network to Flask at http://api:5000 and renders the JSON responses. PostgreSQL stores match results, pre-kickoff features and usage counters. Flask also serves the versioned official statistics snapshot bundled with its image. This is a request/response REST application. The soccer stack has no Kafka dependency.

| REST endpoint | Consumer and behavior |
|---|---|
| GET /matches | Dashboard and Demo load the two visible seasons for selection, records and results. |
| GET /seasons/2026/statistics | Season overview, Match center and Players read team comparisons, scoring entries and individual season totals. The Players page requests both seasons. Unknown seasons return 404. |
| GET /matches/2026-09-11/prediction | The Demo Predict button requests BigQuery ML inference on pre-kickoff features. |
| GET /admin/usage | An administrator supplies X-Admin-Key to read persistent counts grouped by route template and status code. Flask increments a counter after each matched request, including denied admin requests and unavailable predictions. The current admin read appears in the next snapshot. |

For example, from the VM or local Docker host:

```sh
curl http://localhost:5000/seasons/2026/statistics
. ./.env
curl -H "X-Admin-Key: $ADMIN_KEY" http://localhost:5000/admin/usage
```

### Statistics collection

The original match ledger is a frozen schedule extract. Run collect_stats.py with requests and beautifulsoup4 installed to refresh data/statistics.json, then rebuild the API image. The collector validates all scores and dates against the match ledger before replacing the snapshot. It reads official cumulative statistics for both dashboard seasons and checks linked box scores for team foul totals. Player statistics are season aggregates. Scoring entries preserve the published scorer and assist text. Fouls are available for both seasons in aggregate. Match-level fields appear only when available. Possession percentages are unavailable in the imported tables. These post-match statistics are for exploration and are excluded from ML inputs.

Sources: [2025 MSOE statistics](https://msoeraiders.com/sports/mens-soccer/stats/2025) and [2026 MSOE statistics](https://msoeraiders.com/sports/mens-soccer/stats/2026).
