import re

import pandas as pd

from database.connection import DatabaseManager
from database.query_executor import QueryExecutor
from database.schema_inspector import SchemaInspector


def analyse_records(records: list[dict], columns: list[str], question: str) -> dict:
    if not records:
        return {
            "summary": {"record_count": 0},
            "chart": None,
            "recommendations": [],
            "dataframe_columns": columns,
        }

    frame = pd.DataFrame(records)
    numeric = frame.select_dtypes(include="number")
    metric_columns = [column for column in numeric.columns if _is_metric_column(column)]
    numeric_metrics = numeric[metric_columns]
    summary = {"record_count": int(len(frame))}
    for column in numeric_metrics.columns:
        values = numeric_metrics[column].dropna()
        if not values.empty:
            summary[f"{column}_sum"] = float(values.sum())
            summary[f"{column}_average"] = float(values.mean())

    chart = _choose_visualization(frame, numeric_metrics, question)
    return {
        "summary": summary,
        "chart": chart,
        "recommendations": [],
        "dataframe_columns": list(frame.columns),
    }


def detect_database_anomalies(
    database: DatabaseManager,
    inspector: SchemaInspector,
    max_rows: int = 500,
) -> dict:
    tables = inspector.schema()["tables"]
    allowed_tables = {table["name"] for table in tables}
    executor = QueryExecutor(database, allowed_tables, max_rows)
    anomalies = []
    scanned_columns = 0

    for table in tables:
        primary_key = next(
            (column["name"] for column in table["columns"] if column["primary_key"]),
            "rowid",
        )
        for column in table["columns"]:
            if not _is_numeric_column(column["type"]) or re.search(r"(^id$|_id$)", column["name"], re.I):
                continue
            scanned_columns += 1
            sql = (
                f"SELECT {_quote_identifier(primary_key)} AS record_id, "
                f"{_quote_identifier(column['name'])} AS value "
                f"FROM {_quote_identifier(table['name'])}"
            )
            execution = executor.execute(sql)
            if execution["status"] != "success":
                raise RuntimeError(
                    f'Anomaly scan failed for {table["name"]}.{column["name"]}: '
                    f'{execution.get("error") or execution.get("validation")}'
                )

            frame = pd.DataFrame(execution["records"])
            values = pd.to_numeric(frame.get("value"), errors="coerce").dropna()
            if len(values) < 4:
                continue
            first_quartile = float(values.quantile(0.25))
            third_quartile = float(values.quantile(0.75))
            interquartile_range = third_quartile - first_quartile
            lower_bound = first_quartile - 1.5 * interquartile_range
            upper_bound = third_quartile + 1.5 * interquartile_range
            outlier_mask = (values < lower_bound) | (values > upper_bound)
            outlier_indices = set(values.index[outlier_mask])
            if not outlier_indices:
                continue

            outlier_rows = []
            for index in sorted(outlier_indices):
                record_id = frame.loc[index, "record_id"]
                if hasattr(record_id, "item"):
                    record_id = record_id.item()
                outlier_rows.append({
                    "record_id": record_id,
                    "value": float(values.loc[index]),
                })
            anomalies.append({
                "table": table["name"],
                "column": column["name"],
                "method": "1.5xIQR outlier rule",
                "outlier_count": len(outlier_rows),
                "sampled_rows": int(len(frame)),
                "non_null_rows": int(len(values)),
                "total_rows": table["row_count"],
                "coverage_complete": len(frame) >= table["row_count"],
                "lower_bound": round(lower_bound, 4),
                "upper_bound": round(upper_bound, 4),
                "sample_records": outlier_rows[:20],
            })

    anomalies.sort(key=lambda item: (-item["outlier_count"], item["table"], item["column"]))
    return {
        "method": "Values outside 1.5 times the interquartile range",
        "anomalies": anomalies,
        "columns_scanned": scanned_columns,
        "row_limit": max_rows,
        "coverage_note": (
            "Each result reports its sampled and total row counts. A result is complete only "
            "when the entire table was evaluated."
        ),
    }


def _choose_visualization(frame: pd.DataFrame, numeric: pd.DataFrame, question: str) -> dict | None:
    if numeric.empty:
        return None

    if len(frame) == 1:
        return {
            "type": "kpi",
            "metrics": [
                {"label": column, "value": float(numeric.iloc[0][column])}
                for column in numeric.columns
            ],
        }

    categories = [
        name for name in frame.columns
        if not pd.api.types.is_numeric_dtype(frame[name])
        and frame[name].nunique(dropna=True) > 1
    ]
    lower_question = question.lower()
    period = next(
        (
            name for name in frame.columns
            if re.search(r"(^|_)(academic_year|year|date|month|semester|term|period)(_|$)", name, re.I)
        ),
        None,
    )
    value = next(
        (
            name for name in numeric.columns
            if name != period and not re.search(r"(^id$|_id$)", name, re.I)
        ),
        None,
    )
    if value is None:
        return {"type": "table", "title": "Comparison results"}

    if period:
        series = next((name for name in categories if name != period), None)
        return {
            "type": "line",
            "x": period,
            "y": value,
            **({"series": series} if series else {}),
        }

    category = categories[0] if categories else None
    if category is None:
        return {"type": "table", "title": "Comparison results"}

    if (
        len(frame) <= 6
        and (frame[value].dropna() >= 0).all()
        and re.search(r"\b(distribution|share|proportion|breakdown|composition)\b", lower_question)
    ):
        return {"type": "pie", "x": category, "y": value}

    if re.search(r"\b(compare|comparison|versus| vs\.?)\b", lower_question) and len(numeric.columns) > 1:
        return {"type": "table", "title": "Comparison results"}
    return {"type": "bar", "x": category, "y": value}


def _is_numeric_column(column_type: str) -> bool:
    return any(
        kind in (column_type or "").upper()
        for kind in ("INT", "REAL", "NUM", "DEC", "FLOAT", "DOUBLE")
    )


def _is_metric_column(column: str) -> bool:
    return not re.search(
        r"(^id$|_id$|^rowid$|(^|_)(academic_year|year|date|month|semester|term|period)(_|$))",
        column,
        re.I,
    )


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'
