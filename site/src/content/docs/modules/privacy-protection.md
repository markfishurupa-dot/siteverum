---
title: Privacy Protection
description: Detect, review and redact faces and licence plates before publishing survey photos.
sidebar:
  order: 4
---

Privacy Protection detects faces and licence plates in extracted survey photos and creates redacted copies for review. Inference runs locally on CPU or NVIDIA CUDA.

The module is available in the **SiteVerum 2.2 preview**. Use the [preview checkout](https://github.com/markfishurupa-dot/siteverum/tree/codex/privacy-protection-2.2) and the [illustrated installation and usage guide](https://github.com/markfishurupa-dot/siteverum/blob/codex/privacy-protection-2.2/docs/privacy-protection.md). The guide covers Windows and Linux, the separately downloaded model, ZIP installation, and GPU setup.

## Process, review and publish

1. Validate and process a survey to extract its photos. Under **Additional Processing**, select **Privacy Protection**.
2. Choose a preset, redaction method, and device, then select **Process privacy photos**. For GPU runs, check that **Processing history** shows CUDA.
3. Open **Review privacy photos**. Inspect the result, add or correct masks, and approve each photo that is ready to share.
4. Set the **Photo privacy policy** to **Privacy Protection** and save it before publishing. The published map and photo downloads include eligible approved photos.

The [full guide](https://github.com/markfishurupa-dot/siteverum/blob/codex/privacy-protection-2.2/docs/privacy-protection.md#screenshots) shows the processing, review, and results screens.
