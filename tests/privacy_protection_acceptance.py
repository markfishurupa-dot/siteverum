"""Exercise the installed privacy module with the real model on an isolated Docker stack."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
import os
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from uuid import uuid4

from PIL import Image

from module_acceptance import BASE, SETTINGS, install, make_survey, request, wait


def capture(photo, directory):
    video = directory / "capture.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-loop", "1", "-i", str(photo),
                    "-t", "3", "-r", "10", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", "-threads", "2", str(video)], check=True)
    sample = directory / "capture.zip"
    start = 1_765_000_000_000
    rows = ["timestamp_utc,video_elapsed_ms,recording_start_utc_ms,lat,lon,accuracy_m,bearing"]
    for elapsed in range(0, 3001, 250):
        rows.append(f"{start+elapsed},{elapsed},{start},{38.72+elapsed/10**7},-9.14,4,0")
    with ZipFile(sample, "w") as archive:
        archive.write(video, "capture.mp4")
        archive.writestr("capture.log", "\n".join(rows))
    return sample


def run(path, photos=None, **parameters):
    body = {"version": "1.0.0", "parameters": {"device": "cpu", "preset": "fast", **parameters}, "photos": photos}
    item = request(path + "/modules/privacy-protection/runs", "POST", body, 202)
    return "/api/v2/module-runs/" + item["id"]


def browser_review(label, screenshot):
    from playwright.sync_api import expect, sync_playwright
    from portal_browser import sign_in

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.environ.get("SV_BROWSER", "msedge"))
        page = browser.new_page(viewport={"width": 1280, "height": 884})
        sign_in(page, BASE, SETTINGS["SV_ADMIN_PASSWORD"])
        page.locator("#catalog").get_by_role("button").filter(has_text=label).click()
        page.locator("#additional-processing > summary").click()
        open_review = page.get_by_role("button", name="Review privacy photos")
        expect(open_review).to_be_visible()
        open_review.click()
        photo = page.locator("#privacy-photo")
        expect(photo).to_be_visible()
        page.wait_for_function("document.querySelector(\'#privacy-photo\').naturalWidth > 0", timeout=15000)
        page.get_by_label("Show original").check()
        expect(photo).to_have_attribute("src", re.compile("/original"))
        page.get_by_label("Show original").uncheck()
        expect(photo).to_have_attribute("src", re.compile("/protected"))
        page.wait_for_function("document.querySelector(\'#privacy-photo\').naturalWidth > 0")
        page.locator("#privacy-zoom-in").click()
        assert page.locator("#privacy-stage").evaluate("(node) => node.style.width") == "150%"
        page.locator("#privacy-zoom-out").click()
        editor = page.locator("#privacy-mask-form")
        for label, number in (("Left", 2), ("Top", 2), ("Right", 28), ("Bottom", 28)):
            editor.get_by_label(label, exact=True).fill(str(number))
        masks = page.locator("#privacy-mask option")
        existing = masks.count()
        editor.get_by_role("button", name="Save mask").click()
        expect(masks).to_have_count(existing + 1)
        page.locator("#privacy-mask").select_option(index=existing)
        editor.get_by_role("button", name="Remove mask").click()
        expect(masks).to_have_count(existing)
        if screenshot:
            page.screenshot(path=screenshot)
        page.get_by_role("button", name="Approve", exact=True).click()
        expect(page.locator("#privacy-photo-status")).to_contain_text("approved")
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.locator("#privacy-review")).to_be_visible()
        browser.close()


def acceptance(path, job, label, args):
    slug = request(path)["slug"]
    public = "/api/v2/published/" + slug
    publication = path + "/publication/publish"
    image = f"{public}/files/{job}/images/000000.jpg"
    source_points = request(f"{path}/runs/{job}/points.geojson")["features"]
    assert len(source_points) > 1
    request(publication, "POST", {"publicly_available": True})
    original = request(image, auth=False, binary=True)
    request(path + "/privacy", "PUT", {"required_module": "privacy-protection"})
    request(image, auth=False, binary=True, status=404)
    assert request("/api/v2/privacy/status")["available"]
    request(publication, "POST", {}, 409)
    with ThreadPoolExecutor(2) as workers:
        first, duplicate = list(workers.map(lambda _: run(path, [0]), range(2)))
    assert first == duplicate
    result = wait(first, "completed", 120)["summary"]["statistics"]
    assert result["processed"] == 1 and result["device"] == "cpu"
    assert result["faces"] > 0 and result["license_plates"] > 0, result

    review = f"{path}/privacy/{job}/photos/0"
    request(review + "/original", auth=False, status=401, binary=True)
    request(review + "/protected", auth=False, status=401, binary=True)
    request(publication, "POST", {}, 409)
    pending = request(review)
    assert pending["state"] == "pending" and len(pending["boxes"]) >= 2
    request(review, "PATCH", {"generation": pending["generation"], "action": "add", "kind": "face",
                              "bbox": [-1, 5, 20, 40]}, 422)
    protected = request(review + "/protected", binary=True)
    with Image.open(BytesIO(protected)) as output, Image.open(BytesIO(original)) as source:
        assert output.size == source.size and not output.getexif()
    assert original == request(review + "/original", binary=True)
    assert original != protected
    manual = request(review, "PATCH", {"generation": pending["generation"], "action": "add",
                     "kind": "face", "bbox": [5, 5, 90, 90]})
    manual_id = next(box["id"] for box in manual["boxes"] if box["source"] == "manual")
    updated = request(review, "PATCH", {"generation": manual["generation"], "action": "update", "mask": manual_id,
                      "kind": "license_plate", "bbox": [40, 40, 110, 110]})
    assert request(review + "/protected", binary=True) != protected
    request(review, "PATCH", {"generation": manual["generation"], "action": "approve"}, 409)
    result = wait(run(path, [0]), "completed")["summary"]["statistics"]
    assert result["reused"] == 1 and request(review)["generation"] == updated["generation"]
    wait(run(path, [0], reprocess=True), "completed")
    updated = request(review)
    assert any(box["id"] == manual_id for box in updated["boxes"])

    if args.browser:
        browser_review(label, args.screenshot)
    else:
        request(review, "PATCH", {"generation": updated["generation"], "action": "approve"})
    request(publication, "POST", {"publicly_available": True})
    approved = request(image, auth=False, binary=True)
    assert approved != original
    if args.broker_container:
        folder = f"/media/streetview/{path.rsplit('/', 1)[-1]}/privacy/{job}"
        digest = sha256(approved).hexdigest()
        switch = (
            "import hashlib,sys; from pathlib import Path; folder=Path(sys.argv[1]); "
            "suffix='.jpg' if sys.argv[3]=='hide' else '.missing'; "
            "paths=[p for p in folder.glob('*'+suffix) if hashlib.sha256(p.read_bytes()).hexdigest()==sys.argv[2]]; "
            "assert paths; [p.rename(p.with_suffix('.missing' if suffix=='.jpg' else '.jpg')) for p in paths]"
        )
        command = ["docker", "exec", args.broker_container, "python", "-c", switch, folder, digest]
        subprocess.run([*command, "hide"], check=True)
        try:
            request(image, auth=False, binary=True, status=404)
            request(publication, "POST", {}, 409)
        finally:
            subprocess.run([*command, "restore"], check=True)
        assert request(image, auth=False, binary=True) == approved
    request(image.replace("000000", "000001"), auth=False, binary=True, status=404)
    request(image.replace("images/000000.jpg", "capture.mp4"), auth=False, binary=True, status=404)
    request(image.replace("images/000000.jpg", "images/%2e%2e/manifest.json"), auth=False, binary=True, status=404)
    with ZipFile(BytesIO(request(image.replace("images/000000.jpg", "survey.zip"), auth=False, binary=True))) as archive:
        assert archive.read("images/000000.jpg") == approved
        assert [name for name in archive.namelist() if name.startswith("images/")] == ["images/000000.jpg"]
        [point] = json.loads(archive.read("points.geojson"))["features"]
        assert point["geometry"] == source_points[0]["geometry"]
        assert point["properties"]["image_path"] == "images/000000.jpg"
        assert "points.gpkg" in archive.namelist() and "points.csv" in archive.namelist()
    current = request(review)
    request(review, "PATCH", {"generation": current["generation"], "action": "remove", "mask": manual_id},
            status=401, auth=False)
    removed = request(review, "PATCH", {"generation": current["generation"], "action": "remove", "mask": manual_id})
    assert removed["state"] == "pending"
    request(image, auth=False, binary=True, status=404)
    rejected = request(review, "PATCH", {"generation": removed["generation"], "action": "reject"})
    assert rejected["state"] == "rejected"
    request(image, auth=False, binary=True, status=404)
    print("PASS real CPU inference, permissions, review, approval invalidation, GIS and protected archive")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photo", type=Path, help="Local JPEG containing at least one face and one plate")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--broker-container", help="Enable missing-derivative checks in an isolated test container")
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--keep-survey", action="store_true")
    args = parser.parse_args()
    install("privacy-protection")
    label = "Privacy Protection acceptance " + uuid4().hex[:6]
    with TemporaryDirectory() as directory:
        path, job = make_survey(capture(args.photo, Path(directory)), label)
        try:
            acceptance(path, job, label, args)
        finally:
            if not args.keep_survey:
                request(path, "DELETE")


if __name__ == "__main__":
    main()
