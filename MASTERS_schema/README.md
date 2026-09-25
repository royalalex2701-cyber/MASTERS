# PolyCryst literature extraction schema v1.0.0

This package represents one primary polymer-crystallography article together with its explicitly linked supplementary material and corrections. Its central invariant is that source-reported content is never overwritten by normalized or derived content.

The v1 project scope is restricted to single organic homopolymers with one unambiguous constitutional repeat unit. Copolymer composition, comonomer ratio, copolymer sequence and polymer-blend ratio fields are intentionally absent. One article may still describe multiple distinct homopolymers, but each sample and each crystalline phase may link to only one polymer identity.

Use `schema/record.schema.json` with the other modular schemas during development, or use the standalone bundle at `dist/polycryst-literature-record-1.0.0.schema.json` for distribution.

Key directories:

- `schema/`: modular JSON Schema 2020-12 sources;
- `dist/`: generated standalone schema;
- `examples/`: six valid records covering minimum scope, complete refinement, conflicts, figure digitization, a project-reference repeat unit, and accepted/rejected candidates;
- `mappings/`: non-duplicating CIF interoperability mappings;
- `rules/`: source policy, semantic checks, risk review and readiness profiles;
- `docs/`: ordered field guide and design rationale;
- `migration/`: v0.3-to-v1 guidance;
- `scripts/`: bundle, validation and regression-test tools.

The validation scripts require Python 3.10 or newer and `jsonschema`. Install the dependency range once from the project root:

```powershell
python -m pip install -r MASTERS_schema/requirements.txt
```

Then run:

```powershell
python MASTERS_schema/scripts/bundle_schema.py
python MASTERS_schema/scripts/run_tests.py
python MASTERS_schema/scripts/validate_record.py MASTERS_schema/examples/minimum_indexed_record.json
```

Corpus selection and the minimum-scope-C requirement are workflow profiles, not core JSON Schema restrictions. This lets drafts and faithfully incomplete historical reports be recorded without inventing missing data.

The schema stores and audits extraction records; it does not itself perform indexing, structure solution, CSP search, or refinement. Source process status records what the authors reported. Publication-level completeness and downstream usability are separate versioned assessments.

The current source model includes 13 independent coverage dimensions; source-linked artifact lineage; reported numeric ranges without silent bound swapping; unclipped source fractions with semantic anomaly review; symmetric, asymmetric, and interval scientific uncertainties; extended sample conditions; phase-state crystal composition; explicitly missing space-group identifiers; fractional, Cartesian, cylindrical, helical, internal, and mixed coordinates; separate Uiso/Biso, Ueq/Beq, and anisotropic ADPs; distinct ordinary and periodic bonds; source-chemistry links; digitization lineage; multiphase refinement results; polymer- or phase-scoped source computations; conditional relationship provenance; logical-record and immutable-revision IDs; and local plus global IDs for fine-grained scientific objects.

A project-reference repeat unit is allowed only for an unambiguous common homopolymer. It must link a `source_polymer_id` through a human-reviewed `canonical_entity_link_id` to `canonical_polymer_global_id`, record `eligibility_scope = unambiguous_common_homopolymer` and a human-readable `eligibility_basis`, and remain `project_reference_only = true` and `not_reported_by_source = true` in `normalization_layer`. It is never a fact extracted from the article.
