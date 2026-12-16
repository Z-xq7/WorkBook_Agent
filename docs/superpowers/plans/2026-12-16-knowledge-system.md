# Knowledge System and Prerequisite Graph Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver an administrator-managed Python knowledge structure with four Bloom levels, an acyclic prerequisite graph, previewable atomic imports, audit history, and a browser management workflow.

**Architecture:** A new knowledge module follows the existing interface/application/domain/infrastructure boundaries. Domain code owns validation and graph algorithms; PostgreSQL stores trees, edges, and audit records and serializes graph mutations per course; HTTP routes enforce administrator authorization; Vue consumes the existing typed API client.

**Tech Stack:** Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2 async, Alembic, PostgreSQL, PyYAML, pytest; Vue 3, TypeScript, Pinia, Element Plus, Vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-16-knowledge-system-design.md`

## Global Constraints

- Bloom levels are exactly four values and Chinese labels: `remember` 记忆, `understand` 理解, `apply` 应用, `analyze` 分析. A knowledge point selects one or two distinct levels in that canonical order.
- Difficulty values are exactly `basic / intermediate / advanced`; relation strength is `0.01–1.00`; sort order is non-negative.
- Codes are normalized with NFKC, trim, and lowercasing, match `[a-z][a-z0-9._-]{0,63}`, and are unique in their specified course scope.
- Only `admin` users can mutate knowledge data or read audit history; any authenticated active user can read the enabled tree.
- Structure nodes are disabled rather than physically deleted. Relation endpoints must be distinct knowledge points in the same course.
- All mutations write `audit_logs` in the mutation transaction; failed validation, rollback, or cycle rejection leaves no success audit.
- Imports create only a new course, accept at most 1 MiB, support JSON/YAML/CSV, and commit all or none.
- All local development and tests use the configured PostgreSQL instance at `localhost:5432`; no Docker, SQLite fallback, graph database, or pgvector is introduced.
- Public endpoints use `/api/v1`; user-facing text is Chinese and machine identifiers/error codes are English.

## Review Focus

- Two concurrent requests adding opposing edges must be serialized by the course graph lock: exactly one succeeds, one returns the cycle path, and only the winner has an audit row.
- An import with an invalid relation near the end must leave no course, chapter, knowledge point, relation, or success audit; a failed preview must agree with what commit would reject.
- Cross-course endpoints, duplicate codes under Unicode/case variants, and disabled-parent creation must fail before partial writes and remain protected by database constraints.
- Cycle paths must follow prerequisite-to-dependent edge direction, include the repeated closing code once, and remain deterministic regardless of database row order.
- The management page must not display stale data after another tab changes it, enable commit before validation, submit duplicate imports, or hide disabled/error state behind color alone.

---

### Task 1: Domain values, validation, ordering, and graph algorithms

**Files:**
- Create: `backend/app/domain/knowledge.py`
- Create: `backend/tests/unit/test_knowledge_domain.py`

**Interfaces:**
- Produces `BloomLevel`, `Difficulty`, and Chinese display mapping with exactly the four approved Bloom values.
- Produces `normalize_knowledge_code(raw: str) -> str` and `validate_input` functions that raise typed domain errors.
- Produces `canonical_bloom_levels(values) -> tuple[BloomLevel, ...]`, enforcing 1–2 distinct values and canonical order.
- Produces `find_cycle(edges: Iterable[tuple[str, str]]) -> list[str] | None`, where each edge is `(prerequisite_code, dependent_code)` and a cycle is returned as `[a, b, ..., a]`.
- Produces `ordered_subjects`, `ordered_chapters`, and `ordered_knowledge_points` sorting helpers with code as the deterministic tie-breaker.

**Consumes:** no prior business module beyond existing Python conventions.

**Produces for later tasks:** all validation/enum names and graph behavior used by persistence, API, import, and UI types.

- [ ] **Step 1: Write failing domain tests**

Add assertions for:

```python
assert normalize_knowledge_code("  Loops.Break ") == "loops.break"
assert canonical_bloom_levels(["apply", "remember"]) == (
    BloomLevel.REMEMBER,
    BloomLevel.APPLY,
)
assert find_cycle([("for", "break"), ("break", "function"), ("function", "for")]) == [
    "for", "break", "function", "for"
]
assert find_cycle([("for", "break"), ("if", "break"), ("for", "function")]) is None
```

Cover all four Chinese labels, every invalid Bloom identifier, empty/duplicate/three-level lists, canonical reordering, invalid Unicode/whitespace codes, every code boundary, strength boundaries, negative sort order, stable ordering with equal sort values, no-edge/self-edge/disconnected graphs, and deterministic multi-cycle choices.

Run: `pytest tests/unit/test_knowledge_domain.py -v`  
Expected: FAIL because the knowledge domain module does not exist.

- [ ] **Step 2: Implement domain module only**

Use standard-library dataclasses, enums, Unicode normalization, and iterative or bounded DFS. Do not import Pydantic, SQLAlchemy, YAML, FastAPI, or HTTP concepts. `find_cycle` returns dependencies-first paths and chooses the lexicographically smallest starting code among cycles reachable from sorted roots so results do not depend on input iteration order.

- [ ] **Step 3: Verify domain behavior and commit**

Run the focused tests, full backend unit suite, Ruff, and mypy.  
Expected: PASS and no architecture import violations.

```bash
git add backend/app/domain/knowledge.py backend/tests/unit/test_knowledge_domain.py
git commit -m "feat: define knowledge domain rules"
```

---

### Task 2: PostgreSQL migration and transactional knowledge repository

**Files:**
- Create: `backend/app/infrastructure/knowledge_models.py`
- Create: `backend/app/application/knowledge_ports.py`
- Create: `backend/app/infrastructure/knowledge_store.py`
- Create: `backend/alembic/versions/0003_knowledge_system.py`
- Modify: `backend/alembic/env.py`
- Create: `backend/tests/integration/test_knowledge_persistence.py`

**Interfaces:**
- Produces tables `subjects`, `chapters`, `knowledge_points`, `kp_relations`, and `audit_logs`.
- Produces immutable application records `SubjectView`, `ChapterView`, `KnowledgePointView`, `RelationView`, `KnowledgeTree`, and mutation command dataclasses.
- Produces `KnowledgeRepository` protocol and `SqlAlchemyKnowledgeRepository` implementation for create/update/disable/list/get plus transactional relation and import methods added in later tasks.
- Database guarantees `(subject_id, code)` uniqueness for chapters/knowledge points, subject-code uniqueness, 1–2 allowed Bloom values, difficulty/status checks, same-course FK integrity, distinct relation endpoints, unique relation pairs, and bounded strength.

**Consumes:** Task 1 enums, validators, and ordering functions.

**Produces for later tasks:** stable record field names and repository methods used by the application service and HTTP layer.

- [ ] **Step 1: Write failing persistence tests**

Upgrade the real PostgreSQL test database to head and assert all tables, named constraints, composite foreign keys, and indexes exist. Exercise create/update/re-enable for each node, duplicate course code, same chapter code in two courses, cross-course knowledge-point/chapter mismatch, duplicate Bloom values through direct SQL, and strength `0.00/1.01` rejection.

For audit behavior, mutate one subject and assert exactly one audit row contains actor, action, target, before, and after; force a unique violation and assert no additional audit row appears.

Downgrade one revision and re-upgrade to prove rollback symmetry. Run:

`pytest tests/integration/test_knowledge_persistence.py -v`  
Expected: FAIL because migration and repository interfaces do not exist.

- [ ] **Step 2: Implement migration and focused ORM models**

Add a separate ORM model module importing the existing declarative `Base`. Import it in Alembic environment so metadata is complete. Encode immutable identifiers as UUIDs, timestamps as timestamptz, audit values as JSONB, Bloom levels as JSONB, strength as `numeric(3,2)`, and codes with length checks.

Use explicit named constraints. Add a composite unique key on `(chapters.id, chapters.subject_id)` and composite FKs from knowledge points so their `subject_id` must match their chapter. Relations reference knowledge points by UUID; repository/database checks ensure both endpoints belong to declared subject. Add indexes for active tree reads, chapter ordering, point ordering, relations in both directions, and audit history.

- [ ] **Step 3: Implement repository transactions and mapping**

Each create/update method opens one transaction, performs the write, and appends an audit record before commit. Catch integrity errors inside the transaction and translate them into typed application conflicts without retaining rolled-back audit rows. Listing methods filter by active flags and apply Task 1 ordering in Python so behavior remains deterministic.

Do not create a generic repository base or expose ORM records beyond the infrastructure module.

- [ ] **Step 4: Verify, review, and commit**

Run focused tests plus the existing migration tests on both test and development databases. Run Ruff and mypy.

```bash
git add backend/app/infrastructure/knowledge_models.py backend/app/application/knowledge_ports.py backend/app/infrastructure/knowledge_store.py backend/alembic/versions/0003_knowledge_system.py backend/alembic/env.py backend/tests/integration/test_knowledge_persistence.py
git commit -m "feat: persist knowledge structures"
```

---

### Task 3: Administrator CRUD use cases and authorized HTTP API

**Files:**
- Create: `backend/app/application/knowledge_service.py`
- Create: `backend/app/interfaces/http/knowledge.py`
- Create: `backend/app/interfaces/http/knowledge_schemas.py`
- Modify: `backend/app/interfaces/http/dependencies.py`
- Modify: `backend/app/interfaces/http/app.py`
- Modify: `backend/app/interfaces/http/errors.py`
- Modify: `backend/app/interfaces/http/schemas.py`
- Create: `backend/tests/integration/test_knowledge_api.py`

**Interfaces:**
- Produces `require_admin` dependency returning the active authenticated `User` or HTTP 403 `ADMIN_REQUIRED`.
- Produces `KnowledgeService` methods `list_tree`, `get_knowledge_point`, `create/update_subject`, `create/update_chapter`, `create/update_knowledge_point`, and `list_audit`.
- Produces authenticated tree and point reads plus the administrator routes named in the design.
- Produces stable errors `KNOWLEDGE_VALIDATION_FAILED`, `KNOWLEDGE_CODE_CONFLICT`, `KNOWLEDGE_NOT_FOUND`, `KNOWLEDGE_PARENT_INACTIVE`, and `ADMIN_REQUIRED`.
- Error response adds optional `details` without changing existing error shape for prior endpoints.

**Consumes:** Task 2 records/repository and existing JWT authentication.

**Produces for later tasks:** response schemas and role protection used by relation/import routes and frontend clients.

- [ ] **Step 1: Write failing API tests**

Seed a student and administrator with existing account services. Assert:

- active users can read enabled trees; inactive nodes are absent;
- students receive 403 for every mutation and audit route;
- admins can create and edit a complete subject/chapter/knowledge-point hierarchy;
- disabled parents prevent child creation until re-enabled;
- invalid Bloom sets including 评价/创造 identifiers fail with 422;
- duplicate normalized codes fail with 409 without changing data;
- PATCH cannot change IDs, ownership, audit fields, or unsupported properties;
- disabled nodes disappear from ordinary reads and reappear after explicit re-enable;
- each successful mutation adds one audit row and each rejected request adds none.

Run: `pytest tests/integration/test_knowledge_api.py -v`  
Expected: FAIL because routes and use cases do not exist.

- [ ] **Step 2: Implement use cases and HTTP boundaries**

Application code normalizes values, checks parent state and references, invokes the repository transaction, and returns immutable records. It imports no HTTP or database types. HTTP schemas use `extra="forbid"`, explicit field bounds, and response models; handlers translate application errors centrally. Keep admin paths under `/api/v1/admin/knowledge/*` and public authenticated reads under `/api/v1/kp/*`.

The admin route dependency reuses the current-user lookup and rejects inactive/admin-mismatch users before the handler. Do not duplicate token parsing.

- [ ] **Step 3: Verify CRUD and authorization**

Run focused API tests and all authentication tests to confirm the shared dependency and optional error details broke nothing. Run Ruff and mypy.

```bash
git add backend/app/application/knowledge_service.py backend/app/interfaces/http/knowledge.py backend/app/interfaces/http/knowledge_schemas.py backend/app/interfaces/http/dependencies.py backend/app/interfaces/http/app.py backend/app/interfaces/http/errors.py backend/app/interfaces/http/schemas.py backend/tests/integration/test_knowledge_api.py
git commit -m "feat: expose knowledge management API"
```

---

### Task 4: Acyclic prerequisite relations with concurrent-write protection

**Files:**
- Modify: `backend/app/domain/knowledge.py`
- Modify: `backend/app/application/knowledge_ports.py`
- Modify: `backend/app/application/knowledge_service.py`
- Modify: `backend/app/infrastructure/knowledge_store.py`
- Modify: `backend/app/interfaces/http/knowledge.py`
- Modify: `backend/app/interfaces/http/knowledge_schemas.py`
- Create: `backend/tests/integration/test_knowledge_graph.py`

**Interfaces:**
- Produces `add_relation(subject_id, prerequisite_id, knowledge_point_id, strength, actor_id)`, `update_relation`, and `delete_relation`.
- Produces HTTP 409 `KNOWLEDGE_CYCLE_DETECTED` with `details.cycle` as ordered codes.
- Produces device-independent advisory key `knowledge-graph:{subject_id}` acquired inside the relation transaction before reading edges.

**Consumes:** Task 1 `find_cycle`, Task 2 repository transactions, Task 3 admin routes.

**Produces:** complete relation mutations and audit for graph imports in Task 5.

- [ ] **Step 1: Write failing graph integration tests**

After creating a course with at least four points, cover:

- valid edge, strength update, duplicate edge rejection, self-edge rejection, and deletion audit;
- rejection of endpoints from different courses without an audit row;
- direct two-node cycle, three-node cycle, and self-edge return deterministic direction-correct paths;
- a successful edge followed by an invalid reverse edge keeps the original edge intact;
- two parallel HTTP requests add `A -> B` and `B -> A`: exactly one is 201 and one is 409, the database has one edge, and one success audit exists;
- repeat the opposing-edge race at least ten times on fresh courses;
- deleting a relation then re-adding it succeeds.

Run: `pytest tests/integration/test_knowledge_graph.py -v`  
Expected: FAIL because relation operations do not exist.

- [ ] **Step 2: Implement locked check-and-write transaction**

Within one transaction, acquire `pg_advisory_xact_lock` from a stable signed 64-bit hash of the subject UUID, load all edges for the course, append the proposed edge in memory, and call `find_cycle`. On cycle, return a typed failure before any write/audit. Otherwise insert/update/delete and add the audit row, then commit.

Do not lock the entire database or use Python process locks. Relation endpoint courses are validated from database rows inside the same transaction. Map cycle codes in path order, including the starting code repeated at the end.

- [ ] **Step 3: Verify concurrency and commit**

Run graph tests repeatedly, then the complete backend suite, Ruff, and mypy.  
Expected: stable 201/409 split in every race round.

```bash
git add backend/app/domain/knowledge.py backend/app/application/knowledge_ports.py backend/app/application/knowledge_service.py backend/app/infrastructure/knowledge_store.py backend/app/interfaces/http/knowledge.py backend/app/interfaces/http/knowledge_schemas.py backend/tests/integration/test_knowledge_graph.py
git commit -m "feat: enforce acyclic prerequisite relations"
```

---

### Task 5: JSON, YAML, and CSV import with preview and atomic commit

**Files:**
- Modify: `backend/pyproject.toml`
- Create: `backend/app/application/knowledge_import.py`
- Create: `backend/app/infrastructure/knowledge_formats.py`
- Modify: `backend/app/application/knowledge_ports.py`
- Modify: `backend/app/application/knowledge_service.py`
- Modify: `backend/app/infrastructure/knowledge_store.py`
- Modify: `backend/app/interfaces/http/knowledge.py`
- Create: `backend/tests/unit/test_knowledge_formats.py`
- Create: `backend/tests/integration/test_knowledge_import.py`
- Create: `backend/tests/fixtures/knowledge/python-course.json`
- Create: `backend/tests/fixtures/knowledge/python-course.yaml`
- Create: `backend/tests/fixtures/knowledge/python-course.csv`

**Interfaces:**
- Produces format-neutral `KnowledgeImportDocument`, `ImportPreview`, and `ImportIssue(path, code, message)`.
- Produces `parse_knowledge_import(content: bytes, format: ImportFormat) -> KnowledgeImportDocument`, validating syntax and canonical duplicates before persistence.
- Produces `KnowledgeService.preview_import` and `.commit_import`.
- `POST /api/v1/admin/knowledge/import?mode=preview|commit` accepts raw file bytes with one of `application/json`, `application/yaml`, `application/x-yaml`, `text/yaml`, `text/csv`.

**Consumes:** Task 1 validators/graph and Task 2/4 transactional create/relation methods.

**Produces:** validated import previews and all-or-none course creation.

- [ ] **Step 1: Write failing parser and import tests**

All three fixture files describe the same course and must normalize to deeply equal `KnowledgeImportDocument` values. Test:

- JSON/YAML tree syntax and CSV record types: `course`, `chapter`, `knowledge_point`, `relation`;
- canonical counts and ordered preview items;
- duplicate/missing course, orphan chapter/point, duplicate codes, unknown relation endpoints, invalid Bloom/difficulty/strength, and multi-node cycles produce issue paths/codes without exceptions escaping;
- malformed UTF-8, invalid JSON/YAML/CSV, unsupported format, empty file, invalid content type, and bodies over 1 MiB are rejected;
- preview creates zero rows and zero audits;
- commit with a valid fixture creates the full tree, edges, and exactly one import audit;
- commit with one invalid relation near the end creates zero rows and zero audits;
- preview rejects an existing course code and commit returns 409 if another request creates it between preview and commit;
- two simultaneous commits for the same code produce one success and one conflict.

Run: `pytest tests/unit/test_knowledge_formats.py tests/integration/test_knowledge_import.py -v`  
Expected: FAIL because import interfaces and files do not exist.

- [ ] **Step 2: Implement format adapters and domain normalization**

Add `PyYAML` as a direct runtime dependency. Keep JSON/YAML/CSV decoding in infrastructure and return only typed normalized records. CSV uses a strict header set and `record_type` rows; list cells use `;`. YAML uses `safe_load`, never arbitrary object construction. Treat every parse exception as a safe validation issue and never return file contents in public errors.

Enforce UTF-8, 1 MiB before parsing, finite Decimal strength, exact canonical keys, and row/path locations. Do not add permissive aliases that hide misspelled fields.

- [ ] **Step 3: Implement preview and single-transaction commit**

Preview calls the same normalization/validation used by commit and performs read-only conflict checks. Commit starts one transaction, acquires a course-code advisory lock, rechecks the course code, inserts the full structure and relations with cycle validation, and writes one import audit before commit. Any issue or integrity violation rolls everything back and returns stable errors.

- [ ] **Step 4: Verify all formats and commit**

Run format and import tests, then the complete backend suite, Ruff, and mypy.

```bash
git add backend/pyproject.toml backend/app/application/knowledge_import.py backend/app/infrastructure/knowledge_formats.py backend/app/application/knowledge_ports.py backend/app/application/knowledge_service.py backend/app/infrastructure/knowledge_store.py backend/app/interfaces/http/knowledge.py backend/tests/unit/test_knowledge_formats.py backend/tests/integration/test_knowledge_import.py backend/tests/fixtures/knowledge
git commit -m "feat: import complete courses atomically"
```

---

### Task 6: Knowledge management browser experience

**Files:**
- Create: `frontend/src/api/knowledge.ts`
- Create: `frontend/src/stores/knowledge.ts`
- Create: `frontend/src/views/KnowledgeManagementView.vue`
- Create: `frontend/src/components/knowledge/KnowledgeTree.vue`
- Create: `frontend/src/components/knowledge/KnowledgeEditor.vue`
- Create: `frontend/src/components/knowledge/RelationEditor.vue`
- Create: `frontend/src/components/knowledge/ImportKnowledgeDialog.vue`
- Create: `frontend/src/components/knowledge/AuditActivity.vue`
- Modify: `frontend/src/router/index.ts`
- Modify: `frontend/src/router/index.test.ts`
- Modify: `frontend/src/views/AdminHomeView.vue`
- Modify: `frontend/src/styles/base.css`
- Create: `frontend/src/stores/knowledge.test.ts`
- Create: `frontend/src/views/KnowledgeManagementView.test.ts`
- Create: `frontend/src/components/knowledge/ImportKnowledgeDialog.test.ts`

**Interfaces:**
- Produces typed functions for tree/point/audit reads and all administrator mutations/import.
- Produces Pinia knowledge state with current course, tree, selection, loading/error state, and actions that replace state from server responses after each mutation.
- Produces `/admin/knowledge` admin-only route and a real navigation card from `/admin`.
- Produces visible labels 记忆/理解/应用/分析 mapped only to the four backend values.

**Consumes:** Task 3/4/5 API contracts and existing in-memory authenticated HTTP client.

**Produces:** usable end-to-end administrator knowledge workflow.

- [ ] **Step 1: Write failing store/component tests**

Use mocked typed API functions and real Pinia/router where behavior is local. Assert:

- only the four Chinese Bloom labels render; selecting values preserves canonical order;
- subject/chapter/point forms validate before submit and show stable server conflicts;
- tree selection loads the matching editor and disabled nodes have textual status;
- successful mutation refreshes from server rather than mutating stale local copies;
- relation editor disables duplicate/self choices and displays the returned cycle path;
- import stays in preview until the user chooses commit, shows issue row/path, and disables commit for issues, pending state, or missing file;
- repeated clicks produce one preview/commit request;
- keyboard selection, focus movement to errors, accessible dialog naming, and 375px layout overflow checks have coverage where testable;
- student route guard still sends `/admin/knowledge` away from an unauthorized user and admin guard admits it.

Run: `npm test -- --run`  
Expected: FAIL because the new store, components, and route do not exist.

- [ ] **Step 2: Implement typed API and state**

Extend only the existing HTTP client; do not create a second auth mechanism. API types use backend snake_case fields consistently at the boundary. State actions set pending, clear old operation errors, await server mutation, then reload authoritative tree/audit data. Abort or ignore stale list/edit requests when course or node changes so an older response cannot overwrite the later selection.

- [ ] **Step 3: Build the management workspace**

Use Element Plus components locally where they improve form/dialog behavior and keep the existing warm-paper/ink visual system. Desktop uses course command bar, tree column, editor column, relation/audit region; mobile stacks with full-width controls and no horizontal scrolling. Disabled state is shown as text plus visual style. Error summaries focus and use `aria-describedby`.

The import dialog accepts `.json/.yaml/.yml/.csv`, sends exact bytes with matching content type, displays format-neutral preview counts/errors, and only enables commit after a successful current-file preview. Editing the file invalidates the preview. Cycle responses show the ordered code chain with arrows in Chinese explanation.

- [ ] **Step 4: Verify frontend, production build, and commit**

Run `npm test -- --run`, type-check, and build. Inspect 1366px and 375px rendered pages for overflow, stale labels, contrast, and keyboard focus.

```bash
git add frontend/src/api/knowledge.ts frontend/src/stores/knowledge.ts frontend/src/views/KnowledgeManagementView.vue frontend/src/components/knowledge frontend/src/router/index.ts frontend/src/router/index.test.ts frontend/src/views/AdminHomeView.vue frontend/src/styles/base.css frontend/src/stores/knowledge.test.ts frontend/src/views/KnowledgeManagementView.test.ts frontend/src/components/knowledge/ImportKnowledgeDialog.test.ts
git commit -m "feat: add knowledge management workspace"
```

---

### Task 7: Full-stack journey, documentation, review, and merge

**Files:**
- Modify: `README.md`
- Create: `frontend/e2e/knowledge-management.spec.ts`
- Modify: `frontend/e2e/global-setup.ts`
- Create: `docs/reviews/2026-12-16-knowledge-system-review.md`

**Interfaces:**
- Produces a real browser journey using a dedicated test course code that does not touch the development course.
- Produces current local commands and import format documentation.
- Produces review evidence and final integration record.

**Consumes:** all module deliverables.

**Produces:** verified, reviewed branch integrated into local and remote `master`.

- [ ] **Step 1: Write the failing browser journey**

As administrator, create one subject, chapter, two knowledge points, and one prerequisite relation in the UI; verify the relation and Bloom labels after reload. Attempt the reverse relation and verify the visible cycle path. Preview then commit a CSV course; verify counts and tree. Confirm a student receives no knowledge-management navigation and direct navigation is denied.

Use unique E2E course codes. Do not reset the shared test database; clean only fixtures owned by this spec through admin disable or a transaction-safe test helper. Run:

`npm run e2e -- --project=chromium`  
Expected: FAIL until the route and workflow exist.

- [ ] **Step 2: Complete documentation and local verification**

Document how to run migrations, start the app, use `/admin/knowledge`, and author the three import formats. Run the complete matrix:

```text
python -m pytest -q
ruff check .
mypy app
npm test -- --run
npm run type-check
npm run build
npm run e2e -- --project=chromium
```

All commands must pass. Inspect service logs for credentials, imported file contents, and access tokens; none may appear.

- [ ] **Step 3: Whole-module review and fix pass**

Review every changed production and test file against the design and the five Review Focus items. Use an independent reviewer if the environment supports it; otherwise record that limitation and complete the review package yourself. Add failing tests before each behavior fix, rerun the complete matrix, and allow no open Critical/Important findings.

- [ ] **Step 4: Commit, push, fast-forward local master, and report**

Commit review/docs, push `codex/knowledge-system`, switch the main local checkout to `master`, and fast-forward it to the tested branch commit. Preserve the user's current project directory as the visible working copy.

```bash
git add README.md frontend/e2e/knowledge-management.spec.ts frontend/e2e/global-setup.ts docs/reviews/2026-12-16-knowledge-system-review.md
git commit -m "docs: record knowledge system review"
git push -u origin codex/knowledge-system
git switch master
git merge --ff-only codex/knowledge-system
```

Confirm `git status --short` is empty and report the pushed branch, local `master` commit, migrations, tests, review outcome, and deferred minors.
