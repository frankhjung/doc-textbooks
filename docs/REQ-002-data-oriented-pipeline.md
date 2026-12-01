---
status: completed
---

# REQ-002: Data-Oriented Site Pipeline

We refactored [build_site.py](../scripts/build_site.py) to model textbooks with
a single immutable `TextbookEdition` algebraic data type and native PEP 695
union return types (`tuple[TextbookEdition, ...] | ValidationError`), rather
than multi-stage intermediate records (`DiscoveredBook`, `TextbookSource`,
`IndexEntry`, `SitePlan`), custom `Ok`/`Err` wrappers, or `Protocol` capability
interfaces.

URL-encoded link targets (`href`, `thumbnail_href`) and normalised search text
(`search_text`) are pure derived properties on `TextbookEdition`, making
inconsistent paired thumbnail paths and names unrepresentable while preserving
all external [REQ-001](REQ-001-initial-site.md) behaviour.

## Considered Options

- **Minimal or rich `Protocol` capability interfaces:** Rejected because
  filesystem traversal and Pillow image encoding are local-substitutable via
  `tmp_path` in tests; adding `Protocol` boundaries and test adapters would
  increase boilerplate without a second production storage backend.
- **Data-oriented pure pipeline (chosen):** Concentrates discovery, validation,
  sorting, and HTML rendering around plain immutable values and pure functions,
  keeping all side effects in a thin shell at `main()`.

## Consequences

- `scripts/build_site.py` shrinks from 12 classes to 6 and removes redundant
  intermediate mappings and DOM tag-stack tracking (`VOID_ELEMENTS`).
- Should a remote or non-filesystem asset source be added later, a `Protocol`
  boundary can be introduced around `discover_books` and `_write_site` without
  altering the pure planning core.
