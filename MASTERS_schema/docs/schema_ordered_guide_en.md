# PolyCryst v1 Schema Guide, in Record Order

## 1. How to read this guide

One PolyCryst v1 record is one primary literature extraction package: a primary article, its explicitly linked supplements or corrections, and the scientific content reported within that package. It is not a merged record for a polymer or polymorph across many papers.

The architecture enforces three data layers:

```text
source_report
  What the primary article or an explicitly linked supplement or correction reports.

normalization_layer
  Project-created unit, symbol, identifier, and canonical-entity mappings.

derivation_layer
  Project calculations or scientific inferences based on explicit inputs.
```

Normalization and derivation outputs never replace source values. They are marked `not_reported_by_source = true` and retain links to their inputs.

Most source values use one of the common wrappers:

```text
reported_text
reported_boolean
reported_number
reported_numeric
reported_integer
reported_quantity
reported_fraction
reported_numeric_range
reported_vector
reported_group
```

Each wrapper keeps the parsed value, the original `reported_text`, and embedded `claim_meta`. `reported_numeric` is a union: use `reported_number` for a dimensionless value or when the source gives no explicit unit, and `reported_quantity` when the source states a unit. `reported_numeric_range` stores explicitly stated bounds, optional source unit or scale, and the reported bound convention. It is used only when both bounds can be transcribed without scientific inference. `claim_meta` contains a local `claim_id`, stable `global_id`, lifecycle status, `evidence_span_ids`, risk-based review metadata, and optional `replaces_claim_ids`. Critical numerical fields receive separate claims; jointly reported narrative fields may use `reported_group` and shared evidence.

`reported_fraction.value` is deliberately not clipped to 0–1 or 0–100 by JSON Schema. An anomalous source value is retained with its scale and wording, then flagged by semantic review; it is never silently truncated or “corrected.” `scientific_uncertainty` supports three source-reported forms: a non-negative symmetric magnitude (`value`), non-negative asymmetric minus/plus magnitudes, or lower/upper interval endpoints that may themselves be negative. PCX-UNC-005 reviews endpoint ordering only. PCX-NUM-002 likewise reviews a `reported_numeric_range` whose lower bound exceeds its upper bound; neither rule silently swaps source values. Extraction confidence, figure-digitization error, and propagated uncertainty remain separate concepts.

The shared `conditions` object follows this order: temperature, pressure, relative humidity, atmosphere, time or stage, strain, stress, electric field, magnetic field, mechanical loading, and notes. Quantitative single values, reported ranges, qualitative wording, and explicit missing states are supported where appropriate. A phrase such as “room temperature” is preserved as source text rather than converted to an assumed number.

The sections below follow the exact property order in `record.schema.json`. Section 5 follows the exact order inside `source_report`.

## 2. `record_metadata`

`record_metadata` identifies and versions the extraction record.

- `schema_version` is fixed at `1.0.0`.
- `schema_id` is fixed at `urn:polycryst:schema:literature-record:1.0.0`.
- `record_id` is a human-readable local identifier unique within the working collection.
- `global_id` identifies the logical record and remains unchanged across all of its revisions.
- `revision` records, in schema order, `revision_number`, the exact revision's `revision_global_id`, status, creation time, creator, the immediately preceding immutable revision's identifier, and a change summary.
- `language_policy` fixes English `snake_case` keys and bilingual schema descriptions. `source_text_language` records the language of the source text; it does not translate source quotations.
- `extraction_scope_note` describes any record-specific extraction boundary.
- `license` records the applicable record or data licence when known.

The two global identifiers serve different purposes: `record_metadata.global_id` answers “which logical record?”, while `revision.revision_global_id` answers “which exact immutable revision?”. Every new revision retains the former and receives a new latter identifier. `previous_revision_global_id` points to the immediately preceding revision's `revision_global_id`, never to the logical-record ID, and is required when `revision_number` is 2 or greater. Revision status is one of `draft`, `machine_reviewed`, `human_reviewed`, or `released`. A released revision should be treated as immutable. Corrections create a new revision, while replaced source claims remain present with lifecycle status `superseded` and are linked through `replaces_claim_ids`.

## 3. `primary_document`

`primary_document` is the single article around which the extraction package is built.

It records:

- `document_id` and `global_id`;
- `document_type`;
- title, authors, year, journal or publisher information;
- volume, issue, first and last page, article number, and the original reported page text;
- DOI, URI, language, and citation text;
- an optional `source_artifact` describing the actual source file.

Author names may be retained safely in `display_name`. `given_names`, `family_name`, and ORCID are used only when they can be identified reliably.

The schema describes the document presented to it. Corpus admission policy is intentionally outside the core schema; document type alone does not make a record scientifically eligible.

## 4. `associated_resources`

`associated_resources` contains supplements or corrections explicitly linked to the primary article.

Each item has:

- `resource_id` and `global_id`;
- `relation`, either `supplement_to` or `correction_to`;
- required title, which may be a structured missing state for an untitled file, plus optional description, authors, year, DOI, URI, and citation text;
- an `artifact` for the linked file.

An independent article is not an associated resource. It requires its own extraction package. Evidence from a supplement or correction is valid only when that relationship is explicit.

## 5. `source_report`

`source_report` contains only facts, values, models, observations, and processes explicitly reported in the primary document or associated resources. Empty arrays are permitted because absence of extracted objects is not, by itself, evidence that the source did not report them. The `coverage` object gives that distinction explicitly.

Within scientific objects in this layer, `notes` is an author-reported passage represented as a claim-bearing `reported_group`; it is not a free-form curator comment. Curator reasoning belongs in `claim.review.note`, a review event, or the relevant normalization or derivation event.

### 5.1 `artifacts`

`artifacts` lists source data files and extractor-generated derivatives that are not already embedded as the primary document or an associated resource.

An artifact records:

- local and global IDs;
- `origin`: `source_provided` or `extractor_generated`;
- role, availability, URI or relative path;
- media type, SHA-256, size, and description;
- `source_document_or_resource_id`, identifying the primary document or associated resource that supplied a source artifact;
- `derived_from_artifact_ids`, identifying the direct source-file lineage of an extractor-generated artifact;
- a missing reason when unavailable or not reported.

Roles include `correction_document` as well as primary and supplementary documents. `restricted` means the file is known to exist but access is restricted; it is not equivalent to `not_reported`. An extractor-generated CSV, JSON file, table transcription, or digitized curve is never labelled as author-provided original data. Artifact role describes the file; it does not establish scientific provenance without claims and evidence.

### 5.2 `extraction_agents`

`extraction_agents` identifies humans and tools involved in extraction, including OCR systems, rule-based parsers, LLMs, table parsers, and figure digitizers.

Each agent records an `agent_id`, type, name, and optional version, configuration or prompt hash, and organization. This makes a later extraction reproducible without treating the agent as a scientific source.

### 5.3 `evidence_spans`

`evidence_spans` locates the source evidence supporting claims.

An `evidence_span` contains:

- local and global IDs;
- the `source_artifact_id` of the primary PDF or an explicitly linked supplement or correction artifact;
- a locator such as page, section, paragraph, table, row, column, figure, line range, or bounding box;
- optional verbatim text;
- capture method and extraction-agent references;
- review metadata and an ambiguity note;
- an optional artifact containing a crop or transcription.

`source_artifact_id` must resolve to an `artifact.artifact_id` in the primary document, an associated resource, or `source_report.artifacts`; it is not a document or resource ID. It identifies the original carrier of the evidence. The optional evidence-span `artifact_id` usually identifies an auxiliary crop, OCR transcription, or table extract. Semantic validation checks that both references resolve.

Evidence and claims are many-to-many: one table region may support several field-level claims, and one claim may require several source locations. Evidence locates a statement; it does not replace the statement.

### 5.4 `coverage`

`coverage` prevents an empty array from being misread as “the paper did not report this.” It separately records source availability and extraction progress for:

```text
polymer_identity
samples
phases
diffraction
indexing
unit_cell
symmetry
polymer_chain
structure_models
structure_solution
refinement
source_computation
supporting_evidence
```

Every module uses `coverage_status`, with two independent axes.

`source_availability` describes the source:

```text
reported
not_reported
not_applicable
unavailable
illegible
ambiguous_in_source
conflicting_in_source
explicitly_unknown_by_authors
```

`extraction_progress` describes project work:

```text
not_started
partially_extracted
extracted
reviewed_complete
```

For example, an empty `unit_cells` array with `source_availability = reported` and `extraction_progress = not_started` means the paper contains cell data that have not yet been extracted. It must not be converted to `not_reported`. Optional `evidence_span_ids` and a note explain coverage decisions.

### 5.5 `polymer_entities`

`polymer_entities` stores chemical identity exactly as reported by the source.

A `source_polymer_entity` contains:

- local and global IDs;
- reported names and abbreviations, or an explicit `identity_missing` state when the source does not provide an identifiable name;
- reported polymer-family wording, composition type, repeat-unit formula, and repeat-unit molar mass;
- source chemical representations, components, topology, sequence, tacticity, regioregularity, stereochemistry, isotopic labelling, charge, counterions, and end groups;
- source notes.

A `source_chemical_representation` is included only when a structure figure, connection table, SMILES-like string, or other representation appears explicitly in the source or supplement. A standard repeat unit supplied by the PolyCryst project belongs in `normalization_layer.project_reference_chemical_models`, not here.

At least one of `reported_names`, `reported_abbreviations`, and `identity_missing` is required. This permits abbreviation-only papers and unnamed-but-discussed polymer objects without inventing a full name. `identity_missing` describes the source; unfinished extraction is instead represented by `coverage.polymer_identity.extraction_progress`.

### 5.6 `samples`

`samples` represents the physical materials used in the article, separately from the general polymer identity.

A `source_sample` records:

- IDs and linked `polymer_ids`;
- the reported sample label and form;
- number- and weight-average molar mass, dispersity, branching, additives, and preparation history;
- drawing ratio, crystallinity, bulk density, orientation, and notes.

Preparation steps distinguish synthesis, casting, crystallization, annealing, cooling, drawing, compression, solvent treatment, drying, and other operations. Conditions remain source-reported values; unreported processing conditions are not filled from general polymer knowledge.

### 5.7 `phases`

`phases` stores the phase concepts discussed by the source.

A `source_phase` includes:

- IDs;
- linked polymers and samples;
- the author's phase label—or an explicit missing state for an unnamed phase—plus type, description, and stability statement;
- `phase_claim_level` and the `claim_level_basis_claim_ids` supporting that extractor classification;
- links to related phases and notes.

`phase_claim_level` is an extractor classification of the highest successful source claim—`identified`, `indexed`, `space_group_assigned`, `structure_solved`, or `refined`. It is not a verbatim author field and cannot exceed its cited evidence.

A normalized polymorph identity across papers belongs in `canonical_entity_links`; it must not replace the author's phase label.

Requiring `reported_label` therefore does not require an invented name: the value is either the source-reported label or a structured `missing_value`. A local ID such as `phase-01` is record management, not author terminology.

### 5.8 `phase_states`

`phase_states` represents a phase in specified sample(s) under specified conditions.

A `phase_state` links:

- one `phase_id`;
- one or more `sample_ids`;
- an optional reported state label;
- temperature, pressure, humidity, atmosphere, time or stage, strain, stress, electric or magnetic field, and mechanical loading when reported;
- source-reported crystal formula, formula mass, and Z-prime when supplied;
- `crystal_components`, each with local and global IDs, a component role, optional polymer link, reported name or formula, stoichiometry, occupancy, formula mass, and description;
- the reported phase fraction and notes.

State-dependent cell, symmetry, density, chain, morphology, and structure-model records refer to `phase_state_id`. Thus one orthorhombic phase measured at 4.5 K, 100 K, and 300 K is one phase with three states, not one state with three silently merged cells. Missing conditions are not assumed to be ambient.

### 5.9 `diffraction_experiments`

`diffraction_experiments` records source-reported X-ray, neutron, and electron diffraction measurements.

Each experiment provides:

- IDs, sample links, and optional phase-state links;
- experiment type and probe;
- source class, facility, beamline, radiation type, wavelength or energy;
- instrument, device, method, geometry, and detector;
- source-reported scan description;
- calibration, sample mounting and orientation;
- conditions, exposure, processing, software, and notes.

The controlled experiment type supports powder, fibre, single-crystal, WAXD, GIWAXS, SAXS, electron, two-dimensional, and other diffraction. The reported geometry and method remain available as source claims rather than being reduced to the controlled class alone.

### 5.10 `supporting_observations`

`supporting_observations` is a lightweight structure for non-diffraction evidence used by the authors to support a crystallographic conclusion.

Supported method families include solid-state NMR, infrared, Raman, density, SAXS, thermal analysis, microscopy, and other spectroscopy. Each observation links samples and optional phase states, records conditions, and states its structural relevance, reported observation, author interpretation, and associated datasets.

This section captures the structural constraint supplied by the method; it is not a general polymer-property database.

### 5.11 `datasets`

`datasets` represents reported peak lists, reflection tables, structure-factor tables, indexed reflections, one-dimensional profiles, two-dimensional patterns, coordinate tables, and other reported tables.

Important fields are:

- IDs, experiment link, and phase-state links;
- `dataset_type`;
- `source_origin`: source machine-readable, direct text, table transcription, OCR table, or digitized figure;
- processing level and availability;
- artifact and provenance-sidecar references, plus required `digitization_ids` when `source_origin = digitized_from_figure`;
- inline reflections or profile points;
- axis and intensity semantics;
- resolution, completeness, redundancy, mean I/σ(I), `r_int`, reduction description, excluded regions, missing status, and notes.

Each reflection has a stable `datum_id`. h, k, l, d-spacing, angle or Q, measured and calculated intensity, F and F², overlap, observed status, and exclusion reason remain separately traceable. Profile points likewise keep observed, calculated, background, and optional weight values.

Small tables may be inline. Large tables should normally be stored as artifacts with a provenance sidecar. `digitized_from_figure` values require digitization metadata and uncertainty and are not equivalent to an author-provided numerical table.

### 5.12 `indexing_results`

`indexing_results` records successful, candidate-only, ambiguous, and failed indexing attempts reported by the source.

An `indexing_result` contains:

- IDs and `phase_state_id`;
- input datasets;
- status with required basis claims, reported method, software, unindexed peaks, and author conclusion;
- all indexing candidates.

Each candidate refers to a standalone `unit_cell_id`, optionally a `symmetry_id`, and records author disposition, rank, figure of merit, selection or rejection reason, and required basis claims. `accepted_solution` requires candidates and a `selected_candidate_id`; candidate-only and ambiguous results require candidates, while a reported failure may legitimately contain none. All reported candidates are retained. “Not selected” does not automatically mean scientifically rejected.

### 5.13 `unit_cells`

Each `unit_cell` is a standalone, state-specific source object.

It records:

- local and global IDs and `phase_state_id`;
- `reported_completeness`;
- `author_disposition` and basis claims;
- the reported determination context;
- a, b, c, alpha, beta, gamma, volume, crystal system, Bravais lattice, setting, Z, and notes.

`reported_completeness` distinguishes all six explicitly reported parameters, a metric reconstructable from reported symmetry, a partial cell, and an ambiguous cell. Angles implied by a crystal system are not inserted as author-reported angles. They belong in a derivation event.

Candidate and conflicting cells remain separate objects. A normalized or standard cell never overwrites the reported setting.

### 5.14 `symmetry_assignments`

`symmetry_assignments` records an accepted, candidate-only, ambiguous, or failed source assignment for a phase state.

The embedded `space_group` may retain:

- Hermann–Mauguin and Hall names;
- International Tables number;
- `identifier_missing` when a group is discussed but no usable identifier or operation is reported;
- setting, origin choice, unique axis;
- reported symmetry operations.

At least one of HM name, IT number, Hall name, symmetry operations, or `identifier_missing` is required; a setting alone is not a space-group identification. The assignment also stores candidates, systematic absences, source rationale, and basis claims. Historical and non-standard symbols are retained exactly. A project lookup of an IT number or a standard-setting transformation belongs in normalization or derivation, depending on whether scientific transformation is required.

### 5.15 `polymer_crystal_features`

`polymer_crystal_features` captures polymer-specific crystal information for a phase state:

- chain axis and vector;
- fibre repeat and repeat units per fibre repeat;
- chains per unit cell;
- conformation and helix notation;
- parallel, antiparallel, or other chain-direction relationship;
- setting angle, axial shift, and packing description;
- explicitly reported periodic bonds;
- occupational, conformational, orientational, chain-direction, rotational, stacking, paracrystalline, vacancy, or average-structure disorder;
- two-dimensional lattice and diffuse-scattering descriptions.

Periodic bonds require their own claim. They are not generated from coordinates and then represented as though the authors reported them.

Each `disorder_feature` has a local `disorder_id` and stable `global_id`, followed by disorder type, source description, and the source-reported Boolean indicating whether it was modeled.

### 5.16 `density_observations`

`density_observations` stores density values linked to a phase state and, where relevant, a structure model.

The type distinguishes source-reported crystal density, crystal density calculated by the source authors, measured bulk density, amorphous density, apparent density, and other cases. A density calculated later by the PolyCryst project belongs in `derivation_layer`, even if it uses the same cell and Z.

### 5.17 `morphology_observations`

`morphology_observations` stores local and global IDs, the linked phase state, lamellar thickness, long period, fold description, orientation factor, and related descriptions.

Morphology is kept separate from the unit-cell model. A lamellar surface fold is not the same object as a periodic bond or chain conformation inside the crystallographic cell.

### 5.18 `structure_models`

`structure_models` stores all source-discussed atomic or pseudo-atomic models, including accepted, preferred, candidate, alternative, rejected, unresolved, failed, and not-stated dispositions.

Each model records:

- IDs and `phase_state_id`;
- optional unit-cell and symmetry references;
- model role and author disposition;
- capture origin: direct table, source machine-readable data, direct prose, or figure digitization;
- completeness, coordinate type, coordinate scope, and coordinate convention;
- atom sites and links to corresponding source chemical representations;
- ordinary intra-cell `bonds` separately from cross-cell `periodic_bonds`;
- hydrogen treatment, disorder links, setting description, status-basis claims, figure-digitization IDs, and artifacts.

Each atom site has a local ID and stable global ID, label, representation (`atom`, `united_atom`, or `pseudoatom`), element or composition, coordinate type and coordinates, occupancy, Wyckoff information, ADP, disorder group, and symmetry-unique status. Fractional and Cartesian coordinates use a triplet; Cartesian coordinates require the source unit. Cylindrical and helical positions retain radial, azimuthal, and axial components plus their convention. Internal coordinates retain typed bond-length, angle, torsion, helical, or other parameters and atom references. A mixed model requires a coordinate type for every site. Cylindrical, helical, internal, and mixed models require an explicit or explicitly missing coordinate convention; conversions belong in the derivation layer.

Ordinary and periodic bonds each have a local `bond_id`, global ID, source claim, and atom references; a periodic bond additionally requires a cell-translation vector. Rule PCX-MOD-011 checks this separation, while PCX-MOD-012 checks that `source_chemical_representation_ids` resolve. Neither rule generates bonds or chemical mappings from coordinates.

ADP supports `Uiso`, `Biso`, `Uij`, `Bij`, `beta_ij`, `none`, and `unknown`. Its field order is `parameterization`, `component_completeness`, `isotropic`, `equivalent_isotropic_parameterization`, `equivalent_isotropic`, the six anisotropic components, `components_missing`, `convention_description`, and `constraint_description`. `isotropic` is Uiso/Biso; an author-reported Ueq/Beq is stored separately and paired with its equivalent-isotropic parameterization. Numeric components use `reported_numeric`, so an omitted source unit is not invented. `all_six_explicitly_reported` requires six actual reported numerical components; `symmetry_or_constraint_reconstructable` and `partial` require at least one reported numerical component, while `values_not_reported` requires an explicit grouped missing state and prohibits reported numerical components. `beta_ij`, `Uij`, and `Bij` are not silently interchanged.

`model_role`, `author_disposition`, and `capture_origin` answer different questions and must not be collapsed. A figure-digitized model can still be accepted or rejected by the authors; a refined model may have been captured from a table or machine-readable source.

### 5.19 `structure_solutions`

`structure_solutions` records the source-reported process used to obtain candidate or selected structure models.

Fields include:

- IDs and `phase_state_id`;
- status and reported method;
- primary and secondary method labels;
- input datasets and models;
- search variables and objective terms;
- software and independent-run count;
- every candidate, selected model, required status-basis claims, and author conclusion.

Candidate entries retain author disposition, rank, objective value, energy, diffraction agreement, selection or rejection reason, and required disposition-basis claims. An unresolved candidate or process failure must not be converted to a universal negative label for machine learning.

`reported_success` requires a `selected_model_id`, but it does not require an invented candidate list when the source reports no candidates. `candidates_only` does require the reported candidates.

### 5.20 `refinements`

`refinements` records source-reported structure or pattern refinement.

It contains, in schema order:

- IDs, one or more `phase_state_ids`, optional `primary_phase_state_id`, status, refinement type, and reported method;
- source-reported target function;
- input datasets and models and output models;
- optional `phase_specific_results` for each phase in a joint multiphase refinement;
- structure-factor basis and weighting scheme;
- profile, background, and preferred-orientation models;
- restraints, constraints, fixed parameters, and soft penalties in one typed list;
- refined-parameter and parameter-correlation descriptions;
- refinement sequence and parameter counts;
- hydrogen treatment;
- fit statistics, software, convergence or failure description, required status-basis claims, and artifacts.

Each `phase_refinement_result` has a local `phase_result_id`, stable global ID, `phase_state_id`, and at least one reported output model, phase fraction, fit-statistics block, or notes. Overall and per-phase results are kept distinct.

Fit statistics retain separate R factors, goodness of fit, chi-squared, and custom values. A lower R value is not, by itself, validation of an atomic model. Refinement status records what the source reports: successful, partial, failed, method only, or ambiguous. A successful or partial status does not force an output model or fit statistic that the source omitted; completeness is assessed separately. A reported failure does require its failure description.

### 5.21 `source_reported_computations`

`source_reported_computations` contains only computations explicitly reported by the source authors.

It records local and global IDs, optional phase-state links, optional polymer links, purpose, method, software, input and output models, reported results, author disposition, required disposition-basis claims, and artifacts. At least one phase-state, polymer, input-model, or output-model context is required. This permits a source computation to concern either a defined crystalline state or a polymer-level conformation not yet assigned to one state.

A calculation run later by a curator or migration tool is not placed here. Its result belongs in `derivation_layer` or a separate computation system.

### 5.22 `figure_digitizations`

`figure_digitizations` documents values obtained from a source figure rather than an explicit numerical table.

Each record identifies its evidence span, digitization method and software, axis calibration points and units, output artifacts, review, and notes. Digitized numerical values carry `digitization_uncertainty`. A digitized dataset or structure model must point back through `digitization_ids`. Figure digitization is a source-extraction method, not author-provided raw numerical data.

### 5.23 `advanced_extensions`

`advanced_extensions` is the source-report extension point for uncommon structures such as superspace groups, incommensurate modulation, or complex diffuse scattering.

Every advanced extension has an `extension_id`, stable `global_id`, `phase_state_id`, typed extension class, and source-claim-bearing description. Common three-dimensional cells, fibre repeats, two-dimensional lattices, average structures, and usual polymer disorder remain in the core objects. Rare advanced cases are described here rather than forcing inappropriate core fields.

## 6. `normalization_layer`

`normalization_layer` contains reversible project mappings and reference links. It has three arrays in this order.

### 6.1 `canonical_entity_links`

These link a source polymer, family, polymorph, or component to a canonical registry entity. Each link records mapping strength, registry and version, source claim basis, method, confidence, and review.

An exact, close, family-only, possible, or unresolved mapping is a project statement. It does not replace the source name or phase label.

### 6.2 `project_reference_chemical_models`

These supply a machine-readable repeat unit or graph only when a source polymer is established, through a human-reviewed canonical-entity link, as an unambiguous common homopolymer for the stated registry version. In schema order, each model records its local and global IDs, `source_polymer_id`, `canonical_entity_link_id`, `canonical_polymer_global_id`, fixed `eligibility_scope = unambiguous_common_homopolymer`, human-readable `eligibility_basis`, representation type and value, optional connection labels and stereochemical scope, registry, both layer guards, and review.

They are always in `normalization_layer`, with `project_reference_only = true` and `not_reported_by_source = true`. The chain is source polymer → reviewed canonical link → canonical polymer → project reference model. It is not a source-extraction fact and is never copied into `source_chemical_representations`. If composition, sequence, connectivity, or stereochemistry prevents an unambiguous common-homopolymer identity, no eligible reference model is asserted.

### 6.3 `normalization_events`

Each event records inputs, operation class, rule and version, optional software or reversible transformation, outputs, review, and time. Operations include lexical, unit, symbol, identifier, entity, setting, and coordinate normalization.

An input reference to an object inside the record requires its `local_id`. An `external_registry_entity` instead requires a globally resolvable `global_id`; a local alias is optional and must not be invented merely to satisfy the schema.

Every output declares `value_origin = normalized` and `not_reported_by_source = true`. A transformation that introduces a scientific inference belongs in `derivation_layer` instead.

## 7. `derivation_layer`

`derivation_layer.derivation_events` stores project calculations and scientific inferences.

Each event records:

- all claim, entity, normalization, derivation, artifact, or external-registry inputs;
- derivation type;
- assumptions;
- method name, version, equation or algorithm, and software;
- an optional basis, origin, coordinate, supercell, or subcell transformation;
- typed outputs;
- `uncertainty_propagation`;
- review and execution time;
- `not_reported_by_source = true`.

Examples are cell volume, implied cell angles, density, space-group identification, setting and coordinate transformations, hydrogen reconstruction, diffraction simulation, energy evaluation, and periodic-chain models.

Derived outputs may be used for readiness assessments, but they do not increase what the source itself reported.

## 8. `conflict_sets`

`conflict_sets` preserves mutually incompatible source claims instead of selecting one by overwrite.

A set records:

- IDs and conflict type;
- every involved `claim_id`;
- status: unresolved, explained, or selection available;
- description;
- optional `conflict_selection`.

A selection records a `preferred_claim_id`, rationale, review, and whether it is `machine_suggested` or `human_confirmed`. The non-preferred claims remain active historical evidence. A project preference never changes an author-unresolved question into an author-accepted result.

## 9. `relationships`

`relationships` represents typed graph edges between entities.

Each relationship has subject, predicate, object, layer, optional mapping strength, basis claims or transformation IDs, confidence, and review. The layer controls required provenance: `source_reported` requires `basis_claim_ids`, `normalized` requires `normalization_ids`, and `derived` requires `derivation_ids`; `record_structural` is an internal organizational edge. `relationship_layer` distinguishes:

```text
source_reported
record_structural
normalized
derived
```

For example, a model-to-phase-state link is structural; a source statement that one phase transforms into another is source-reported; a cross-paper polymorph match is normalized. Cross-document identity must not be written back into the source layer.

## 10. `review_events`

`review_events` records explicit risk-based decisions about any core document, artifact, source entity or process, as well as claims, evidence, normalization/derivation events, conflict selections, candidate labels, relationships, and readiness assessments. Controlled target types include `crystal_component`, `atom_site`, `bond`, `periodic_bond`, `indexing_candidate`, `phase_refinement_result`, and `advanced_structure_extension`, as well as their parent objects, so high-risk review can target the precise item rather than `other`.

Each event records:

- IDs;
- risk category and level;
- one or more targets, optionally down to a field;
- decision, rationale, reviewer, and time;
- review-policy ID and version.

High-risk categories include low-confidence OCR, figure digitization, non-standard settings, coordinate transformations, entity resolution, conflict preference, candidate labels, periodic connectivity, and large-table transcription. Human verification may confirm that the source is genuinely ambiguous or conflicting; it does not have to resolve the scientific issue.

## 11. `validation_report`

`validation_report` is optional for drafts but required when `record_metadata.revision.status = released`.

It records:

- report and schema IDs;
- schema validity;
- semantic rule-set ID and version;
- generation time and validator version;
- `findings`;
- multidimensional `assessments`;
- open fatal and error counts.

`semantic_finding` records a stable rule ID, result, severity, status, affected entities and JSON pointers, related claims and evidence, blocked readiness dimensions, and remediation notes. A finding reports a problem; it must never mutate a source value.

Readiness is not one overall score. Versioned assessments cover:

```text
source_fidelity
evidence_coverage
risk_review
minimum_scope_c
crystallographic_consistency
refinement_reproducibility
csp_source_input_complete
csp_energy_search_ready
csp_diffraction_guided_ready
ml_eligibility
kg_linkability
```

Each assessment states its profile and version, status, basis, available inputs, missing items, ambiguities, conflicts, review-required items, and blocking or warning rules. `basis` makes clear whether an assessment used source reports only, normalized data, derived data, or project reference chemistry.

`refinement_reproducibility` is an itemized publication-level reporting-completeness assessment. It does not rerun or complete a refinement and does not replace its missing, ambiguous, conflicting, and review-required item lists with a single quality score.

PCX-VAL-001 treats every embedded assessment as a versioned snapshot. Its `profile_id` must resolve to an installed profile; `profile_version` and `assessment_type` must agree; and all output fields declared by the profile set must be present. When the current validator can recompute the same `target_refs`, the embedded and recomputed status must match. `assessment_id`, `global_id`, `evaluated_at`, and `validator_version` are ignored as legitimate run-specific metadata. Task assessments are recomputed before this integrity rule runs, so the rule's own finding cannot recursively change the status being compared. Failure means that the validation report is stale or incomplete, not that source values are automatically changed.

Corpus admission and readiness remain separate. A record can be faithfully extracted yet not be CSP-ready; a candidate-rich failed solution may be valuable for machine learning; a record can fail the current minimum-scope policy without being structurally invalid JSON.

## 12. `extensions`

`extensions` stores namespaced content not represented by the core schema. Every key must have a namespace-like form such as:

```text
polycryst_migration:legacy_pointer_map
institution_x:special_detector_metadata
```

Extensions must not duplicate a core field merely to bypass validation, and they must not be used to place normalization or derivation data inside the source layer. A broadly useful extension should become a reviewed future module.

## 13. Cross-cutting missing-data rules

Module-level absence is described by `source_report.coverage`. Field-level absence for a critical expected value uses `missing_value` and a specific `missing_reason`:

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

`not_reported` and `not_yet_extracted` are not interchangeable. A missing or empty legacy field does not prove that the paper failed to report it. `explicitly_unknown_by_authors` requires direct evidence of that author statement. Ordinary optional fields may be omitted when they are outside the source's scope, but readiness logic must use coverage and field state rather than count empty arrays.

## 14. Cross-cutting uncertainty rules

Four uncertainty concepts remain separate:

1. `scientific_uncertainty`: uncertainty explicitly reported by the authors.
2. `review.extraction_confidence`: confidence that extraction or transcription is correct.
3. `digitization_uncertainty`: error introduced by reading a figure.
4. `propagated_uncertainty`: uncertainty calculated for a derived result.

An extraction confidence of 0.99 is not a 1% experimental uncertainty. If the source gives no standard uncertainty, none is invented. Propagated uncertainty remains attached to the derivation and is not written back into the source claim.

## 15. Release checklist

Before setting a revision to `released`, verify that:

- every source-reported critical value resolves to valid claims and evidence spans;
- `coverage` distinguishes source availability from extraction progress;
- source, normalization, and derivation layers are not mixed;
- all state-dependent objects reference the correct `phase_state_id`;
- candidates, rejected results, failures, and source conflicts remain present;
- non-standard-setting and coordinate transformations are explicit and reviewed;
- the four uncertainty concepts are not conflated;
- source-provided and extractor-generated artifacts are distinguished;
- open fatal and error findings satisfy the release policy;
- the current validation report and readiness profiles were generated using versioned rules;
- any later correction will create a new revision rather than silently altering this release.
