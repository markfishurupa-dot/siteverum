"""Authenticated Privacy Protection status, photo review and media endpoints."""
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from module_processing import contracts as c, privacy
from privacy_images import MODULE, clip, open_photo, render, save_jpeg
from runtime import connect

router = APIRouter(prefix="/api/v2")
HEADERS = {"Cache-Control": "private, no-store"}
SURVEY_QUERY = """SELECT id,privacy_auto,privacy_module,source_revision
                  FROM surveys WHERE id=%s AND NOT deleted"""


class AutoConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    generation: UUID
    action: Literal["add", "update", "remove", "regenerate", "approve", "reject", "reprocess"]
    mask: UUID | None = None
    kind: Literal["face", "license_plate"] | None = None
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)


@router.get("/privacy/status")
def status():
    with connect() as db:
        package = privacy.package_for(db)
        counts = db.execute("""SELECT count(*) AS surveys,
            count(*) FILTER (WHERE privacy_module=%s) AS privacy_surveys,
            count(*) FILTER (WHERE EXISTS (
                SELECT 1 FROM jobs j JOIN privacy_photos p ON p.source_job=j.id
                WHERE j.survey=s.id AND j.source_revision=s.source_revision AND p.output_id IS NOT NULL
            )) AS processed_surveys FROM surveys s WHERE NOT deleted""",
                            (MODULE,)).fetchone()
    model = package["manifest"].get("model") if package else None
    return {**counts, "enabled": bool(package), "version": package["version"] if package else None,
            "model": model, "available": bool(model and privacy.available_model(model)),
            "settings": package["manifest"]["parameters"] if package else {}}


@router.put("/surveys/{survey}/privacy/automatic")
def automatic(survey: UUID, data: AutoConfig):
    with connect() as db:
        row = db.execute(SURVEY_QUERY + " FOR UPDATE", (survey,)).fetchone()
        if not row:
            raise HTTPException(404, "Survey not found")
        if data.enabled:
            if privacy.package_for(db) is None:
                raise HTTPException(409, "Install and enable Privacy Protection first")
            db.execute("""UPDATE surveys SET privacy_auto=true,
                          published=CASE WHEN privacy_module IS DISTINCT FROM %s THEN false ELSE published END,
                          published_derivative_run=NULL,privacy_module=%s WHERE id=%s""", (MODULE, MODULE, survey))
        else:
            db.execute("UPDATE surveys SET privacy_auto=false WHERE id=%s", (survey,))
    return {"enabled": data.enabled}


def current_job(db, survey):
    row = db.execute("""SELECT j.id FROM jobs j JOIN surveys s ON s.id=j.survey
        WHERE s.id=%s AND NOT s.deleted AND j.source_revision=s.source_revision AND j.state='completed'
        ORDER BY j.created DESC,j.id DESC LIMIT 1""", (survey,)).fetchone()
    if not row:
        raise HTTPException(404, "No processed run for the current survey sources")
    return row["id"]


def photo_row(db, survey, job, sequence):
    row = db.execute("""SELECT f.properties,p.* FROM jobs j JOIN surveys s ON s.id=j.survey
       JOIN frames f ON f.job=j.id LEFT JOIN privacy_photos p ON p.source_job=f.job AND p.sequence=f.sequence
       WHERE s.id=%s AND NOT s.deleted AND j.id=%s AND j.state='completed' AND f.sequence=%s""",
                     (survey, job, sequence)).fetchone()
    if not row:
        raise HTTPException(404, "Photo not found")
    return row


def details(row):
    if not row.get("state"):
        return {"state": "unprocessed", "boxes": [], "properties": row["properties"]}
    return {"state": row["state"], "boxes": privacy.masks(row), "generation": row["generation"],
            "width": row["width"], "height": row["height"], "settings": row["settings"], "run": row["run"],
            "updated": row["updated"], "properties": row["properties"], "error": row["error"],
            "has_output": bool(row["output_id"]), "output_id": row["output_id"],
            "manifest_version": 1, "source_sha256": row["source_sha"],
            "manual": bool(row["manual"] or row["suppressed"]),
            "class_coverage": [name for name, enabled in zip(privacy.CLASSES,
                              [row["settings"]["faces"], row["settings"]["plates"]]) if enabled]}


@router.get("/surveys/{survey}/privacy/photos")
def gallery(survey: UUID, offset: int = Query(0, ge=0, le=20000), limit: int = Query(100, ge=1, le=1000),
            filter: Literal["all", "pending", "approved", "empty", "face", "license_plate",
                            "low", "manual", "failed", "rejected", "reprocess", "unprocessed"] = "all"):
    with connect() as db:
        survey_row = db.execute(SURVEY_QUERY, (survey,)).fetchone()
        if not survey_row:
            raise HTTPException(404, "Survey not found")
        job = current_job(db, survey)
        rows = db.execute("""SELECT f.sequence,f.properties,ST_X(f.geom) AS lon,ST_Y(f.geom) AS lat,
             p.state,p.automatic,p.manual,p.suppressed,p.output_id
             FROM frames f LEFT JOIN privacy_photos p ON p.source_job=f.job AND p.sequence=f.sequence
             WHERE f.job=%s ORDER BY f.sequence LIMIT 20001""", (job,)).fetchall()
    photos = []
    statistics = dict(total=len(rows), unprocessed=0, pending=0, approved=0, rejected=0, failed=0,
                      reprocess=0, faces=0, license_plates=0)
    for row in rows:
        state = row["state"] or "unprocessed"
        statistics[state] += 1
        boxes = privacy.masks(row) if row["state"] else []
        faces = sum(item["class"] == "face" for item in boxes)
        plates = len(boxes) - faces
        statistics["faces"] += faces
        statistics["license_plates"] += plates
        match = {"empty": state not in ("unprocessed", "failed") and not boxes, "face": faces > 0,
                 "license_plate": plates > 0, "low": any(box["confidence"] is not None and
                 box["confidence"] < 0.35 for box in boxes), "manual": bool(row["manual"] or row["suppressed"])}
        if filter in ("all", state) or match.get(filter):
            photos.append({"sequence": row["sequence"], "state": state, "lon": row["lon"], "lat": row["lat"],
                           "faces": faces, "plates": plates, "has_output": bool(row["output_id"])})
    return {"job": job, "statistics": statistics, "matched": len(photos), "photos": photos[offset:offset+limit],
            "automatic": survey_row["privacy_auto"], "required": survey_row["privacy_module"] == MODULE}


@router.get("/surveys/{survey}/privacy/{job}/photos/{sequence}")
def photo(survey: UUID, job: UUID, sequence: int):
    with connect() as db:
        return details(photo_row(db, survey, job, sequence))


@router.get("/surveys/{survey}/privacy/{job}/photos/{sequence}/{image}")
def media(survey: UUID, job: UUID, sequence: int, image: Literal["original", "protected"]):
    with connect() as db:
        row = photo_row(db, survey, job, sequence)
        source = privacy.original_path(survey, job, row["properties"]["image_path"])
        path = source if image == "original" else privacy.variant(survey, job, row, source)
        return FileResponse(path, media_type="image/jpeg", headers=HEADERS)


def edit_masks(row, data):
    selected = next((box for box in privacy.masks(row) if box["id"] == str(data.mask)), None)
    if data.action in ("remove", "update"):
        if not selected:
            raise HTTPException(404, "Privacy mask not found")
        if selected["source"] == "automatic":
            row["suppressed"].append(selected)
        else:
            row["manual"].remove(selected)
    if data.action in ("add", "update"):
        if data.kind is None or data.bbox is None:
            raise HTTPException(422, "Provide a class and pixel coordinates")
        width, height = row["width"], row["height"]
        try:
            box = clip(data.bbox, width, height)
        except ValueError as exc:
            raise HTTPException(422, "Invalid mask coordinates") from exc
        if (min(data.bbox) < 0 or data.bbox[2] > width or data.bbox[3] > height or
                box[0] >= box[2] or box[1] >= box[3]):
            raise HTTPException(422, "Mask must fit within the photo")
        now = datetime.now(timezone.utc).isoformat()
        row["manual"].append({"id": selected["id"] if selected else str(uuid4()), "class": data.kind,
                              "bbox": list(box), "confidence": None, "source": "manual", "updated": now,
                              "created": selected["created"] if selected else now, "run": str(row["run"])})
    if len(row["manual"]) > 3000 or len(row["suppressed"]) > 6000:
        raise HTTPException(422, "Photo mask limit exceeded")


@router.patch("/surveys/{survey}/privacy/{job}/photos/{sequence}")
def review(survey: UUID, job: UUID, sequence: int, data: Review):
    with connect() as db:
        survey_row = db.execute(SURVEY_QUERY + " FOR UPDATE", (survey,)).fetchone()
        if not survey_row or job != current_job(db, survey):
            raise HTTPException(409, "Select a photo from the current survey run")
        if db.execute("""SELECT 1 FROM module_runs WHERE survey=%s AND module_id=%s
                      AND state IN ('queued','running')""", (survey, MODULE)).fetchone():
            raise HTTPException(409, "Wait for the active Privacy Protection run to finish")
        row = photo_row(db, survey, job, sequence)
        if row.get("generation") != data.generation:
            raise HTTPException(409, "Review has changed. Reload the photo.")
        source = privacy.original_path(survey, job, row["properties"]["image_path"])
        state, identity = "pending", uuid4()
        if data.action == "approve":
            if row["state"] in ("failed", "reprocess") or not all(row["settings"][key] for key in ("faces", "plates")):
                raise HTTPException(409, "Process both privacy classes before approval")
            privacy.variant(survey, job, row, source)
            state = "approved"
        elif data.action in ("reject", "reprocess"):
            state = {"reject": "rejected", "reprocess": "reprocess"}[data.action]
        else:
            if not row["width"] or row["state"] in ("failed", "reprocess") or c.digest(source) != row["source_sha"]:
                raise HTTPException(409, "Process the photo first")
            with open_photo(source) as photo:
                if photo.size != (row["width"], row["height"]):
                    raise HTTPException(409, "Source dimensions changed. Manual masks need reconciliation.")
                edit_masks(row, data)
                with render(photo, privacy.masks(row), row["settings"]) as output:
                    row["output_sha"] = save_jpeg(output, privacy.output_dir(survey, job) / f"{identity}.jpg")
                row["output_id"] = identity
                row["source_sha"] = c.digest(source)
        saved = db.execute("""UPDATE privacy_photos SET state=%s,generation=%s,updated=now(),
             output_id=%s,output_sha=%s,source_sha=%s,manual=%s,suppressed=%s,
             error=CASE WHEN %s IN ('pending','approved') THEN NULL ELSE error END
             WHERE source_job=%s AND sequence=%s RETURNING *""",
                           (state, identity, row["output_id"], row["output_sha"], row["source_sha"],
                            Jsonb(row["manual"]), Jsonb(row["suppressed"]), state, job, sequence)).fetchone()
        return details({**saved, "properties": row["properties"]})
