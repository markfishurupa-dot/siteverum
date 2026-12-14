"""Resolve and export only current, approved Privacy Protection photos."""
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import HTTPException
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

from module_processing import privacy
from privacy_images import MODULE
from processor import exports
from runtime import run_path

HEADERS = {"Cache-Control": "private, no-store"}
EXPORTS = {"points.geojson", "points.csv", "points.gpkg", "survey.zip"}


def approved(db, survey, job, image=None):
    rows = db.execute("""SELECT p.*,f.properties,ST_AsGeoJSON(f.geom) AS geometry
           FROM privacy_photos p JOIN frames f ON f.job=p.source_job AND f.sequence=p.sequence
           JOIN jobs j ON j.id=p.source_job JOIN surveys s ON s.id=j.survey
           JOIN module_runs r ON r.id=p.run AND r.source_job=j.id AND r.survey=s.id
           WHERE s.id=%s AND NOT s.deleted AND s.privacy_module=%s AND j.id=%s AND j.state='completed'
             AND j.source_revision=s.source_revision AND j.id=(SELECT last.id FROM jobs last
                 WHERE last.survey=s.id AND last.state='completed' ORDER BY last.created DESC,last.id DESC LIMIT 1)
             AND r.state='completed' AND r.module_id=%s AND p.state='approved'
             AND p.settings->>'faces'='true' AND p.settings->>'plates'='true'
             AND (%s::text IS NULL OR f.properties->>'image_path'=%s)
           ORDER BY p.sequence""", (survey, MODULE, job, MODULE, image, image)).fetchall()
    for row in rows:
        name = row["properties"]["image_path"]
        try:
            original = privacy.original_path(survey, job, name)
            yield row, privacy.variant(survey, job, row, original)
        except HTTPException:
            continue


def image_response(db, survey, job, image):
    entry = next(approved(db, survey, job, image), None)
    if entry is None:
        raise HTTPException(404, "Approved protected photo unavailable")
    return FileResponse(entry[1], media_type="image/jpeg", headers=HEADERS)


def export_response(db, survey, job, filename, *, include_route=True):
    import json

    entries = list(approved(db, survey, job))
    features = [{"type": "Feature", "id": row["sequence"], "geometry": json.loads(row["geometry"]),
                 "properties": row["properties"]} for row, path in entries]
    if filename == "points.geojson":
        return JSONResponse({"type": "FeatureCollection", "features": features}, headers=HEADERS)
    directory = TemporaryDirectory(prefix="siteverum-protected-")
    output = Path(directory.name)
    try:
        exports.write_points(output, features)
        if filename == "survey.zip":
            if include_route:
                route = run_path(survey, job) / "route.geojson"
                if route.is_file():
                    shutil.copyfile(route, output / route.name)
            for row, path in entries:
                target = output / row["properties"]["image_path"]
                target.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(path, target)
            exports.package_run(output)
        return FileResponse(output / filename, filename=filename, headers=HEADERS,
                            background=BackgroundTask(directory.cleanup))
    except BaseException:
        directory.cleanup()
        raise
