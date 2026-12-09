# MSOE Men’s Soccer Dashboard

Explore the 2025 and 2026 MSOE men’s soccer seasons. Compare players, see who scored in a match, or use the private Google Cloud demo to estimate a team win before kickoff.

## Run locally

From the project directory, create a file named `.env` with two values of your choice. Keep it private.

```dotenv
POSTGRES_PASSWORD=your-local-database-password
ADMIN_KEY=your-local-admin-key
```

Start the app with Docker Compose. The repository includes the match data.

```sh
docker compose up -d --build
```

Open [the dashboard](http://localhost:8501). In **Season overview**, select **Shots** to see how MSOE compared with its opponents each game. Open **Match center** for scorers or **Players** to compare individual season totals. **Usage** shows saved latency measurements. Enter your admin key there for live request counts.

## How it works

Streamlit requests data from a Flask REST API. PostgreSQL stores match results and usage counts. A JSON file supplies player and team statistics. On Google Cloud, the same containers run on a private Compute Engine VM. Its service account connects the **Demo** page to BigQuery ML for predictions.

| GET endpoint | What it returns |
|---|---|
| `/matches` | Match dates, opponents and scores |
| `/seasons/{season}/statistics` | Team and player statistics for one season |
| `/matches/{match_id}/prediction` | Estimated MSOE win probability for a 2026 match |
| `/admin/usage` | Request counts by endpoint and HTTP status; requires the `X-Admin-Key` header |

Try the API locally with `curl http://localhost:5000/seasons/2026/statistics`. For a cloud demo, select the Nebraska Wesleyan match on September 11, 2026 and click **Predict**. The model estimated a **53%** chance of an MSOE win. MSOE won **2–0**.

## Results

- **Model:** BigQuery ML trained a logistic regression on 45 matches from 2024–25. It correctly classified **15 of 23** matches in 2026 (65.2%). Always predicting a win got **14 of 23** right (60.9%). The model’s log loss was slightly worse than the constant-probability baseline (0.685 vs. 0.671). One match changes accuracy by 4.35 percentage points on this small test set. [Evaluation output](results/evaluation.json)
- **Performance:** At 30 simulated users, the regular API handled **42.7 requests/second**, with **160 ms p95 latency** and zero recorded failures. Three separate prediction requests took **0.86–2.11 seconds**. [Load-test results](results/api-30_stats.csv) · [Prediction timings](results/prediction-timings.txt)

<details>
<summary>Data sources and prediction features</summary>

The dataset includes all completed fixtures from the official MSOE schedules: [2024 (22)](https://msoeraiders.com/sports/mens-soccer/schedule/2024), [2025 (23)](https://msoeraiders.com/sports/mens-soccer/schedule/2025?grid=true) and [2026 (23)](https://msoeraiders.com/sports/mens-soccer/schedule/2026). No completed records were excluded. Postseason matches and overtime goals count. A tie decided by penalties is a draw, with shootout kicks excluded.

A win is labeled 1 and a draw or loss is labeled 0. Features include venue and averages for wins, goals scored and goals conceded over up to five earlier games that season. The first match has missing form values, which BigQuery ML imputes. [Feature preparation](prepare.py) · [Training SQL](sql/train.sql) · [Evaluation SQL](sql/evaluate.sql)

</details>

<details>
<summary>Private Google Cloud setup, training and demo commands</summary>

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

The VM runs the same compose.yaml with compose.gce.yaml to select the prebuilt image and restart containers on boot. For a fresh deployment, build soccer-gce-app:v1 for linux/amd64, pull postgres:16 and locustio/locust:2.32.10 for that platform, and create a docker save archive. In this deployment the VM fetched that archive via Private Google Access from a temporary private regional bucket with object-viewer access for the runtime identity. The archive and the Linux x86_64 Compose v2 standalone binary were SHA-256 verified. Transfer the Compose binary, both Compose files, dashboard.py, init.sql, data/, locustfile.py and results/api-*_stats.csv to the VM. Preserve the results/ directory for the Usage page. On the VM, docker load the image archive, install the Compose binary at /var/lib/docker/soccer-compose, and create a private .env with POSTGRES_PASSWORD, ADMIN_KEY and GOOGLE_CLOUD_PROJECT=msoe-soccer-dashboard. From the transferred project directory run:

```sh
sudo /var/lib/docker/soccer-compose -p soccer -f compose.yaml -f compose.gce.yaml up -d --no-build --pull never
```

To use the private deployment after a shutdown, start the instance and forward port 8502 on your workstation. Port 8501 remains available to your local dashboard. Open http://127.0.0.1:8502 while the SSH session is active.

```sh
gcloud compute instances start soccer-dashboard --project=msoe-soccer-dashboard --zone=us-central1-a
gcloud compute ssh soccer-dashboard --project=msoe-soccer-dashboard --zone=us-central1-a --tunnel-through-iap -- -N -L 127.0.0.1:8502:127.0.0.1:8501
```

After a demo, stop the VM with `gcloud compute instances stop soccer-dashboard --project=msoe-soccer-dashboard --zone=us-central1-a`. Stopping the VM ends running compute charges. The boot disk, datasets and model are retained.

</details>
