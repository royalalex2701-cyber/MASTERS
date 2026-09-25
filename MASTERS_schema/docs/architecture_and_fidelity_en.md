# PolyCryst v1 Architecture and Source-Fidelity Principles

## 1. Purpose

PolyCryst v1 records what a primary polymer-crystallography article and its explicitly linked supplements or corrections actually report. Every scientific datum remains traceable to a precise source location. The record also provides a structured basis for normalization, polymer CSP, machine learning, and knowledge-graph construction.

Its governing rule is:

> Source-reported claims, project normalizations, and derived results are separate data layers. A downstream operation must never overwrite or impersonate a source claim.

The schema therefore preserves historical notation, candidates, rejected models, ambiguities, and internal inconsistencies before any project interpretation is applied.

## 2. Boundary of one literature extraction package

One top-level record represents one primary literature package, not one polymer, phase, phase state, or structure model. The package is centred on one `primary_document`. A supplement or correction is represented as an `associated_resource` with `relation` equal to `supplement_to` or `correction_to`.

```text
primary_document
├── source_artifact
├── associated_resource(s)
├── source polymers and samples
├── reported phases and phase states
├── experiments and crystallographic results
└── evidence_span objects supporting source claims
```

This boundary keeps the article's comparisons and context intact when it reports multiple samples, phases, temperatures, cells, or candidate models. Cross-document identity resolution belongs to the normalization or knowledge-graph layer and must not replace source terminology.

Record identity distinguishes the logical record from an exact revision. `record_metadata.global_id` identifies the logical extraction record and remains unchanged across revision 1, revision 2, and later revisions. `record_metadata.revision.revision_global_id` identifies one exact immutable revision and changes whenever a new revision is created. This lets a knowledge graph retain a stable record reference while an audit or reproducible workflow cites the exact version used.

`artifact.origin` distinguishes `source_provided` material from `extractor_generated` CSV, JSON, crops, or digitized data. An extractor-generated artifact is never labelled as author-provided original data.

Artifact lineage is explicit: `source_document_or_resource_id` identifies which primary document, supplement, or correction supplied a source artifact, while `derived_from_artifact_ids` identifies the direct file inputs to an extractor-generated artifact. An unrelated CIF or database file does not become evidence merely because its contents look relevant.

## 3. Three non-overlapping data layers

### 3.1 Source-reported layer

The source layer contains only information explicitly present in the primary document or an explicitly associated supplement or correction. Current modules use the following wrappers:

- `reported_text`
- `reported_boolean`
- `reported_number`
- `reported_numeric`
- `reported_integer`
- `reported_quantity`
- `reported_fraction`
- `reported_numeric_range`
- `reported_vector`
- `reported_group`

`reported_numeric` is a conditional union of `reported_number` and `reported_quantity`: use the former for a dimensionless value or when the source gives no explicit unit, and the latter only when the source states a unit. Value wrappers retain their parsed value or bounds, the original `reported_text`, and embedded `claim_meta`; `reported_group` instead retains a shared passage and directly parsed fields. A `reported_quantity` also retains the unit used by the source. For example, `0.7128 nm` remains `0.7128` in `nm`; the normalized value `7.128 angstrom` is stored elsewhere.

`reported_numeric_range` retains source bounds and their stated or unstated bound convention. `reported_fraction` is deliberately not range-clipped by JSON Schema: a physically anomalous source value is preserved and flagged by semantic review rather than silently truncated. Structural validity is not physical validation.

An author-calculated quantity remains a source claim when the article reports it. For example, `density_type = crystal_calculated_by_source` is distinct from a density later calculated by the PolyCryst project.

### 3.2 Normalization layer

Normalization makes equivalent representations searchable without creating a new scientific conclusion. Examples include unit conversion, typographic normalization of a space-group symbol, identifier cleanup, and mapping `PE`, `polythene`, and `polyethylene` to a controlled polymer entity.

Every normalization must reference its input source claim and record its operation, rule version, agent, and review status. It cannot be marked as directly reported by the authors.

When a paper names an unambiguous common homopolymer but does not draw its structure, the source polymer may be linked to a project reference repeat unit only through an audited eligibility chain. `source_polymer_id` identifies the source-layer polymer; `canonical_entity_link_id` identifies its human-reviewed canonical mapping; `canonical_polymer_global_id` identifies the controlled polymer; fixed `eligibility_scope = unambiguous_common_homopolymer` states the narrow rule; and `eligibility_basis` explains why it applies for the stated registry version. The repeat unit remains normalization-layer project reference data, never a source-extraction fact. Copolymers, blends, or ambiguity in composition, sequence, connectivity, or decisive stereochemistry are not eligible for an asserted unique reference model.

### 3.3 Derivation layer

The derivation layer stores results requiring a formula, crystallographic relation, transformation, or explicit assumption. Examples include calculated cell volume, angles implied by a crystal system, calculated density, standard-setting transformations, and transformed coordinates.

A derivation records all inputs, its method or software version, assumptions, result, and propagated uncertainty. It is explicitly marked as not reported by the source.

Even an unambiguous implied angle must not be inserted into `unit_cell.angle_alpha`, `angle_beta`, or `angle_gamma` if the authors did not report it. A setting transformation must retain the original setting and the complete transformation, rather than silently replacing `Pnam` with `Pnma`.

## 4. Mixed claim granularity

PolyCryst uses field-level claims for critical scientific values and group-level claims for narrative information.

Field-level claims are expected for cell parameters, symmetry assignments, each coordinate component, occupancy, each ADP component, chain-axis and repeat information, density, reflection values, and refinement metrics. This permits one conflicting value to be identified without invalidating an entire table or model.

`reported_group` is appropriate for sample preparation, orientation descriptions, chain-conformation narratives, and other jointly reported information. It retains shared `reported_text` and may contain directly parsed `parsed_fields`.

Several claims may share one `evidence_span`, but every critical value remains independently addressable through its own `claim_id`.

## 5. Claims, evidence, and review

Embedded `claim_meta` contains:

- `claim_id` and stable `global_id`;
- lifecycle `status`;
- `evidence_span_ids`;
- risk-based `review` metadata;
- `replaces_claim_ids` for revisions.

An `evidence_span` locates the source by page, section, table, row, column, figure, line range, bounding box, verbatim text, or associated artifact. Evidence locates a statement; it does not replace the statement. Evidence and claims have a many-to-many relationship.

`review.extraction_confidence` estimates whether the source was transcribed correctly. It is not an experimental uncertainty or an assessment of the paper's scientific truth.

## 6. Why `phase_state` is required

`source_phase` represents the phase concept and retains the authors' label and description. `phase_claim_level` is an extractor classification of the highest successful source claim, supported by `claim_level_basis_claim_ids`; it is not a verbatim author field. `phase_state` represents that phase in specified sample(s) under specified temperature, pressure, humidity, atmosphere, time, strain, stress, field, or mechanical-loading conditions. Conditions may retain source-reported single values, ranges, qualitative wording, or explicit missing states.

If one article reports orthorhombic polyethylene at 4.5 K, 100 K, and 300 K, it should have one `source_phase` and three `phase_state` objects. State-dependent objects carry `phase_state_id`, including:

- `unit_cell`
- `symmetry_assignment`
- `polymer_crystal_features`
- `density_observation`
- `morphology_observation`
- `structure_model`

This prevents values from different conditions from being overwritten or silently merged. Unreported conditions are not replaced by assumed ambient conditions.

A phase state can also retain source-reported crystal formula, formula mass, Z-prime, and individually addressable crystal components such as the polymer chain, guest, solvent, water, counterion, or additive. These describe the actual crystalline composition, not a project-supplied repeat unit.

The same fidelity boundary applies to symmetry and models. `identifier_missing` records that a source discusses a space group without supplying a usable name, number, or operation; a setting alone is not silently promoted to an identification. Models can retain fractional, Cartesian, cylindrical, helical, internal, or mixed coordinates. Coordinate conventions are explicit or explicitly missing, and conversions are derivations.

Atom sites, disorder features, ordinary bonds, periodic bonds, crystal components, and per-phase refinement results carry both readable local IDs and stable global IDs. Ordinary `bonds` are separate from cross-cell `periodic_bonds`, whose cell translation is mandatory. Both require source claims. `source_chemical_representation_ids` links a model to a source chemical representation without authorizing inferred connectivity.

ADP representation distinguishes Uiso/Biso, Ueq/Beq, and Uij/Bij/beta_ij. Completeness labels are constrained by actual reported numerical components. A successful solution needs the selected model but not an invented candidate list; a successful or partial refinement does not force an unreported output model or fit statistic. Multiphase results are state-linked per phase. Source computations may be phase-state or polymer scoped; curator-run CSP and simulations remain derived. Digitized datasets and models link to their calibration and review through `digitization_ids`.

Explicit graph relationships also carry conditional provenance: source-reported edges require basis claims, normalized edges require normalization events, and derived edges require derivation events. Record-structural edges merely express package organization.

## 7. Missing values

Ordinary optional information may be omitted. A critical expected field uses `missing_value` and `missing_reason` so that absence is interpretable.

Current reasons are:

```text
not_reported
not_applicable
unavailable
illegible
ambiguous_in_source
conflicting_in_source
not_yet_extracted
explicitly_unknown_by_authors
```

In particular, `not_reported` is a source condition, whereas `not_yet_extracted` is workflow state. `ambiguous_in_source` means that information is present but not uniquely interpretable. `explicitly_unknown_by_authors` requires direct source evidence.

At module level, `source_report.coverage` records two independent axes for 13 dimensions: polymer identity, samples, phases, diffraction, indexing, cell, symmetry, polymer-chain information, structure models, structure solution, refinement, source computation, and supporting evidence. `source_availability` answers whether the source contains usable information; `extraction_progress` answers how far the project has processed it. An empty collection alone therefore never proves `not_reported`: source coordinates that have not yet been extracted are `source_availability = reported` and `extraction_progress = not_started`.

## 8. Four distinct uncertainty concepts

1. `scientific_uncertainty` is an uncertainty explicitly reported by the authors, such as the standard uncertainty in `7.128(2) Å`. It has three supported forms: a symmetric magnitude, asymmetric minus/plus magnitudes, or lower/upper interval bounds.
2. `review.extraction_confidence` estimates transcription correctness.
3. `digitization_uncertainty` quantifies error introduced by reading values from a figure; `figure_digitization` records axis calibration, method, software, outputs, and review.
4. Propagated uncertainty belongs to a derived result and records how input uncertainties were propagated.

These concepts answer different questions and must never share one generic confidence field. If the source provides no scientific uncertainty, it remains absent.

## 9. Conflict preservation

Text, tables, and supplements can report incompatible values. A `conflict_set` retains every involved `claim_id`, its `conflict_type`, explanatory text, and status. No fixed source-priority rule overwrites a claim.

An optional `conflict_selection` may provide a `preferred_claim_id`, but `selection_status` distinguishes `machine_suggested` from `human_confirmed`. The rationale and review metadata are mandatory. A project preference does not change an unresolved source statement into an author-accepted result, and non-preferred claims remain in the record.

## 10. Revision and immutable release

`record_revision` records `revision_number`, the exact revision's globally unique immutable `revision_global_id`, review/release `status`, creator, time, `previous_revision_global_id`, and change summary. `previous_revision_global_id` points to the immediately preceding immutable revision's `revision_global_id`, never to the logical record's `global_id`; it is required for revision 2 and later. Drafts may be corrected in place. Once a revision is `released`, it should be treated as immutable.

Later corrections retain `record_metadata.global_id` but create a new `revision_global_id` and link the revision chain. New claims identify replaced claims through `replaces_claim_ids`; old claims become `superseded` but are not deleted. Author rejection of a scientific candidate must remain separate from project rejection of an erroneous extraction.

## 11. Why corpus admission is outside the core schema

The current project admission policy requires at least a usable source-reported unit cell or an explicit successful indexing result. Source-type screening is also performed before extraction. These are corpus policies, not definitions of crystallographic data, so `documents.schema.json` deliberately states that corpus eligibility is outside the schema.

The responsibilities are separated as follows:

```text
JSON Schema
  validates types, enums, local requirements, and object structure

admission/release profile
  decides whether the minimum corpus threshold is met

semantic validator
  checks references, evidence coverage, cell/system consistency,
  settings, and periodic connectivity without modifying source values

readiness profiles
  assess refinement reproducibility and CSP, machine-learning,
  and knowledge-graph usability
```

This separation allows corpus policy to change without changing the data format. It also prevents extractors from inventing missing information merely to pass schema validation. Candidates, conflicts, incomplete extraction, and excluded records can remain auditable without being promoted to the accepted corpus.

`refinement_reproducibility` is an independent itemized assessment of publication-level reporting completeness across experiment and data, cell and symmetry, composition and coordinates, occupancy and ADPs, refinement method and parameter treatment, fit statistics, references, and review. It does not run a refinement and does not collapse the result into one quality score.

Embedded validation assessments are also checked by PCX-VAL-001 as versioned snapshots: their profile identity, version and assessment type must match an installed profile, profile-declared outputs must be complete, and recomputable statuses must agree for the same target. Run-specific IDs, timestamps and validator versions are ignored. Task results are recomputed before snapshot integrity is checked, preventing the integrity finding from recursively changing the status under comparison.

## 12. Fidelity checklist

Before release, verify that:

- every `reported_*` datum resolves through `claim_meta.evidence_span_ids` to the primary article or an explicitly linked supplement or correction;
- source values, units, notation, settings, and qualifiers remain recoverable;
- project reference chemistry is marked as not source-reported and is asserted only for an unambiguous common homopolymer with a complete human-reviewed eligibility chain;
- state-dependent crystallographic objects reference the correct `phase_state_id`;
- ordinary and periodic bonds, source-chemistry links, digitization lineage, and per-phase refinement results all resolve;
- the four uncertainty concepts are not conflated;
- all source conflicts and candidate dispositions are retained;
- `extractor_generated` artifacts are not labelled as original source data;
- released claims are revised by replacement rather than silent mutation;
- corpus admission and downstream readiness are computed by versioned rules, not achieved by filling gaps in the source layer.
