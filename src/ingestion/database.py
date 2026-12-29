import os
from pathlib import Path

from dotenv import load_dotenv
import pandas as pd
from sqlalchemy import URL, create_engine

load_dotenv()


def get_database_url() -> URL:
    required = ("DB_USER", "DB_PASSWORD", "DB_HOST", "DB_NAME")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise RuntimeError(
            "Missing required database environment variables: "
            + ", ".join(missing)
        )

    try:
        port = int(os.getenv("DB_PORT", "5432"))
    except ValueError as exc:
        raise RuntimeError("DB_PORT must be an integer") from exc

    return URL.create(
        drivername="postgresql+psycopg2",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=port,
        database=os.environ["DB_NAME"],
    )


try:
    engine = create_engine(get_database_url())
except RuntimeError:
    engine = None


def get_engine():
    global engine
    if engine is None:
        engine = create_engine(get_database_url())
    return engine


def load_olist_data(folder: Path | str | None = None) -> list[str]:
    if folder is None:
        folder = Path(__file__).resolve().parents[2] / "data" / "raw" / "olist"
    else:
        folder = Path(folder)

    loaded_tables = []
    for csv_file in sorted(folder.glob("*.csv")):
        table_name = (
            csv_file.stem
            .replace("olist_", "")
            .replace("_dataset", "")
        )
        df = pd.read_csv(csv_file)
        df.to_sql(
            name=table_name,
            con=get_engine(),
            schema="raw",
            if_exists="replace",
            index=False,
            chunksize=5000,
        )
        loaded_tables.append(table_name)
        print(f"Loaded {table_name}: {len(df)} rows")

    return loaded_tables


if __name__ == "__main__":
    load_olist_data()

