"""Privacy photo persistence, rendering and fail-closed image resolution."""
import hashlib
import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from PIL import Image

from module_processing import contracts as c
from privacy_images import CLASSES, MODULE, clip, iou, open_photo, render, save_jpeg, settings
from runtime import run_path


def signature(run):
    config = {key: value for key, value in run["configuration"].items() if key != "reprocess"}
    return hashlib.sha256(json.dumps([run["version"], run["sha256"], config], sort_keys=True).encode()).hexdigest()


def rows_for_job(db, job, selection=None):
    return db.execute("""SELECT f.sequence,f.properties,ST_X(f.geom) AS lon,ST_Y(f.geom) AS lat
        FROM frames f WHERE f.job=%s AND (%s::integer[] IS NULL OR f.sequence=ANY(%s))
        ORDER BY f.sequence LIMIT 20001""", (job, selection, selection)).fetchall()


def stage_frames(db, run):
    if not run["configuration"]["reprocess"]:
        previous = db.execute("SELECT * FROM privacy_photos WHERE source_job=%s", (run["source_job"],)).fetchall()
        return {row["sequence"]: row for row in previous if row["signature"] == signature(run)
                and row["state"] in ("approved", "pending", "rejected")}
    return {}


def masks(row):
    return [box for box in row["automatic"] if not any(
        box["class"] == old["class"] and iou(box["bbox"], old["bbox"]) >= 0.4 for old in row["suppressed"]
    )] + row["manual"]


def output_dir(survey, job):
    return run_path(survey, job).parent.parent / "privacy" / str(job)


def original_path(survey, job, image):
    if not c.matches(c.PHOTO, image):
        raise HTTPException(404, "Unknown photo")
    path = run_path(survey, job) / image
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
        raise HTTPException(404, "Original photo unavailable")
    return path


def variant(survey, job, row, original=None):
    if not row or not row["output_id"] or not row["output_sha"]:
        raise HTTPException(404, "Protected photo unavailable")
    path = output_dir(survey, job) / f"{row['output_id']}.jpg"
    try:
        if original is not None and c.digest(original) != row["source_sha"]:
            raise HTTPException(404, "Protected photo is stale")
        if path.is_file() and not path.is_symlink() and c.digest(path) == row["output_sha"]:
            return path
    except OSError as exc:
        raise HTTPException(404, "Protected photo unavailable") from exc
    raise HTTPException(404, "Protected photo unavailable")


def reusable(run, previous, checksum):
    if previous and checksum == previous["source_sha"]:
        try:
            variant(run["survey"], run["source_job"], previous)
        except HTTPException:
            return None
        boxes = masks(previous)
        return {"faces": sum(box["class"] == "face" for box in boxes),
                "license_plates": sum(box["class"] == "license_plate" for box in boxes)}
    return None


def checked_masks(boxes, width, height, model, run):
    c.require(isinstance(boxes, list) and len(boxes) <= 3000, "Invalid privacy detection inventory")
    now = datetime.now(timezone.utc).isoformat()
    output = []
    for box in boxes:
        c.require(isinstance(box, dict) and box.get("class") in CLASSES and
                  isinstance(box.get("bbox"), list) and all(c.number(v) for v in box["bbox"]) and
                  c.number(box.get("confidence")) and 0 <= box["confidence"] <= 1, "Invalid privacy detection")
        c.require(tuple(box["bbox"]) == clip(box["bbox"], width, height), "Detection outside photo")
        output.append({**box, "id": str(uuid4()), "source": "automatic", "created": now, "updated": now,
                       "model": model["name"], "model_version": model["revision"], "run": str(run)})
    return output


def register_photos(db, run, frames, result, inventory):
    survey, job = run["survey"], run["source_job"]
    # API writes and activation serialize on this survey row.
    db.execute("SELECT id FROM surveys WHERE id=%s FOR UPDATE", (survey,))
    derivatives = {item["sequence"]: item for item in result.get("derivatives", [])}
    config = settings(run["configuration"])
    for sequence, frame in frames.items():
        if frame.get("privacy_reuse"):
            continue
        identity = uuid4()
        previous = db.execute("SELECT * FROM privacy_photos WHERE source_job=%s AND sequence=%s",
                              (job, sequence)).fetchone()
        carried = previous
        if carried is None and frame["sha256"]:
            carried = db.execute("""SELECT p.manual,p.suppressed FROM privacy_photos p
                JOIN frames f ON f.job=p.source_job AND f.sequence=p.sequence
                JOIN jobs j ON j.id=p.source_job WHERE j.survey=%s AND p.source_sha=%s
                AND f.properties->>'source_frame_index'=%s AND f.properties->>'requested_ms'=%s
                AND COALESCE(f.properties->>'recording_number','1')=%s
                AND (p.manual<>'[]'::jsonb OR p.suppressed<>'[]'::jsonb)
                ORDER BY p.updated DESC LIMIT 1""",
                (survey, frame["sha256"], str(frame.get("source_frame_index")),
                 str(frame.get("requested_ms")), str(frame.get("recording_number", 1)))).fetchone()
        manual = carried["manual"] if carried else []
        suppressed = carried["suppressed"] if carried else []
        photo = derivatives.get(sequence)
        if not photo:
            db.execute("""INSERT INTO privacy_photos(source_job,sequence,run,source_sha,signature,settings,state,error,generation)
                VALUES (%s,%s,%s,%s,%s,%s,'failed','Photo could not be processed',%s)
                ON CONFLICT (source_job,sequence) DO UPDATE SET run=excluded.run,state='failed',
                  output_id=NULL,output_sha=NULL,error=excluded.error,generation=excluded.generation,updated=now()""",
                       (job, sequence, run["id"], frame["sha256"], signature(run), Jsonb(config), identity))
            continue
        meta = photo["metadata"]
        width, height = meta["width"], meta["height"]
        if previous and previous["source_sha"] != frame["sha256"]:
            # Redetect on changed pixels. Prior suppressions must not hide new detections.
            suppressed = []
            if manual and (width, height) != (previous["width"], previous["height"]):
                scale = (width / previous["width"], height / previous["height"]) * 2
                timestamp = datetime.now(timezone.utc).isoformat()
                manual = [{**box, "bbox": list(clip([value * ratio for value, ratio in zip(box["bbox"], scale)],
                                                   width, height)), "updated": timestamp} for box in manual]
        original = original_path(survey, job, frame["image_path"])
        c.require(c.digest(original) == frame["sha256"], "Original changed while processing")
        with open_photo(original) as source:
            c.require(source.size == (width, height), "Protected image dimensions do not match source")
            automatic = checked_masks(meta["boxes"], width, height, run["manifest"]["model"], run["id"])
            effective = masks(dict(automatic=automatic, manual=manual, suppressed=suppressed))
            if manual or suppressed:
                with render(source, effective, config) as protected:
                    checksum = save_jpeg(protected, output_dir(survey, job) / f"{identity}.jpg")
            else:
                target = output_dir(survey, job) / f"{identity}.jpg"
                with Image.open(inventory[photo["path"]][0]) as protected:
                    protected.load()
                    c.require(protected.size == source.size and not protected.getexif() and not protected.info.get("xmp"),
                              "Unexpected protected image dimensions or metadata")
                    checksum = save_jpeg_from_verified(inventory[photo["path"]], target)
        db.execute("""INSERT INTO privacy_photos(source_job,sequence,run,source_sha,signature,width,height,automatic,
                   manual,suppressed,settings,output_id,output_sha,state,generation)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending',%s)
            ON CONFLICT(source_job,sequence) DO UPDATE SET run=excluded.run,source_sha=excluded.source_sha,
            signature=excluded.signature,width=excluded.width,height=excluded.height,automatic=excluded.automatic,
            manual=excluded.manual,suppressed=excluded.suppressed,settings=excluded.settings,
            output_id=excluded.output_id,output_sha=excluded.output_sha,state='pending',
            error=NULL,generation=excluded.generation,updated=now()""",
                   (job, sequence, run["id"], frame["sha256"], signature(run), width, height, Jsonb(automatic),
                    Jsonb(manual), Jsonb(suppressed), Jsonb(config), identity, checksum, identity))


def save_jpeg_from_verified(artifact, target):
    import os

    source, checksum, _ = artifact
    target.parent.mkdir(exist_ok=True, parents=True)
    temporary = target.with_suffix(".tmp")
    try:
        os.link(source, temporary)
        c.require(c.digest(temporary) == checksum, "Protected image copy failed verification")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return checksum



def validate_config(config):
    numeric = ("tile_size", "tile_overlap", "face_confidence", "plate_confidence",
               "face_padding", "plate_padding", "strength")
    if any(config[key] < 0 and config[key] != -1 for key in numeric):
        raise HTTPException(422, "Use -1 for preset values or enter a nonnegative number")
    effective = settings(config)
    if min(effective["face_confidence"], effective["plate_confidence"]) < 0.01:
        raise HTTPException(422, "Confidence thresholds must be at least 0.01")
    tile, overlap = effective["tile_size"], effective["tile_overlap"]
    if (tile and (tile < 640 or overlap > tile // 2)) or not (config["faces"] or config["plates"]):
        raise HTTPException(422, "Enable a detection class. Tiles need at least 640 pixels and at most 50% overlap.")


def available_model(model):
    from module_processing.storage import MODELS

    try:
        path = MODELS / c.relative(model["path"])
        return (path.is_file() and path.stat().st_size == model["bytes"] and
                c.digest(path) == model["sha256"])
    except (OSError, KeyError, c.ContractError):
        return False


def package_for(db):
    return db.execute("""SELECT * FROM modules WHERE module_id=%s AND enabled
                        ORDER BY installed DESC,version DESC LIMIT 1""", (MODULE,)).fetchone()


def queue(db, survey, revision, package, config, selection=None, request_key=None, expected_job=None):
    validate_config(config)
    photos = sorted(set(selection)) if selection else None
    if request_key:
        previous = db.execute("""SELECT * FROM module_runs WHERE survey=%s AND module_id=%s AND requested_key=%s""",
                              (survey, MODULE, request_key)).fetchone()
        if previous:
            if (previous["version"], previous["configuration"], previous["photo_selection"]) != (
                    package["version"], config, photos):
                raise HTTPException(409, "Request key already used with different settings")
            return previous["id"]
    if not package["enabled"]:
        raise HTTPException(409, "Privacy Protection is disabled")
    job = db.execute("""SELECT id,source_revision FROM jobs WHERE survey=%s AND state='completed'
                       ORDER BY created DESC,id DESC LIMIT 1""", (survey,)).fetchone()
    if not job or job["source_revision"] != revision or (expected_job and expected_job != job["id"]):
        raise HTTPException(409, "Process the current survey sources first")
    if photos is not None and len(rows_for_job(db, job["id"], photos)) != len(photos):
        raise HTTPException(422, "Photo selection does not belong to this survey run")
    active = db.execute("""SELECT * FROM module_runs WHERE survey=%s AND module_id=%s
                          AND state IN ('queued','running')""", (survey, MODULE)).fetchone()
    if active:
        if (active["source_job"], active["version"], active["configuration"], active["photo_selection"]) == (
                job["id"], package["version"], config, photos):
            return active["id"]
        raise HTTPException(409, "A privacy run is already active for this survey")
    run = uuid4()
    fingerprint = signature({"version": package["version"], "configuration": config, "sha256": package["sha256"]})
    db.execute("""UPDATE surveys SET published=CASE WHEN privacy_module IS DISTINCT FROM %s THEN false ELSE published END,
                   published_derivative_run=NULL, privacy_module=%s WHERE id=%s""", (MODULE, MODULE, survey))
    db.execute("""UPDATE privacy_photos SET state='reprocess',updated=now(),generation=%s
                  WHERE source_job=%s AND (%s::integer[] IS NULL OR sequence=ANY(%s))
                    AND (signature<>%s OR %s)""",
               (uuid4(), job["id"], photos, photos, fingerprint, config["reprocess"]))
    db.execute("""INSERT INTO module_runs(id,module_id,version,survey,source_job,configuration,
                  fingerprint,state,requested_key,photo_selection)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,'queued',%s,%s)""",
               (run, MODULE, package["version"], survey, job["id"], Jsonb(config),
                f"{survey}:{fingerprint}", request_key, photos))
    return run


def queue_after_extraction(db, survey, job):
    import logging

    try:
        with db.transaction():
            row = db.execute("""SELECT source_revision,privacy_auto,privacy_module FROM surveys
                              WHERE id=%s AND NOT deleted FOR UPDATE""", (survey,)).fetchone()
            if not row or not row["privacy_auto"] or row["privacy_module"] != MODULE:
                return
            package = package_for(db)
            if package:
                queue(db, survey, row["source_revision"], package, c.parameters(package["manifest"], {}),
                      expected_job=job)
            else:
                logging.warning("Privacy Protection is enabled for auto-processing but the module is disabled or missing")
    except Exception:
        logging.exception("Could not queue Privacy Protection for extracted survey %s", survey)
