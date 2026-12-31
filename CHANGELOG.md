# Changelog

## 2.2.0

- Add optional Privacy Protection with offline face and licence plate detection, configurable redaction and per-photo review.
- Require approved derivatives for privacy-enabled survey maps, GIS references and protected survey downloads.
- Support an opt-in privacy run after extraction. See the [operator guide](docs/privacy-protection.md).
- Hide survey processing until validation succeeds, clarify privacy settings and publication policies, and use Photo wording throughout the portal.
- Support CUDA driver discovery in Docker Desktop's WSL runner and cache large GPU dependency downloads between build retries.

## 2.1.0

- Release the SiteVerum-branded portal with installable processing modules, survey-specific execution history, map review and GIS exports.
- Add temporary map layers, review and manual entry for electrical poles, and support for custom YOLO checkpoints and label mappings.
- Add portal logout and fit the published map and survey photos to the browser viewport.
- Release the SiteVerum Android 1.3.1 source and signed APK. Update the capture guide with the redesigned screens and camera alignment for road or pole surveys.
- Document Survey QA, Electrical Poles Detection, and how to develop and install custom modules.

## Unreleased

- Include Android 1.3.0 capture source and debug build instructions.
- Prepare a documentation site and release checks.
- Add a read-only synthetic demo, visual portal walkthrough, and Windows and Linux setup scripts.

## 2.0.0-alpha.6

- Configure published map access and the default basemap per survey.
- Expand the published viewer to use available window height.
- Correct photo point positions and bearings, or delete points while preserving route continuity.
