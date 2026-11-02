# Flow Diagnostics diagnostic-input audit

Status: locked input audit for the initial rule set.

This document audits the persisted reconstruction produced by `FlowCaseBuilder` and records only the runtime-evidence dependencies needed by the final rule matrix. The complete runtime-evidence audit was completed separately and is not repeated here.

## Audit boundaries and status meanings

- `SUPPORTED` means the positive diagnostic can be proved deterministically from columns or JSONB already persisted on `ReconstructedFlowCase`. Persisted `case_file` JSON is direct reconstruction data, not referenced runtime evidence.
- `SUPPORTED BY REFERENCE` means the reconstructed case does not contain the required fact, but its persisted evidence references lead to an existing deterministic fact in `raw_runtime_events`.
- `UNSUPPORTED` means the required fact is absent even after existing referenced runtime evidence is loaded.
- A nullable field supports a rule only when the required positive value is present. Null does not acquire a meaning that is not declared by the current schemas.
- The two missing-completion rules below describe absence from the evidence snapshot used for reconstruction. No persisted deadline, timeout, or closed-observation-window fact exists.
- The audit covers 15 candidates: 10 `SUPPORTED`, 3 `SUPPORTED BY REFERENCE`, and 2 `UNSUPPORTED`.

## Persisted `ReconstructedFlowCase` field inventory

The ORM model is `app.features.flow_reconstruction.models.ReconstructedFlowCase`; the table is `reconstructed_flow_case` (`app/features/flow_reconstruction/models.py:28-209`). The repository persists the builder output without changing its values (`app/features/flow_reconstruction/repository.py:153-207`; `app/features/flow_reconstruction/reconstructor.py:44-54`).

| ORM attribute | Database column | Type and nullability | Storage form | Persisted fact and diagnostic relevance |
|---|---|---|---|---|
| `id` | `id` | UUID, primary key, non-null, generated | Scalar | Reconstructed-case identity. |
| `project_id` | `project_id` | UUID, non-null, FK to `threadline_project.id`, cascade delete | Scalar | Project ownership and the project half of the evidence lookup scope. |
| `flow_id` | `flow_id` | `varchar(128)`, non-null | Scalar | Runtime-flow identity and the flow half of the evidence lookup scope. Unique with `project_id`. |
| `service_name` | `service_name` | `varchar(150)`, nullable | Scalar | Service selected from the request completion event, otherwise the request start event. |
| `source_version_key` | `source_version_key` | UUID, nullable | Scalar | Builder-selected source version. It is not a runtime-evidence FK. |
| `environment` | `environment` | `varchar(80)`, nullable | Scalar | Environment selected from the request completion event, otherwise the request start event. |
| `terminal_state` | `terminal_state` | `varchar(32)`, non-null; constrained to `completed`, `failed`, `incomplete`, or `unknown` | Scalar | Status of the latest event whose `is_terminal` value is true; `incomplete` means no such event existed. It is not HTTP-specific. |
| `started_at` | `started_at` | timezone datetime, nullable | Scalar | Timestamp of the selected first HTTP request-start event. |
| `completed_at` | `completed_at` | timezone datetime, nullable | Scalar | Timestamp of the selected last HTTP request-completion/failure event. |
| `duration_ms` | `duration_ms` | integer, nullable | Scalar | Selected HTTP completion duration rounded to an integer, or request start-to-completion elapsed time. |
| `http_method` | `http_method` | `varchar(16)`, nullable | Scalar | HTTP method from the selected request completion event, otherwise the start event. |
| `http_route` | `http_route` | `varchar(500)`, nullable | Scalar | HTTP route from the selected request completion event, otherwise the start event. |
| `http_status_code` | `http_status_code` | integer, nullable | Scalar | HTTP response status from the selected request completion/failure event only. |
| `has_error` | `has_error` | boolean, non-null, default false | Scalar | True when `case_file.errors` is non-empty. It proves at least one `has_error` event, not an explicit exception by itself. |
| `error_count` | `error_count` | integer, non-null, default zero | Scalar | Count of events whose persisted `has_error` flag is true; not a distinct-exception count. |
| `db_query_count` | `db_query_count` | integer, nullable | Scalar | SDK query count copied from the builder-selected last DB-telemetry-bearing event. It is not recomputed or summed by the builder. |
| `db_duration_ms` | `db_duration_ms` | integer, nullable | Scalar | SDK total DB duration copied from that selected event and rounded to an integer. |
| `reconstruction_version` | `reconstruction_version` | integer, non-null, default one | Scalar | Version of the deterministic reconstruction contract. Current builder value is `1`. |
| `evidence_event_count` | `evidence_event_count` | integer, non-null | Scalar | Number of runtime events included in this reconstruction. |
| `evidence_hash` | `evidence_hash` | `varchar(64)`, non-null | Scalar | SHA-256 digest of the builder's selected normalized event fields in deterministic event order. |
| `case_file` | `case_file` | JSONB, non-null | JSON | Full persisted reconstruction: selected request, ordered timeline, operation tree, selected DB summary, extracted errors, evidence references, and source-version selection. |
| `case_metadata` | `metadata` | JSONB, non-null, default `{}` | JSON | Builder provenance. Current keys are `builder` and `reconstruction_version`. The Python attribute differs because `metadata` is reserved by SQLAlchemy. |
| `created_at` | `created_at` | timezone datetime, non-null, database `now()` | Scalar | Persistence timestamp. It is not a flow-completion deadline or evidence-closure timestamp. |
| `updated_at` | `updated_at` | timezone datetime, non-null, database `now()`/on-update | Scalar | Last reconstructed-case row update time. It is not a runtime event timestamp. |

`project`, `source_link`, and `public_project_id` are ORM relationships/properties, not persisted columns on this table (`app/features/flow_reconstruction/models.py:43-55`).

### Actual persisted `case_file` contract

The following is the JSON shape actually built and saved by `FlowCaseBuilder` (`app/features/flow_reconstruction/builder.py:92-119`). UUID and date/datetime values are serialized to JSON strings before persistence (`builder.py:74-90`).

| JSON path | Exact fields | Diagnostic fact represented |
|---|---|---|
| `case_file.case` | `project_id`, `flow_id`, `reconstruction_version` | Case identity and reconstruction contract version. |
| `case_file.source_version` | `source_version_key`, `source_event_id`, `selection_rule` | Selected source version, the event responsible for the selection, and one of `terminal_keyed_event`, `latest_keyed_event`, or `no_keyed_event`. |
| `case_file.request` | `service_name`, `environment`, `started_at`, `completed_at`, `duration_ms`, `http_method`, `http_route`, `http_url`, `http_status_code`, `start_event_id`, `completion_event_id` | Builder-selected HTTP lifecycle. `completion_event_id` is the last recognized HTTP completion/failure; `start_event_id` is the first recognized HTTP start. |
| `case_file.timeline[]` | `event_id`, `event_kind`, `event_family`, `event_phase`, `status`, `timestamp`, `operation_id`, `parent_operation_id`, `has_error`, `is_terminal`, `duration_ms` | Ordered, per-event lifecycle/status/error and operation-link evidence. Timeline order is the builder's deterministic order. |
| `case_file.operations[]` and recursive `.children[]` | `operation_id`, `parent_operation_id`, `event_ids`, `event_kinds`, `event_count`, `started_at`, `completed_at`, `status`, `has_error`, `error_count`, `children` | Persisted operation grouping and parent/child tree. `status` is the last event's status. `started_at` and `completed_at` are the first and last event timestamps, not proof of lifecycle start/completion phases. |
| `case_file.db` | `telemetry_present`, `query_count`, `duration_ms`, `failed_query_count`, `slow_query_count`, `unique_fingerprint_count`, `repeated_fingerprint_count`, `db_system`, `db_driver`, `source_event_id` | SDK DB aggregates copied from the last event with any normalized DB telemetry. `source_event_id` identifies that selected event. This object is not a flow-wide recomputation. |
| `case_file.errors[]` | `event_id`, `event_kind`, `event_family`, `event_phase`, `operation_id`, `error_type`, `error_message`, `timestamp` | One item for every event with `has_error == true`. Non-null `error_type` and `error_message` prove that an explicit ingested error object existed; failed status alone can also create an item with null error details. |
| `case_file.evidence` | `event_count`, `event_ids`, `first_event_id`, `last_event_id`, `first_event_timestamp`, `last_event_timestamp`, `evidence_hash` | Complete logical references to the runtime events used, evidence bounds, and deterministic evidence digest. |

The persisted builder shape and the response schema are not identical. `ReconstructedCaseFile` declares `db_summary` and `warnings`, but the builder persists `db` and `source_version` and does not persist `db_summary` or `warnings` (`app/features/flow_reconstruction/schemas.py:14-22`; `builder.py:102-119`). This does not remove `db` or `source_version` from JSONB. It means the response projection is not a complete inventory of the stored `case_file`.

## FlowCaseBuilder calculation and persistence audit

### Ordered event information

- The builder sorts by `event_timestamp`, then `received_at`, then database row `id` (`builder.py:121-132`). The resulting order is persisted in `case_file.timeline`, `case_file.evidence.event_ids`, and each operation's ordered `event_ids`.
- Per-event `received_at` and database row `id` are not copied into `case_file`; only the resulting order and SDK `event_id` survive in reconstruction. These are **NOT COPIED INTO RECONSTRUCTION**, not newly calculated facts; they remain on referenced runtime evidence.
- The transient `ordered_events` collection is not stored as ORM objects. Its diagnostically relevant normalized subset and order are persisted in the timeline.

### Request start/completion selection

- The first recognized HTTP start and last recognized HTTP completion/failure are selected. Their IDs, timestamps, and selected request fields are persisted in `case_file.request`, with core values duplicated into scalar columns (`builder.py:134-223`).
- The internal `source_event = completion_event or start_event` choice has no separate `source_event_id` field. Its identity is still deterministic from the persisted `completion_event_id` and `start_event_id`.
- Whether request duration came from the completion event's `duration_ms` or from timestamp subtraction is **CALCULATED BUT NOT PERSISTED**. Only the resulting integer duration is saved.
- Start/completion candidacy is evaluated for every event. The candidacy results for non-selected events are **CALCULATED/FILTERED BUT NOT PERSISTED** as selection provenance. Their events remain in the persisted timeline.

### Terminal-event and state derivation

- The builder filters all `is_terminal == true` events, selects the latest, and derives `terminal_state` only from that event's lower-cased `status` (`builder.py:474-496`). The resulting state is persisted.
- The selected latest terminal event's ID and the terminal-event count/list are **CALCULATED BUT NOT PERSISTED** as explicit terminal-selection fields. The timeline retains ordered `event_id`, `is_terminal`, and `status` operands.
- Terminal derivation is not limited to HTTP. Current ingestion classification marks completed, failed, and dropped events terminal for every event family.

### Operation tree construction

- Events are grouped by non-null `operation_id`; the recursive operation tree, node event IDs/kinds, final status, and error aggregates are persisted (`builder.py:248-318`, `379-389`).
- The transient flat `grouped_events`, `parent_to_children`, and `operation_nodes` maps are **CALCULATED BUT NOT PERSISTED** in their flat forms. Valid relationships survive as the recursive tree.
- Events with `operation_id == null` are excluded from operation aggregation. The explicit excluded-event list/count is **CALCULATED/FILTERED BUT NOT PERSISTED**; those events remain in `case_file.timeline`.
- A conflicting set of non-null parent IDs for one operation is detected and raises `ValueError` (`builder.py:516-535`). The conflict is **CALCULATED BUT NOT PERSISTED** because reconstruction aborts before a case is saved.
- Components with no root, including parent cycles, can have operation nodes constructed but omitted from the returned root list. Those constructed nodes are **CALCULATED BUT NOT PERSISTED** in `case_file.operations`; their individual events remain in the timeline.

### Missing parent operations

- The builder explicitly evaluates that a referenced parent operation has no node, promotes the child into the top-level operation list, and retains the child's non-null `parent_operation_id` (`builder.py:291-318`).
- An explicit `is_orphaned` fact, orphan list/count, or warning is **CALCULATED BUT NOT PERSISTED**. The code contains a TODO to surface an orphan warning.
- The structural outcome is persisted: under reconstruction version 1, a top-level operation with non-null `parent_operation_id` is a promoted orphan. Consuming this exact persisted outcome supports `orphaned_operation` without recomparing the full operation-ID set.

### Error extraction

- The builder filters `has_error` events and persists every resulting error item; it also persists case and operation error counts (`builder.py:357-377`). No builder-calculated error entry or count is discarded.
- `error.stack` is copied into the reconstructed error entry together with a compact set of parsed traceback and OpenTelemetry function locations. `error.code` and the remainder of the raw error payload are **NOT COPIED INTO RECONSTRUCTION** and remain available only on referenced `raw_event.error`.
- The builder does not calculate a distinct-exception count, handled/unhandled state, or exception taxonomy.

### Database summary construction

- The builder filters events with at least one of eight normalized DB scalar fields, selects the last such event, and persists its selected aggregates plus `source_event_id` (`builder.py:320-355`, `498-514`).
- The DB telemetry candidate list and non-selected earlier DB scalar snapshots are **CALCULATED/FILTERED BUT NOT PERSISTED** in reconstruction. They remain in referenced runtime events.
- The unrounded selected `db_total_duration_ms` value and the fact that rounding occurred are **CALCULATED/TRANSFORMED BUT NOT PERSISTED** in reconstruction; only the rounded integer is stored. The original float remains by reference.
- SDK insight objects are not evaluated or recomputed by `FlowCaseBuilder`. They are **NOT COPIED INTO RECONSTRUCTION** and remain in referenced `raw_event.database...insights` arrays.

### Evidence event references

- Event count, every SDK event ID, first/last event IDs and timestamps, and the evidence hash are all persisted (`builder.py:413-470`). No evidence reference selected by `_build_evidence` is discarded.
- The transient hash payload document is not stored separately. Its digest is persisted, while its diagnostic event fields are represented in the timeline and the complete events remain reference-loadable.

### Source-version selection

- Selected `source_version_key`, selected `source_event_id`, and the exact selection rule are all persisted in `case_file.source_version`; the key is also a scalar column (`builder.py:537-570`).
- Keyed/terminal candidacy is evaluated while scanning ordered events. The candidacy results and keys for non-selected events are **CALCULATED/FILTERED BUT NOT PERSISTED** as source-selection provenance. All original events remain referenced by `case_file.evidence.event_ids`.

## Final locked diagnostic candidate matrix

| Diagnostic candidate | Required deterministic facts | Exact persisted fields and location | Load runtime evidence? | Does reconstruction already calculate it? | Status | Exact reason | Schema change required |
|---|---|---|---|---|---|---|---|
| `failed_http_request` | Selected HTTP completion plus explicit failed HTTP phase/kind/status; `http_status_code` is also available for a rule-defined HTTP failure range | `reconstructed_flow_case.http_status_code`; `case_file.request.completion_event_id`; matching `case_file.timeline[].event_id`, `event_family`, `event_kind`, `event_phase`, `status`, `has_error` | NO | Partly. Builder selects the HTTP completion and persists all operands; it does not emit the diagnostic. | **SUPPORTED** | The completion ID links the selected HTTP completion to its per-event failure facts. Global `terminal_state` is not used because non-HTTP events can determine it. | NO |
| `incomplete_flow` | No classified terminal event in the reconstructed evidence | `reconstructed_flow_case.terminal_state == "incomplete"` | NO | YES. `_derive_terminal_state` calculates and persists this exact state. | **SUPPORTED** | For every persisted case, `incomplete` deterministically means the non-empty evidence set contained no `is_terminal == true` event. Empty evidence is rejected before building. | NO |
| `missing_terminal_completion` | Recognized HTTP start exists and no recognized HTTP completion/failure exists in the reconstruction snapshot | `case_file.request.start_event_id != null`; `case_file.request.completion_event_id == null`; `case_file.request.completed_at == null` | NO | YES. Builder selects request start/completion and persists the null completion result. | **SUPPORTED** | The persisted start establishes the lifecycle expectation and the null selected completion proves no recognized terminal request event was in the snapshot. It does not prove that a late event will never arrive. | NO |
| `captured_exception` | Explicit ingested error payload, not only a derived failure flag | `case_file.errors[].event_id`, `error_type`, `error_message`; require non-null `error_type` and `error_message` | NO | Partly. Builder extracts error entries; ingestion, not reconstruction, creates the error fields. | **SUPPORTED** | The current schema requires type and message inside an explicit `ThreadlineEvent.error` object, and the normalizer populates these columns only from that object. `has_error` alone is insufficient. | NO |
| `failed_operation` | Identified operation plus explicit failed event phase/status in that already-built operation | `case_file.operations[].operation_id`, `event_ids`, `status`, `has_error`, `error_count`; matching `case_file.timeline[].event_id`, `operation_id`, `event_phase`, `status` | NO | Partly. Builder groups operations and calculates last status/error aggregates; it does not calculate this diagnostic. | **SUPPORTED** | The operation grouping is already persisted and the matching timeline event proves failure. Diagnostics need not regroup raw events. | NO |
| `error_success_status_mismatch` | The same event has an explicit error and a declared success status; for HTTP, the same selected completion has the rule-defined success-range status code | Match `case_file.errors[].event_id`, `error_type`, `error_message` to `case_file.timeline[].event_id`, `status`, `has_error`; for HTTP also `case_file.request.completion_event_id` and `reconstructed_flow_case.http_status_code` | NO | NO. Builder persists both sides but does not compare them. | **SUPPORTED** | Same-event identity makes the contradiction deterministic. Case-wide `has_error` plus a successful HTTP code is not sufficient because a child error can be handled. | NO |
| `parent_child_status_mismatch` | Persisted parent and child operations with explicit terminal statuses that conflict under the rule | Recursive `case_file.operations[].operation_id`, `parent_operation_id`, `status`, `event_ids`, `children`; matching terminal phases in `case_file.timeline[]` | NO | Partly. Builder constructs/persists the tree and node statuses; it does not compare parent and child outcomes. | **SUPPORTED** | A materialized parent/child pair supplies both statuses and exact relationship. The facts prove disagreement; the rule defines which disagreement is diagnostic. | NO |
| `slow_query` | Existing SDK DB insight with `insight_type == "SLOW_QUERY"` | Reference: `RawRuntimeEvent` / `raw_runtime_events.raw_event.database.insights[]`, `.summary.insights[]`, or `.scope.insights[]`; reconstruction references: `case_file.evidence.event_ids[]` and `case_file.db.source_event_id`; direct corroboration: `case_file.db.slow_query_count` | YES | NO. Builder copies a selected SDK aggregate count but does not copy or recompute insight objects. | **SUPPORTED BY REFERENCE** | The existing SDK insight is persisted verbatim on runtime evidence and can be consumed without deriving a duration threshold. | NO |
| `repeated_query` | Existing SDK DB insight with `insight_type == "REPEATED_QUERY"` | Same `raw_runtime_events.raw_event.database...insights[]` paths; reconstruction references above; direct corroboration: `case_file.db.repeated_fingerprint_count` | YES | NO. Builder copies a selected aggregate but not insight objects. | **SUPPORTED BY REFERENCE** | The existing SDK insight deterministically declares repetition; diagnostics must not recompute it from query fingerprints/counts. | NO |
| `n_plus_one_candidate` | Existing SDK DB insight with `insight_type == "POSSIBLE_N_PLUS_ONE"` | Same `raw_runtime_events.raw_event.database...insights[]` paths, reached through `case_file.evidence.event_ids[]` | YES | NO. No N+1 fact is calculated or copied into reconstruction. | **SUPPORTED BY REFERENCE** | The exact SDK-produced candidate survives in referenced JSONB. No reconstructed N+1 field exists or is needed. | NO |
| `failed_database_operation` | Explicit failed DB event, or positive SDK failed-query count on the selected DB summary | `case_file.timeline[].event_kind`, `event_family`, `event_phase`, `status`, `has_error`; `case_file.errors[].event_id`, `event_family`, `event_phase`; `case_file.db.failed_query_count > 0` | NO | Partly. Builder persists failed DB events through timeline/errors and copies the selected SDK failed count; it does not emit the diagnostic. | **SUPPORTED** | An explicit database-family failed event or positive selected failed count is deterministic failure evidence already on the reconstructed case. | NO |
| `missing_completion` | A materialized operation contains a started event and no completed, failed, or dropped peer in that same persisted operation | `case_file.operations[].operation_id`, `event_ids`, `event_kinds`; matching `case_file.timeline[].event_id`, `event_phase`, `is_terminal` | NO | NO. Builder calculates operation grouping but does not calculate missing completion. | **SUPPORTED** | The rule consumes the persisted grouping and lifecycle operands. `operations[].completed_at` must not be used because it is only the last event timestamp. | NO |
| `orphaned_operation` | Builder-produced top-level operation retains a non-null parent ID | Top-level `case_file.operations[].parent_operation_id != null`, with `operation_id` and `reconstruction_version == 1` | NO | YES. Builder detects the absent parent and promotes the child to the root list, but does not persist an explicit orphan flag. | **SUPPORTED** | In the current builder, the only top-level node sources are true roots with null parent IDs and promoted missing-parent nodes with non-null parent IDs. This consumes the persisted structural result and does not recompute parent existence. | NO |
| `missing_span` | Proof that a specific span was expected and proof that it is absent | Existing data contains only observed optional `RawRuntimeEvent.trace_id`, `span_id`, `parent_span_id`, `raw_event.otel`, and presence/count metadata | INSUFFICIENT EVEN WHEN LOADED | NO | **UNSUPPORTED** | No persisted expected-span, required-coverage, or SDK missing-span fact exists. Absence of an optional observed span does not prove that one was required. | YES |
| `context_propagation_failure` | Expected parent/hop context plus observed context, or an explicit SDK propagation-integrity result | Existing data contains only observed optional `parent_flow_id`, `correlation_id`, `operation_id`, `parent_operation_id`, `trace_id`, `span_id`, and `parent_span_id` | INSUFFICIENT EVEN WHEN LOADED | NO | **UNSUPPORTED** | No persisted propagation boundary, expected context, direction, or explicit failure fact exists. Comparing optional IDs would invent an invariant not present in current schemas. | YES |

## Rules implementable with zero schema changes

Directly from persisted reconstruction (`SUPPORTED`):

- `failed_http_request`
- `incomplete_flow`
- `missing_terminal_completion`
- `captured_exception`
- `failed_operation`
- `error_success_status_mismatch`
- `parent_child_status_mismatch`
- `failed_database_operation`
- `missing_completion`
- `orphaned_operation`

Using existing referenced evidence (`SUPPORTED BY REFERENCE`), also with zero schema changes:

- `slow_query`
- `repeated_query`
- `n_plus_one_candidate`

## Rules requiring referenced runtime evidence

- `slow_query`: load the existing SDK `SLOW_QUERY` insight.
- `repeated_query`: load the existing SDK `REPEATED_QUERY` insight.
- `n_plus_one_candidate`: load the existing SDK `POSSIBLE_N_PLUS_ONE` insight.

The current DB insight record fields are `insight_type`, `message`, `severity`, `count`, `query`, `table`, `fingerprintId`, `operation`, and `duration`. The exact declared insight types are `SLOW_QUERY`, `REPEATED_QUERY`, `POSSIBLE_N_PLUS_ONE`, `DB_HEAVY_FLOW`, and `MANY_UNIQUE_QUERIES` (`app/features/ingestion/schemas.py:27-50`). These records remain in `raw_runtime_events.raw_event` and are not recomputed by the backend.

## Unsupported rules

- `missing_span`: missing evidence is an expected-span or required-coverage fact. Current data records only what spans were observed.
- `context_propagation_failure`: missing evidence is the expected context at a declared propagation boundary, or an explicit propagation-integrity result. Current data records only optional observed identifiers.

Both require a schema/evidence-contract change. This audit does not prescribe one.

## Calculated but not persisted reconstruction facts

Each item below is explicitly **CALCULATED BUT NOT PERSISTED** (or calculated/filtered/transformed but not persisted) as a first-class reconstructed fact:

- Request-duration derivation branch: SDK completion duration versus timestamp subtraction.
- Non-selected per-event request-start/request-completion candidacy results.
- Selected latest terminal event ID and terminal-event count/list.
- Flat operation grouping, flat parent-to-children mapping, and flat node map after their useful structure is transformed into the recursive tree.
- Explicit list/count of events excluded from operation aggregation because `operation_id` is null.
- Conflicting-parent integrity fact; this aborts reconstruction before persistence.
- Operation nodes in a no-root/cyclic component that are constructed but omitted from the returned root tree.
- Explicit missing-parent/orphan flag, list, count, and warning. The promoted-root structural outcome is persisted even though a named flag is not.
- DB telemetry candidate list and non-selected earlier DB scalar snapshots.
- DB-duration rounding provenance and the unrounded value inside reconstruction.
- Non-selected per-event keyed/terminal source-version candidacy results and candidate keys.

The following are not builder calculations and therefore are not mislabeled as calculated-but-not-persisted: runtime `received_at`, database row `id`, error `code`/`stack`, OTel span documents, propagation identifiers, and SDK DB insight objects. They are **NOT COPIED INTO RECONSTRUCTION** and remain available only through referenced runtime evidence.

## Concrete data gaps

- No expected-span or required-span-coverage fact exists.
- No propagation boundary, propagation direction, expected context, or explicit context-propagation result exists.
- No evidence deadline, timeout, or closed-observation-window fact exists; missing-completion support is snapshot-scoped.
- No explicit normalized success boolean exists. Status mismatch rules must use the same persisted event's declared status and, for HTTP, the rule-defined status-code range.
- No explicit exception taxonomy exists beyond the structured error payload. `captured_exception` is locked to explicit error type/message evidence.
- No explicit orphan flag/warning exists, although reconstruction version 1 deterministically encodes a promoted orphan as a top-level operation with a non-null parent ID.
- Operation components without a root can be absent from `case_file.operations` even though their events remain in `case_file.timeline`.
- Reconstruction contains only the last normalized DB telemetry snapshot, not a builder-computed flow-wide DB aggregate.
- SDK DB insight objects are not copied into reconstruction and therefore require existing evidence references.
- The persisted `case_file.db` and `case_file.source_version` keys are absent from the declared `ReconstructedCaseFile` response shape; `db_summary` and `warnings` are declared but are not builder-produced keys.

## Reconstruction tests and consistency

No existing reconstruction test contradicts this audit.

Verification run: `.venv/bin/pytest -q tests/flow_reconstruction` completed with 57 passing tests. The sole warning is an unrelated FastAPI HTTP-422 constant deprecation in a router test.

Tests confirm:

- null operation IDs are excluded from operation grouping (`tests/flow_reconstruction/test_builder.py:45-65`);
- parent selection and conflicting-parent behavior (`test_builder.py:68-138`);
- recursive parent/child nesting (`test_builder.py:141-206`);
- final operation status and error aggregation (`test_builder.py:209-253`);
- missing-parent children are promoted to the top-level list while retaining their non-null parent ID (`test_builder.py:256-268`);
- `case_file` UUID/datetime serialization and ordered timeline/operation/evidence output (`test_builder.py:271-318`);
- reconstruction orchestration passes the exact builder result to persistence (`tests/flow_reconstruction/test_flow_reconstructor.py:97-130`) and rejects empty evidence before calling the builder (`test_flow_reconstructor.py:162-180`).

There is no current builder-test coverage for terminal-state edge cases, request-selection edge cases, DB summary selection, error extraction, source-version selection, operation cycles, missing completion, span integrity, propagation integrity, or status mismatch. Lack of coverage is not treated as contradictory evidence.

## Files inspected for the reconstruction completion pass

- `app/features/flow_reconstruction/models.py`
- `app/features/flow_reconstruction/schemas.py`
- `app/features/flow_reconstruction/builder.py`
- `app/features/flow_reconstruction/repository.py`
- `app/features/flow_reconstruction/service.py`
- `app/features/flow_reconstruction/reconstructor.py`
- `app/features/flow_reconstruction/router.py`
- `app/features/ingestion/models.py` (only to identify builder inputs and fields not copied into reconstruction)
- `app/features/runtime_evidence/repository.py` (only to confirm the existing project/flow reference-loading boundary)
- `tests/flow_reconstruction/test_builder.py`
- `tests/flow_reconstruction/test_flow_reconstruction_repo.py`
- `tests/flow_reconstruction/test_flow_reconstruction_service.py`
- `tests/flow_reconstruction/test_flow_reconstructor.py`
- `tests/flow_reconstruction/test_flow_reconstruction_router.py`
