import pandas as pd


def analyse_records(records: list[dict], columns: list[str], question: str) -> dict:
    if not records:
        return {"summary": {"record_count": 0}, "chart": None}
    frame = pd.DataFrame(records)
    numeric = frame.select_dtypes(include="number")
    summary = {"record_count": int(len(frame))}
    for column in numeric.columns:
        summary[f"{column}_sum"] = float(numeric[column].sum())
        summary[f"{column}_average"] = float(numeric[column].mean())
    chart = None
    if len(frame.columns) >= 2:
        category = next((c for c in frame.columns if frame[c].dtype == "object"), None)
        value = next((c for c in numeric.columns), None)
        if category and value:
            chart = {"type": "bar", "x": category, "y": value}
    return {"summary": summary, "chart": chart, "dataframe_columns": list(frame.columns)}
