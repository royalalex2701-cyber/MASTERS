# PolyCryst PDF page-parsing benchmark

Private, team-only distribution package for a frozen polymer-literature PDF parsing challenge set. Dataset version: **1.0.0**; packaging version: **1.0.0**. The original dataset was frozen on 2026-10-08.

[中文使用说明](README.zh-CN.md) · [Dataset card](DATASET_CARD.md) · [Local visual index](index.html) · [Figure catalog](docs/figure_catalog.md)

## Contents

- 182 single-page PDFs and their 300-dpi RGB page images, from 93 papers and 105 source PDF documents.
- 2,471 reviewed blocks; separate end-to-end and layout ground-truth variants.
- Page provenance, 18 registered parsing scenarios, selection metadata, adapters, pinned evaluator source snapshots and third-party licenses.
- All retained final charts, bilingual coverage reports, underlying statistics, plotting sources, and historical workflow drafts.
- Package-level and original-release SHA-256 verification tools.

The 182-page set is a **purposefully selected, scenario-balanced challenge set**, not a probability sample of future literature. Source diversity and scenario coverage do not establish annotation accuracy or population representativeness.

## Quick start

1. Open `index.html` locally to browse figures, page images and source-page PDFs. GitHub itself does not execute these HTML reports.
2. Read [selection and scope](docs/selection_and_scope.md), [annotation format](docs/annotation_format.md), and [current annotation protocol](docs/annotation_protocol.md).
3. Verify the downloaded package with Python 3.10 or later:

```text
python -B tools/verify_package.py
```

4. For team upload, follow [GitHub instructions](docs/upload_to_github.md). Keep the repository private. Git LFS rules are supplied for PDF and image assets.

## Data entry points

| Purpose | File |
| --- | --- |
| Human-reviewed source annotation | `benchmark/annotations/reviewed_original.json` |
| End-to-end scoring variant | `benchmark/annotations/end2end_scoring.json` |
| Primary layout scoring variant | `benchmark/annotations/layout_scoring.json` |
| Portable page and paper lookup | `metadata/pages.json`, `metadata/papers.json` |
| Authoritative frozen status | `benchmark/RELEASE_STATUS.json` |
| Fixed original file inventory | `benchmark/FREEZE_MANIFEST.json` |
| Package integrity | `CHECKSUMS_SHA256.json`, `PACKAGE_MANIFEST.json` |

`benchmark/` is a byte-preserving copy of the original frozen release. `metadata/pages.json` joins descriptive fields from the frozen selection snapshot with asset paths and hashes from the frozen asset table. Their shared descriptive fields agree; annotation identities, assets and frozen bytes are unchanged.

## Evaluation status

The data and annotation snapshots are frozen. Formal model scores, Oracle self-evaluation, CDM and the full evaluation runtime have **not** been verified by this release. Do not report fabricated scores or treat the package verifier as an accuracy test. The frozen template enables text/formula/reading-order edit distance, table TEDS and edit distance, and layout COCODet; enabling other metrics requires an explicit configuration and environment record.

The two official evaluator snapshots have different pinned base commits. Project adapters and the isolated reading-order patch are disclosed in frozen provenance. See [reproducibility](docs/reproducibility.md).

## Rights and changes

No blanket open-source or open-data license is granted by this package. Original papers, page images, text excerpts and thumbnail-bearing figures retain their respective rights. Private hosting does not by itself authorize redistribution. See [license notice](LICENSE_NOTICE.md) and [third-party notices](THIRD_PARTY_NOTICES.md).

Do not edit the frozen snapshot in place. Confirmed corrections require a new patch release, a change log and new checksums. Keep tools under comparison on the same dataset version.
