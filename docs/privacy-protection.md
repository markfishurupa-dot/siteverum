# Privacy Protection

Privacy Protection 1.0.0 is an optional, installable pre-publication module for SiteVerum 2.2. It detects faces and licence plates in extracted survey photos and creates separate JPEGs for review. Inference, rendering and review run inside your deployment. Original photos remain available to the signed-in administrator through the review workspace.

## Install or upgrade from 2.1

Back up the SiteVerum database and media volume. Use the same Compose project name and volume mounts as the 2.1 installation when upgrading. Migration 013 adds the review table, optional automatic processing and job selection metadata. Existing surveys retain their publication settings until an administrator enables Privacy Protection. Avoid starting an upgrade while processing or module runs are active.

Install Python 3 and Docker with the Compose plugin, and run the commands below from the root of a SiteVerum 2.2 source checkout. On Windows, start Docker Desktop with the WSL 2 backend and use PowerShell 7. Allow disk space and time for the first image build, especially for CUDA. The pinned model is downloaded separately from the module ZIP.

```powershell
python modules/install_privacy_model.py
python modules/build_packages.py
pwsh -NoProfile -File ./start-modules-dev.ps1 -Ml
```

Open the portal on port 18090 by default and install `dist/streetview-privacy-protection-1.0.0.zip` under **Modules → Install ZIP**. Sign in as `admin` using the `SV_ADMIN_PASSWORD` in `deploy/.env.modules-dev`. For a different port on a fresh install, pass `-Port` to the startup script. Confirm that Privacy Protection 1.0.0 is enabled in **Modules**.

For Linux, use the commands below. On a fresh installation, create `deploy/.env` with unique values for `SV_DB_PASSWORD` and `SV_ADMIN_PASSWORD`, plus `SV_PORT=18090` if desired. Set the project name to a new name for a fresh install or the existing name for an upgrade. Open the configured localhost port (default 18080 if unset), sign in as `admin` with the configured password and install the same ZIP in **Modules**.

```shell
python3 modules/install_privacy_model.py
python3 modules/build_packages.py
docker compose -p YOUR_EXISTING_PROJECT --env-file deploy/.env \
  -f deploy/compose.yaml -f deploy/compose.modules.yaml \
  -f deploy/compose.modules-ml.yaml up --build -d --wait
```

The model is provisioned separately in `deploy/module-models`, mounted read-only at `/models`. For a different host directory, override both mounts for the API and broker. `SV_MODULE_MODELS` controls the path inside those services. An offline installation can copy the exact verified file to that directory before starting. The worker verifies the checksum before staging it. Use the portal's model status to verify installation.

Use `-Gpu` on Windows or append `-f deploy/compose.modules-gpu.yaml` before `up` on an NVIDIA Linux host with Container Toolkit. CPU and CUDA builds use separate ONNX Runtime wheels in a dedicated Python environment. The existing PyTorch environment supplies CUDA 12 and cuDNN 9 in the GPU build. Auto mode falls back to CPU with a job warning. Explicit CUDA requires a working provider. The shared offline runner serializes jobs, including pole detection jobs.

The GPU image pairs CUDA 12.8 and cuDNN 9 libraries with the pinned ONNX Runtime GPU wheel, following the [CUDA provider requirements](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html#requirements). A GPU visible in Windows still requires the GPU Compose overlay and GPU image. On Docker Desktop with WSL, the runner also discovers the mounted Windows driver libraries and creates a job-local `libcuda.so.1` link when the driver mount contains only the versioned library. Large PyTorch and CUDA downloads are cached across build retries.

If history shows **CUDA execution provider unavailable**, confirm the stack was started with the GPU overlay and its GPU image. Check that the host and Docker can see the GPU before restarting the runner. Wait for active runs to finish, then start a new run with **NVIDIA GPU** to verify CUDA explicitly. Existing runs retain their original device in history. If the runner cannot take a job, check its container status and logs.

## Process and review a survey

Upload the survey sources, select **Validate sources**, then **Process survey** to extract photos. You can also use an existing processed survey. Before sharing it, open **Publication privacy and module layers**, choose **Privacy Protection** under **Photo privacy policy**, and select **Save privacy policy**. With this choice, the survey map shows an approval notice and links directly to the review workspace.

1. Open a processed survey, expand **Additional Processing**, and select **Privacy Protection** in **Processing settings**. Run separate jobs to process multiple surveys.
2. Choose a preset, redaction method and device, then select **Process privacy photos**. Both detection classes are enabled by default. An image processed with one class is ineligible for approval. Expand **Additional settings** to select comma-separated zero-based photo numbers or override per-class thresholds and padding, redaction strength, tile dimensions, CPU threads and reuse. A blank photo selection processes the survey. Use `-1` for numeric preset defaults. Review and automation controls and processing history appear below the settings.
3. Open **Review privacy photos**. Choose a photo from the list or map. Compare the protected image with the original as needed, zoom and pan, and use Left and Right for navigation. Automatic boxes show class and confidence. Choose **Draw box**, drag on the photo to preview the rectangle, and select **Save mask**. You can also enter pixel bounds directly. To move, resize or reclassify an existing mask, select it and edit its class or coordinates. **Save mask**, **Remove mask**, and **Regenerate** update the protected JPEG and reset approval.
4. Approve the image only after visually checking for missed or visible details. Reject an image to exclude it, or mark it for reprocessing and use **Select for processing** to prefill its photo number. Even images with zero detections require review.
5. Select **Publish locally** once at least one current image is approved. Choose **Publicly available** if the map should open without signing in. Public points, photos and GIS exports include eligible approved images only. If a mask changes, the photo drops out of the published result immediately until it is approved again.

On a previously published survey, enabling this policy withdraws the existing publication. Process and review the photo collection before republishing. Previously distributed downloads must be managed where they were shared. Changing away from Privacy Protection also withdraws the publication and requires an explicit publish action.

Use **Process new photos automatically** to queue the module after frame extraction for that survey, with module defaults. Auto processing starts disabled. Automatic detection can miss people and plates, particularly small or distant objects. Use Solid Mask wherever obscuring all detail in a selected region is important. Redaction of faces and plates is one part of privacy protection. Other identifying content and the survey's coordinates may still require separate review.

| Preset | Inference | Face / plate threshold | Extra total width and height | Gaussian strength |
| --- | --- | --- | --- | --- |
| Fast | Full frame only | 0.30 / 0.30 | 20% / 20% | 0.85 |
| Balanced | Full frame plus 960 px tiles with 160 px overlap | 0.23 / 0.23 | 35% / 20% | 0.85 |
| High Privacy | Full frame plus 800 px tiles with 240 px overlap | 0.16 / 0.16 | 50% / 35% | 1.0 |

Tiling keeps more small-object detail than scaling a full street scene to the model's 640 px input. Smaller tiles and more overlap in High Privacy increase compute, and lower thresholds can produce more false positives. Masks expand around their centers and clip to the image. Overlapping masks render from an already redacted copy, and tiny masks use a solid fill. Source EXIF orientation is applied before detection. Redacted JPEGs contain upright pixels with EXIF, embedded thumbnails, GPS tags and other source metadata omitted. SiteVerum retains geospatial and capture information through its existing survey points and exports.

## Screenshots

**Processing on NVIDIA GPU.** Run history displays the actual inference device, progress and detections.

![Privacy Protection settings and CUDA progress](media/privacy-protection/cuda-progress.png)

**Review and approval.** Choose a photo from the gallery, inspect existing masks or add one, and approve the protected result.

![Protected demo photo with the mask editor and approval controls](media/privacy-protection/review.png)

The review screenshot uses the public Meridian Blur [model demo image](https://huggingface.co/ordnaryai/meridian-blur/tree/73abead6ef36588c0a2c78b4a6729c7be9294eca) with synthetic survey positions.

**Completed run.** This example processed 183 photos in 131.33 seconds. Face and plate totals are detector counts, and each photo still goes through review under the privacy policy.

![Completed Privacy Protection run with counts and elapsed time](media/privacy-protection/results.png)

## Model and storage

Meridian Blur 1.0 FP32 ONNX, 115,453,962 bytes, pinned to `73abead6ef36588c0a2c78b4a6729c7be9294eca`. Its SHA-256 is `6622239719386f7cd675f874b43d6f8167529e2fc48f83e63af28efbd1bd95cb`. The adapter uses RF-DETR box and class outputs and evaluates one tile at a time. Class-aware overlap suppression reduces duplicates while preserving different classes. The product uses the weights under Apache-2.0 and for the publisher's declared redaction purpose. See [pinned model files](https://huggingface.co/ordnaryai/meridian-blur/tree/73abead6ef36588c0a2c78b4a6729c7be9294eca), [model card](https://ordnary.com/meridian/blur/model-card) and [AI Usage Policy](https://ordnary.com/legal/technologies/ai-usage-policy).

The module packages use the same ZIP, job queue, broker, sandbox and model mount as Electrical Poles Detection. The runner sees a staged media copy and does not have networking. Run artifacts retain the immutable inference result and the versioned processing manifest. PostgreSQL stores review and detection metadata by source job and photo sequence, including the source and derivative hashes, settings, generation and reviewer adjustments. Protected images live under `<media>/<survey>/privacy/<job>/<output-id>.jpg`. Byte-identical inputs with the same package and settings reuse verified outputs. A rerun keeps manual masks and suppressions. A new extraction carries those edits forward for byte-identical frames with matching recording and capture positions and requires fresh approval. Existing image and survey IDs, frame order and geometry are preserved.

## API

Administrative requests use the normal session or Basic authentication plus `X-StreetView-Request: 1` on mutations. The deployment currently has one administrator role. Review and original-image access require that role. To start a selected-photo run with Basic authentication, let curl prompt for the password:

```shell
curl --user admin -H 'X-StreetView-Request: 1' -H 'Content-Type: application/json' \
  --data '{"version":"1.0.0","parameters":{"preset":"balanced","device":"cpu"},"photos":[0,4]}' \
  http://localhost:18090/api/v2/surveys/SURVEY_ID/modules/privacy-protection/runs
```

Requests below are relative to `/api/v2`.

| Method and path | Request or result |
| --- | --- |
| GET `/privacy/status` | Enabled version, provisioned-model integrity, license and parameter schema |
| PUT `/surveys/{survey}/privacy` | `{"required_module":"privacy-protection"}` enables the policy |
| PUT `/surveys/{survey}/privacy/automatic` | `{"enabled":true}` enables automatic processing |
| POST `/surveys/{survey}/modules/privacy-protection/runs` | Version, optional parameters, photo IDs and idempotency key |
| GET `/surveys/{survey}/module-runs` | Execution history |
| GET `/module-runs/{run}` | State, progress, statistics and the completed result summary |
| POST `/module-runs/{run}/cancel` | Cancel a queued or running job |
| GET `/module-runs/{run}/logs` | Local diagnostic tail |
| GET `/surveys/{survey}/privacy/photos` | Statistics and gallery. Use `filter`, `offset` and `limit` |
| GET `/surveys/{survey}/privacy/{job}/photos/{sequence}` | Review state, mask inventory, generation UUID and dimensions |
| PATCH `/surveys/{survey}/privacy/{job}/photos/{sequence}` | Generation and action `add`, `update`, `remove`, `regenerate`, `approve`, `reject` or `reprocess` |
| GET `/surveys/{survey}/privacy/{job}/photos/{sequence}/{original|protected}` | Explicit admin-only source or output JPEG |
| GET `/published/{slug}/files/{job}/{name}` | Approved protected photos, points, GeoPackage, CSV and protected ZIP within map layer policy |

An example review request is `{"generation":"CURRENT_GENERATION_UUID","action":"add","kind":"license_plate","bbox":[240,412,298,428]}`. For `update` and `remove` include `"mask":"MASK_UUID"`. Use the new generation returned after any edit. Coordinates refer to upright source pixels with exclusive right/bottom edges. A stale generation returns HTTP 409.

Publication and protected downloads resolve the current survey and photo at the server. Missing files, checksum mismatches, outdated sources, unreviewed, rejected and failed photos return 404 from the published photo route. The default map and GIS exports for a survey under Privacy Protection use protected image paths. ZIPs omit raw recordings, telemetry files, original imagery and source thumbnails. The portal reads the same protected photo URL for display and download.

The shared module queue caps a run at 20,000 photos, 2 GiB staged input and 256 MiB retained output. Use smaller photo selections if the survey exceeds a runner limit. If the broker restarts or a job reaches its limit, start a new run. Previously committed results remain available if their approval and integrity checks pass.

## Benchmark

Run the benchmark in an environment with the CPU or CUDA ONNX Runtime wheel, Pillow and NumPy:

```shell
python modules/benchmark_privacy.py deploy/module-models/meridian-blur-1.onnx local-photo.jpg
```

Supply `--labels labels.json` for precision and recall at IoU 0.5. The labels file maps each filename to a list of `{"class":"face","bbox":[10,20,30,44]}` or `license_plate` entries in upright pixels. Include an empty list for annotated negatives. Add `--device cuda` to benchmark an NVIDIA host.
