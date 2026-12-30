# SiteVerum

**Turn road survey videos and GPS tracks into interactive maps, georeferenced photos, and GIS-ready exports.**

Capture on Android → Upload → Validate → Process → Explore → Export.

![SiteVerum 2.1 portal showing a processed example survey with its route, georeferenced photo and GIS downloads](site/public/images/screenshots/siteverum-workspace.png)

*SiteVerum 2.1 portal screenshot with synthetic survey data.*

SiteVerum is an **open-source, self-hosted street-imagery workflow** for road surveys, infrastructure documentation, project planning, and construction supervision. Survey data stays in your own Docker installation unless you deliberately expose a published map or share exports. This project is not affiliated with Google Street View.

**[Try the interactive demo](https://markfishurupa-dot.github.io/siteverum/demo/)** · **[Read the documentation](https://markfishurupa-dot.github.io/siteverum/)** · **[Process your first survey](https://markfishurupa-dot.github.io/siteverum/guide/first-survey/)**

The demo is read-only. To upload videos and run processing, install the portal locally.

⭐ **Support SiteVerum:** Star this repository to help more developers discover the project and support its continued development.

## What you can do

- **Capture on Android:** Record MP4 video and a GPS log, then share the matching files individually or together as a ZIP.
- **Import and validate:** Upload a ZIP or separate MP4/LOG files; inspect media integrity and GPS quality warnings.
- **Process:** Extract photos by GPS fix, time, or distance; preserve the video-to-location relationship.
- **Review and correct:** Navigate route photographs, adjust point coordinates and bearings, rotate images, and remove unwanted photo points.
- **Export:** Download photographs and GIS data including GeoPackage, GeoJSON, CSV, and a portable survey ZIP.
- **Publish a read-only map:** Select route/photo layers and control whether the published view requires administrator authentication.

Multiple recordings can be combined into one survey while retaining separate route segments. The portal uses FastAPI, a background worker, and PostGIS with persistent Docker volumes.

## Install the portal

**Tested deployment target:** Linux `amd64` containers through Docker Desktop. The project currently supports **one administrator and one processing worker**. A clean native-Linux installation and full backup/restore remain release verification items.

You need Git and Docker Desktop running **Linux containers** on Windows. From PowerShell:

```powershell
git clone https://github.com/markfishurupa-dot/siteverum.git
cd siteverum
.\setup.ps1
```

Open **http://127.0.0.1:18080/**. Sign in as `admin` using the `SV_ADMIN_PASSWORD` generated in your local, untracked `deploy/.env` file. Keep this file private and preserve it across restarts.

On Linux, the repository also includes `bash ./setup.sh`; native-Linux clean-install validation is still pending.

**[Full Windows/Linux installation guide](https://markfishurupa-dot.github.io/siteverum/start/install/)** includes troubleshooting, storage, and stop/restart instructions. The default installation binds to the host loopback interface, not the public Internet.

## Modules

Extend the portal with installable ZIP modules. Open a processed survey and use **Additional Processing** to run a module.

| Module | What it does |
| --- | --- |
| [Survey QA](https://markfishurupa-dot.github.io/siteverum/modules/survey-qa/) | Reports frame totals, missing bearings, and counts by recording. |
| [Electrical Poles Detection](https://markfishurupa-dot.github.io/siteverum/modules/electrical-poles/) | Detects poles and produces GIS features with photo evidence for map review. |
| [Privacy Protection](https://markfishurupa-dot.github.io/siteverum/modules/privacy-protection/) | Detects faces and licence plates locally and lets you review and approve redacted photos for publication. Available in the SiteVerum 2.2 preview. |

See the [modules catalog](https://markfishurupa-dot.github.io/siteverum/modules/) for setup, the [operator guide](docs/modular-processing.md) for deployment details, or the [module contract](docs/contracts/streetview-module-api-v1.md) to build your own.

## NVIDIA CUDA and graphics cards

SiteVerum's module-enabled portal can use an NVIDIA CUDA-capable GPU to accelerate **Electrical Poles Detection**. **Privacy Protection** also supports CUDA in the SiteVerum 2.2 preview. The core survey workflow and these detection modules can run on CPU; a GPU is optional. For GPU setup, see the [module operator guide](docs/modular-processing.md) and the [Privacy Protection preview guide](https://github.com/markfishurupa-dot/siteverum/blob/codex/privacy-protection-2.2/docs/privacy-protection.md). Install compatible NVIDIA drivers and configure GPU access for Docker; check the processing log to confirm CUDA is being used.

Examples of desktop NVIDIA cards, from entry level to high end:

| Card | GPU memory | General guidance |
| --- | --- | --- |
| [GeForce RTX 4060](https://www.nvidia.com/en-us/geforce/graphics-cards/40-series/rtx-4060-4060ti/) | 8 GB | Entry-level option for detection workflows. |
| [GeForce RTX 3060 (12 GB)](https://www.nvidia.com/en-us/geforce/graphics-cards/30-series/rtx-3060-3060ti/) | 12 GB | More memory headroom for larger workloads; check the model, as 8 GB variants also exist. |
| [GeForce RTX 4060 Ti (16 GB)](https://www.nvidia.com/en-us/geforce/graphics-cards/40-series/rtx-4060-4060ti/) | 16 GB | More memory headroom for demanding workloads. |
| [GeForce RTX 4090](https://www.nvidia.com/en-us/geforce/graphics-cards/40-series/rtx-4090/) | 24 GB | High-end option for larger workloads. |

These are example choices, not a tested compatibility list or a guarantee of performance. Actual memory needs and processing speed depend on the model, image size, settings, and other GPU usage. More VRAM does not necessarily mean a faster card.

## Capture and process your first survey

1. **Android app.** Follow the [Android capture guide](https://markfishurupa-dot.github.io/siteverum/start/android/). [Download the signed SiteVerum Android 1.3.1 APK](https://github.com/markfishurupa-dot/siteverum/releases/download/v2.1.0/SiteVerum-1.3.1.apk) or browse the [Android source](apps/android).
2. **Record and transfer:** Capture a survey and share its ZIP, or the matching MP4 and LOG with identical basenames.
3. **Create and upload:** In the portal, create a survey, then upload the source files. The two files can also be uploaded at different times.
4. **Validate and process:** Review the GPS report; choose GPS-fix, time, or distance sampling; start processing.
5. **Explore and export:** Navigate georeferenced photos, correct points if necessary, and download `survey.zip` or individual GIS files.
6. **Publish optionally:** A published map is read-only. **Publicly available** means anyone who can reach your server can view the selected publication without signing in; it does *not* automatically expose localhost to the Internet.

Follow the [illustrated first-survey walkthrough](https://markfishurupa-dot.github.io/siteverum/guide/first-survey/) for the full process.

## Documentation and project status

| Resource | Purpose |
| --- | --- |
| [Live demo](https://markfishurupa-dot.github.io/siteverum/demo/) | Explore a sample route and photos without installation |
| [Installation](https://markfishurupa-dot.github.io/siteverum/start/install/) | Windows, Linux, credentials, Docker troubleshooting |
| [SiteVerum 2.1 release](https://github.com/markfishurupa-dot/siteverum/releases/tag/v2.1.0) | Portal source, module downloads, and the signed Android APK |
| [Android guide](https://markfishurupa-dot.github.io/siteverum/start/android/) | Install, record and export a survey |
| [Publishing](https://markfishurupa-dot.github.io/siteverum/guide/publishing/) | Read-only access, authentication, and network exposure |
| [Development guide](https://markfishurupa-dot.github.io/siteverum/reference/development/) | Local tests, API and architecture |
| [Release checklist](docs/public-release-checklist.md) | Verified features and remaining acceptance items |

The project owner tested the survey workflow in two field tests covering six survey sessions. For installation support or custom development, contact [Mark Urupa](https://www.linkedin.com/in/mark-urupa/).

**Privacy:** Survey photographs and GPS tracks can contain personal and sensitive location information. Obtain appropriate permission before recording and sharing. The [public demo dataset](site/public/demo/DATASET_LICENSE.md) has separate data-use terms from the software license.

## Project history and compatibility

**SiteVerum was previously known as StreetView v2.0.** Renamed in November 2026 to establish an independent identity while preserving existing surveys, the `SV_` recording prefix, `SV_*` environment variables, database structure, API contracts and Android application identifier. Historical release `v2.0.0-alpha.6` retains its original APK filename, `StreetView.apk`; it is not a newly branded binary. Existing installations can continue using their original Docker volumes and configuration. See [the rebranding migration guide](docs/siteverum-rebranding.md).

## Contribute and license

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Copyright © 2026 Mark Urupa. SiteVerum source is licensed under **[GNU AGPL-3.0-only](LICENSE)**. Third-party libraries, container components, and survey imagery retain their own terms.
