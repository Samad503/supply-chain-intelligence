# Supply Chain Intelligence

An analytics and machine-learning project for understanding e-commerce operations, predicting delivery risk, forecasting product demand, and evaluating inventory replenishment policies. The project combines Brazilian Olist order data with Walmart M5 retail sales data.

## Project contents

- `notebooks/` — a nine-notebook workflow covering data understanding, cleaning, exploratory and statistical analysis, delivery prediction, demand forecasting, inventory optimization, MLflow tracking, and local deployment.
- `sql/` — PostgreSQL schemas, staging tables, analytical views, business analysis queries, and data-quality checks.
- `src/ingestion/database.py` — PostgreSQL connection configuration and Olist CSV loading.
- `Frontend/` — a FastAPI service, Streamlit dashboard, and launcher for local predictions and inventory planning.
- `data/`, `models/`, and local MLflow outputs — input and generated artifacts; these are excluded from Git.

## Setup

Use Python and create a virtual environment from the repository root:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Place the Olist CSV files in `data/raw/olist/` and the Walmart M5 files in `data/raw/walmart/`. The notebooks create processed data and model artifacts under `data/processed/` and `models/`; those local outputs are required by the deployment notebook and frontend but are not committed.

## PostgreSQL ingestion and analytics

Set these variables in a local, untracked `.env` file when using PostgreSQL:

```text
DB_USER=
DB_PASSWORD=
DB_HOST=localhost
DB_PORT=5432
DB_NAME=
```

Connect to the target database, run `sql/01_create_schemas.sql`, load the Olist CSVs into the `raw` schema with `src/ingestion/database.py`, then run SQL scripts `02` through `05` in order. The loader replaces its target raw tables, so load raw data before creating dependent views.

## Notebooks

Run notebooks in numeric order from `notebooks/`. They cover the analysis and model workflows; notebooks `05`–`08` produce artifacts used by the local deployment.

## Local dashboard and API

After generating the required processed data and model artifacts, start both services from the repository root:

```powershell
python Frontend\launch.py
```

The launcher serves the dashboard at <http://127.0.0.1:8501> and the API documentation at <http://127.0.0.1:8000/docs>. The API requires the processed datasets and model bundles produced by the project notebooks.

## Data and credentials

Do not commit credentials or local datasets, model bundles, Python caches, or generated MLflow runs. The repository `.gitignore` excludes these files.
