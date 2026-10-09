# Dataset card

## Purpose and unit of evaluation

PolyCryst is a page-level challenge benchmark for parsing scientific PDFs in polymer crystal-structure literature. The unit supplied to a parser is an original single-page PDF; the reference annotation canvas is its unchanged 300-dpi RGB rendering, using the PDF CropBox. It is intended for text, displayed formula, table, reading-order and layout evaluation, not crystallographic entity extraction or document-level reconstruction.

## Frozen inventory

| Item | Count |
| --- | ---: |
| Selected pages / single-page PDFs | 182 |
| Source papers | 93 |
| Source PDF documents | 105 |
| Reviewed blocks | 2,471 |
| Primary layout boxes | 2,387 |
| Ignored blocks | 84 |
| Tables | 113 |
| Displayed formula blocks | 88 |
| Same-page `truncated` relations | 91 |
| Predefined scenario labels | 18 |

The selected pages cover publication years 1947–2023, nine decade groups, 18 dataset-specific polymer-family labels, 27 normalized journal groups and 13 publisher groups. One comma-only journal alias is normalized for analysis; there are 28 raw journal strings. Each source paper contributes at most three pages.

Page-origin metadata: 94 scanned, 57 born-digital, 29 mixed and two uncertain. Document roles: 170 main-article pages, 11 PDF supplement pages and one correction page. Origin metadata is not equivalent to overlapping scenario labels: for example, S01 has 115 registered positive pages.

## Sampling and coverage

The original candidate pool contains 986 pages from 90 papers. The final set contains 179 pages covering these 90 papers, plus three targeted supplemental pages from three additional papers. Comparisons with the 986-page pool use only the 179 common pages and the same census labels; the supplemental pages are not mixed into that denominator.

Each selected page has one assigned primary scenario and may have several registered positive labels. Primary-scenario strata have 10 or 11 pages each; S04 spans eight independent papers. Across all labels, there are 1,108 positive page–scenario pairs and 136 exact registered label profiles. A zero label means “no registered positive evidence,” not a verified absence.

Source diversity is measured separately using counts, maximum shares, entropy and effective group counts. No composite “representativeness score” is defined. The polymer families are an operational classification, including a challenge-layer extension, rather than an exhaustive universal taxonomy.

## Annotation and review

AI outputs supplied preannotations. Human review covered boxes, content and reading order, with explicit adjudication of difficult cases. Some early subsets used two AI annotators; later subsets did not follow that same dual-AI workflow. The full set must not be described as independently double-annotated by two models or two experts.

Annotations preserve block categories, polygons, transcribed text, formula LaTeX, table HTML, order and same-page paragraph-continuation relations. There is no independently measured annotation-error rate or inter-annotator agreement statistic for all 182 pages. Human acceptance and structural validation reduce errors but do not prove error-free gold labels.

## Scoring variants and current status

`reviewed_original.json` preserves reviewed content. `end2end_scoring.json` changes only two disclosed formula representations. `layout_scoring.json` removes 84 ignore blocks; corresponding prediction suppression follows the declared adapter policy. The official `refernece` spelling is corrected to map `reference` into text, while a literal-control variant is retained separately.

Formal model scores, Oracle, CDM and complete runtime verification are not completed in this release. Data checksums and inventory verification are not metric or accuracy validation.

## Limitations and risks

- Purposeful challenge sampling does not estimate future natural document frequencies or population-average tool accuracy.
- Pages from the same paper are dependent. Future confidence intervals and significance tests should account for source-paper grouping.
- Whole-document reading order, cross-page table merging and crystallographic semantic extraction are out of scope. S10 and S17 record provenance, not evaluated cross-page tasks.
- Family, journal and publisher coverage remains uneven; some families have one source paper. Large source diversity does not imply equal support in every subgroup.
- Scene-label clustering and PCA/PCoA use attributes, not visual image embeddings. Two-dimensional views lose information and do not establish natural visual clusters.
- Files already reviewed during development must not be presented as a secret test set for those same annotating systems. Model-assisted labeling can introduce model-correlated errors.
- Original copyrighted PDFs, page images and excerpts are included for authorized private-team use; public redistribution has not been cleared.

## Maintenance and citation

Report the dataset release ID, version and original annotation SHA-256, the scoring variant and all evaluator patches. Corrections require a new patch version. Creator attribution, repository URL and any future DOI should be filled by the repository owner before publication; no DOI or author identity is invented in this package. See [citation guidance](docs/citation.md).
