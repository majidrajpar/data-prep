"""FastAPI page for mapping a CSV onto a data-type catalog and downloading the prep files."""

from __future__ import annotations

import io
import json
import re
import shutil
import time
import uuid
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

from catalog import CatalogError, load_types
from cleaner import PrepareError, prepare

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TYPES_DIR = BASE_DIR / "types"
RUNS_DIR = BASE_DIR / "output" / "runs"
RUNS_DIR.mkdir(parents=True, exist_ok=True)

RUN_ID_RE = re.compile(r"^[a-f0-9]{10}$")
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
DOWNLOADS = {"clean.csv", "prep_log.csv", "quarantine.csv"}

TYPE_CATALOG: dict[str, dict] = {}


def reload_types(directory: Path | None = None) -> dict[str, dict]:
    global TYPE_CATALOG
    TYPE_CATALOG = load_types(directory or TYPES_DIR)
    return TYPE_CATALOG


def _prune_old_runs(max_runs: int = 10, max_age_hours: int = 24) -> None:
    now = time.time()
    cutoff = now - (max_age_hours * 3600)
    run_dirs = sorted(
        [path for path in RUNS_DIR.iterdir() if path.is_dir()],
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for index, run_dir in enumerate(run_dirs):
        if index >= max_runs or run_dir.stat().st_mtime < cutoff:
            shutil.rmtree(run_dir, ignore_errors=True)


def _excel_safe(frame: pd.DataFrame) -> pd.DataFrame:
    """Stop a cell that Excel would execute, without changing a real negative number."""

    def cell(value: object) -> object:
        text = "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)
        if text.startswith(("=", "+", "@")):
            return "'" + text
        if text.startswith("-") and _parse_number(text) is None:
            return "'" + text
        return value

    return frame.map(cell)


def _parse_number(text: str) -> float | None:
    try:
        float(text)
    except ValueError:
        return None
    return 0.0


def _read_csv(payload: bytes) -> pd.DataFrame:
    if not payload.strip():
        raise PrepareError("The file is empty")
    last_error: Exception | None = None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return pd.read_csv(io.BytesIO(payload), dtype=str, encoding=encoding, keep_default_na=False)
        except Exception as exc:  # noqa: BLE001 — try the next encoding
            last_error = exc
    raise PrepareError(f"The file could not be read as CSV: {last_error}")


app = FastAPI(title="Data Prep")
reload_types()


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "types": len(TYPE_CATALOG)}


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/api/types")
def list_types() -> list[dict]:
    public = []
    for spec in TYPE_CATALOG.values():
        public.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "key": spec["key"],
                "labels": [
                    {
                        "name": label["name"],
                        "meaning": label["meaning"],
                        "required": label["required"],
                        "kind": label["kind"],
                    }
                    for label in spec["labels"]
                ],
            }
        )
    return public


@app.post("/api/preview")
async def preview(file: UploadFile = File(...)) -> dict:
    payload = await file.read()
    if len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 50 MB")
    try:
        frame = _read_csv(payload)
    except PrepareError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sample = frame.head(5).to_dict(orient="records")
    return {"headers": list(frame.columns), "sample": sample, "row_count": int(len(frame))}


@app.post("/api/prepare")
async def prepare_upload(
    type_id: str = Form(...),
    mapping: str = Form(...),
    file: UploadFile = File(...),
) -> dict:
    spec = TYPE_CATALOG.get(type_id)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"Unknown data type '{type_id}'")
    try:
        parsed_mapping = json.loads(mapping)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Mapping is not valid JSON") from exc
    if not isinstance(parsed_mapping, dict):
        raise HTTPException(status_code=400, detail="Mapping must be an object of label to column")
    payload = await file.read()
    if len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 50 MB")
    try:
        frame = _read_csv(payload)
        result = prepare(frame, spec, {str(k): str(v) for k, v in parsed_mapping.items()})
    except PrepareError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    _prune_old_runs()
    run_id = uuid.uuid4().hex[:10]
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    _excel_safe(result["clean"]).to_csv(run_dir / "clean.csv", index=False)
    _excel_safe(result["log"]).to_csv(run_dir / "prep_log.csv", index=False)
    _excel_safe(result["quarantine"]).to_csv(run_dir / "quarantine.csv", index=False)
    reasons = result["quarantine"]["reason"].value_counts().to_dict() if len(result["quarantine"]) else {}
    result["summary"]["reasons"] = {str(key): int(value) for key, value in reasons.items()}
    return {
        "run_id": run_id,
        "summary": result["summary"],
        "clean_preview": result["clean"].head(5).to_dict(orient="records"),
        "quarantine_preview": result["quarantine"].head(5).to_dict(orient="records"),
        "downloads": {
            name: f"/api/runs/{run_id}/{name}" for name in ("clean.csv", "prep_log.csv", "quarantine.csv")
        },
    }


@app.get("/api/runs/{run_id}/{filename}")
def download(run_id: str, filename: str) -> FileResponse:
    if not RUN_ID_RE.fullmatch(run_id) or filename not in DOWNLOADS:
        raise HTTPException(status_code=404, detail="Run file not found")
    path = RUNS_DIR / run_id / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Run file not found")
    return FileResponse(path, filename=filename, media_type="text/csv")
