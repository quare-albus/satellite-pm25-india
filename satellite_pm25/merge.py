import argparse
import logging
from pathlib import Path

import duckdb

LOGGER = logging.getLogger("pm25.merge")


def build_dataset(root: Path) -> Path:
    root = root.resolve()
    processed = root / "data" / "processed"
    paths = {
        "era5": processed / "daily" / "era5_data.parquet",
        "era5_surf": processed / "daily" / "era5_surf_data.parquet",
        "aod": processed / "daily" / "aod_data.parquet",
        "cpcb": processed / "cpcb_data.parquet",
        "population": processed / "pd" / "pd.parquet",
        "stations": processed / "Valid_Stations.csv",
        "topography": processed / "station_elevations.csv",
    }

    missing = [str(path) for path in paths.values() if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "Required pipeline inputs are missing:\n- " + "\n- ".join(missing)
        )

    output = processed / "final" / "master_dataset.parquet"
    output.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(database=":memory:")
    try:
        for name, path in paths.items():
            table = name
            if path.suffix.lower() == ".csv":
                con.execute(
                    f"CREATE TABLE {table} AS SELECT * FROM read_csv_auto(?)",
                    [str(path)],
                )
            else:
                con.execute(
                    f"CREATE TABLE {table} AS SELECT * FROM read_parquet(?)",
                    [str(path)],
                )

        cpcb_columns = {
            column.lower().replace(".", "").replace("_", "")
            for column in con.execute("DESCRIBE cpcb").fetchdf()["column_name"]
        }
        if "pm25" in cpcb_columns:
            cpcb_column = next(
                column
                for column in con.execute("DESCRIBE cpcb").fetchdf()["column_name"]
                if column.lower().replace(".", "").replace("_", "") == "pm25"
            )
            cpcb_target = f'c."{cpcb_column}"'
        else:
            raise ValueError("CPCB input must contain a PM2.5 or pm25 column")

        def station_column(table: str) -> str:
            columns = con.execute(f"DESCRIBE {table}").fetchdf()["column_name"]
            for column in columns:
                if column.lower().replace("_", "") in {"stationid"}:
                    return str(column)
            raise ValueError(f"{table} input must contain a Station_Id column")

        def available_columns(table: str) -> set[str]:
            return set(
                str(column)
                for column in con.execute(f"DESCRIBE {table}").fetchdf()["column_name"]
            )

        stations_id = station_column("stations")
        topo_id = station_column("topography")
        population_id = station_column("population")
        era5_columns = available_columns("era5")
        era5_surf_columns = available_columns("era5_surf")

        era5_features = [
            f"e.{column}"
            for column in ["t2m", "u10", "v10", "sp", "blh", "tcc", "d2m", "skt"]
            if column in era5_columns
        ]
        surf_features = [
            f"s.{column}"
            for column in ["ssrd", "e", "tp"]
            if column in era5_surf_columns
        ]
        if not era5_features:
            raise ValueError("ERA5 input does not contain any supported feature columns")

        era5_select = ", ".join(era5_features)
        surf_select = ", ".join(surf_features)
        surf_select_sql = f", {surf_select}" if surf_select else ""
        cpcb_columns = available_columns("cpcb")
        if "date" in cpcb_columns:
            cpcb_date = 'c."date"'
        elif "time" in cpcb_columns:
            cpcb_date = 'c."time"'
        else:
            raise ValueError("CPCB input must contain date or time column")

        con.execute(
            f"""
            CREATE TABLE master_dataset AS
            SELECT
                e.Station_Id,
                e.date,
                {era5_select},
                a.AOD,
                {cpcb_target} AS pm25,
                l.latitude, l.longitude,
                t.Elevation,
                p.Population_Density{surf_select_sql}
            FROM era5 e
            INNER JOIN aod a
              ON e.Station_Id = a.Station_Id AND e.date = CAST(a.date AS DATE)
            INNER JOIN cpcb c
              ON e.Station_Id = c.Station_Id
             AND e.date = CAST({cpcb_date} AS DATE)
            INNER JOIN era5_surf s
              ON e.Station_Id = s.Station_Id AND e.date = CAST(s.date AS DATE)
            LEFT JOIN stations l
              ON e.Station_Id = l."{stations_id}"
            LEFT JOIN topography t
              ON e.Station_Id = t."{topo_id}"
            LEFT JOIN population p
              ON e.Station_Id = p."{population_id}"
            """
        )

        row_count = con.execute(
            "SELECT COUNT(*) FROM master_dataset"
        ).fetchone()[0]
        if row_count == 0:
            raise RuntimeError("Merge produced zero rows")

        con.execute(
            "COPY master_dataset TO ? (FORMAT PARQUET)",
            [str(output)],
        )
    finally:
        con.close()

    LOGGER.info("Created %s with %d rows", output, row_count)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge processed PM2.5 pipeline inputs")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    print(build_dataset(args.root))


if __name__ == "__main__":
    main()
