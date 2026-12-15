# Walking Skeleton and Account Authentication Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a locally runnable Vue/FastAPI/PostgreSQL application whose student and administrator accounts can securely log in, restore a session, leave, and enter role-protected pages.

**Architecture:** A single repository contains independent `backend/` and `frontend/` applications. The backend is a modular monolith with explicit HTTP, application, domain, and infrastructure boundaries; authentication is the only business module. PostgreSQL stores durable state, while short-lived access tokens stay in memory and opaque rotating refresh tokens stay in HttpOnly cookies.

**Tech Stack:** Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2 async, Alembic, PostgreSQL, pytest; Vue 3, TypeScript, Vite, Element Plus, Pinia, Vue Router, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-15-walking-skeleton-design.md`

## Global Constraints

- Local development only; no Docker dependency and no SQLite fallback.
- Development and test connections use separate PostgreSQL databases and least-privilege accounts.
- Access tokens expire after 30 minutes and are kept only in memory.
- Refresh tokens expire after 7 days, use the HttpOnly cookie `refresh_token`, are stored only as hashes, and rotate on every refresh.
- Passwords use Argon2id. Secrets and real credentials never enter Git or logs.
- Public API paths use `/api/v1`; errors contain `code`, `message`, and `trace_id`.
- Roles are exactly `student` and `admin`. Initial accounts are created only by an explicit command.
- User-visible text is Chinese. Code identifiers, database names, and machine-readable error codes are English.

## Review Focus

- Two simultaneous refreshes using the same token must result in one success and one reuse rejection; the login chain is then revoked so neither returned token pair remains usable.
- A locked account or IP must not corrupt counters, lose updates under concurrent failures, or become permanently locked when time advances. Unknown and known login names must expose the same public failure response.
- Login names with surrounding spaces, compatibility Unicode forms, or Latin-letter case differences must resolve consistently; invalid or oversized credentials must fail cleanly without expensive password hashing or unbounded input.
- Database readiness failure, invalid configuration, expired tokens, and malformed cookies must return stable errors without leaking secrets, credentials, stack traces, or whether an account exists.
- A production-mode browser must receive `Secure` cookies and a strict same-site policy; a development-mode browser must still be able to refresh through the Vite proxy without storing the access token in cookies, storage, URLs, or logs.

---

### Task 1: Preserve the existing project and establish local development gates

**Files:**
- Modify: `.gitignore`
- Create: `.editorconfig`
- Create: `README.md`
- Create: `backend/pyproject.toml`
- Create: `backend/tests/conftest.py`
- Create: `.env.example`
- Create: `scripts/bootstrap-local.ps1`

**Interfaces:**
- Produces: repository roots `backend/` and `frontend/`; the commands `python -m pip install -e ".[dev]"`, `pytest`, `ruff check .`, and `mypy app`.
- Produces: `DATABASE_URL`, `TEST_DATABASE_URL`, `JWT_SECRET`, and `APP_ENV` as local environment settings.

- [ ] **Step 1: Commit the pre-existing materials without changing them**

Run `git status --short`, confirm that only project materials are selected, and commit `docs/`, `ppt/`, `prototype/`, and `spike/` separately from generated caches. Do not commit `.cache/` or `.workbuddy/`. Create branch `codex/auth-foundation` after that baseline commit.

- [ ] **Step 2: Ignore only generated and secret-bearing paths**

Ignore Python/Node build output, `.venv`, dependency directories, coverage files, local `.env` files, storage output, and editor caches. Keep `spike/export_spike/out/` because its checked-in examples document an accepted spike.

- [ ] **Step 3: Write a failing environment test**

In `backend/tests/conftest.py`, add a test fixture assertion used by integration tests: `TEST_DATABASE_URL` is present, is not the development database, and its server reports PostgreSQL. Put a direct test `test_test_database_is_available_and_separate()` in `tests/integration/test_environment.py`; it must assert the selected database name ends in `_test`.

Run: `pytest tests/integration/test_environment.py -v`  
Expected: FAIL because `TEST_DATABASE_URL` or the test configuration does not exist.

- [ ] **Step 4: Add dependency and environment configuration**

Create `pyproject.toml` with runtime groups for FastAPI, Uvicorn, Pydantic Settings, SQLAlchemy, asyncpg, Alembic, PyJWT, Argon2, and observability dependencies; development dependencies include pytest, pytest-asyncio, httpx, Ruff, mypy, and coverage. Enable strict Pydantic and SQLAlchemy-friendly typing. Add a minimal `app/__init__.py` so editable installation imports the package.

The bootstrap script checks Python/PostgreSQL availability, creates role `workbook_agent_dev` and databases `workbook_agent_dev` and `workbook_agent_test` with explicit generated passwords written only to ignored local environment files. It must be safe to run twice and must not use either database through the `postgres` role.

Run: install the backend in a local virtual environment, run the environment test against the two native PostgreSQL databases, then run `ruff check .` and `mypy app`.  
Expected: PASS; the script is idempotent.

- [ ] **Step 5: Commit**

```bash
git add .gitignore .editorconfig README.md backend/pyproject.toml backend/app/__init__.py backend/tests .env.example scripts/bootstrap-local.ps1
git commit -m "build: establish local development foundations"
```

---

### Task 2: Create the account schema, migration, and bootstrap command

**Files:**
- Create: `backend/alembic.ini`
- Create: `backend/alembic/env.py`
- Create: `backend/alembic/versions/0001_accounts_and_auth.py`
- Create: `backend/app/core/config.py`
- Create: `backend/app/core/security.py`
- Create: `backend/app/core/db.py`
- Create: `backend/app/domain/accounts.py`
- Create: `backend/app/infrastructure/db.py`
- Create: `backend/app/manage.py`
- Test: `backend/tests/unit/test_credentials.py`
- Test: `backend/tests/integration/test_account_migration.py`

**Interfaces:**
- Produces `Settings.load() -> Settings`; startup fails with a typed configuration error when required secrets or database URLs are missing.
- Produces `normalize_login_name(raw: str) -> str` using Unicode NFKC, trimming, and Latin case folding; it rejects empty values, embedded control characters, and values longer than 254 code points.
- Produces `PasswordHasher.hash(password: str) -> str` and `.verify(encoded_hash: str, password: str) -> bool`. Passwords are 12–256 code points and are not normalized.
- Produces tables `users`, `refresh_sessions`, `login_failures`, and `security_events` through one forward migration.
- Produces `python -m app.manage create-account --role student|admin --login LOGIN`; password input is prompted or supplied through a secret environment variable, never a command-line argument.

- [ ] **Step 1: Write failing credential and migration tests**

Test assertions:

```python
assert normalize_login_name("  Alice@Example.COM ") == "alice@example.com"
assert normalize_login_name("ＡＢＣ１２３") == "abc123"
assert password_hasher.verify(password_hasher.hash("correct horse battery staple"), "correct horse battery staple")
assert not password_hasher.verify(encoded, "wrong password")
assert password_hash != plaintext
```

Add boundary cases for 11/12/256/257-character passwords and invalid login values. Integration tests upgrade an empty database to head, inspect required unique/foreign-key/check constraints, downgrade one revision, and upgrade again. Run account creation twice with the same login and require the second call to fail without changing the existing user.

Run: `pytest tests/unit/test_credentials.py tests/integration/test_account_migration.py -v`  
Expected: FAIL because the interfaces and migration do not exist.

- [ ] **Step 2: Implement domain values and security adapters**

Use Argon2id with parameters supplied by the current Argon2 library defaults unless the installed implementation requires explicit memory, iterations, parallelism, and salt values. Use UUID primary keys, `timestamptz` timestamps, normalized login uniqueness, and database checks for role/status consistency. A refresh session records an opaque family ID, its parent and replacement session IDs, hash, expiry, rotation time, and revocation reason/time. Failed-login rows hold normalized-name and source-IP keys plus event time; security events store actor/login key, event type, trace ID, and non-sensitive metadata only.

Do not add application repositories, registration, profile fields, or unused ORM base helpers. The bootstrap command uses the same account service and hashing path later used by login-related commands.

- [ ] **Step 3: Prove migration and bootstrap behavior**

Run both migration round trips and the account-command tests against PostgreSQL. Confirm the stored hash is not the supplied password and the output never prints it.

Run: `pytest tests/unit/test_credentials.py tests/integration/test_account_migration.py -v`  
Expected: PASS.

- [ ] **Step 4: Review and commit**

Review the diff specifically for rollback completeness, secret exposure, database constraints, and timezone handling. Run Ruff and mypy, then:

```bash
git add backend/alembic.ini backend/alembic backend/app/core backend/app/domain/accounts.py backend/app/infrastructure/db.py backend/app/manage.py backend/tests/unit/test_credentials.py backend/tests/integration/test_account_migration.py
git commit -m "feat: persist accounts and secure credentials"
```

---

### Task 3: Implement access-token login, failure limits, and current-user authorization

**Files:**
- Create: `backend/app/domain/auth_policy.py`
- Create: `backend/app/application/auth_ports.py`
- Create: `backend/app/application/auth_service.py`
- Create: `backend/app/infrastructure/auth_store.py`
- Create: `backend/app/infrastructure/token_issuer.py`
- Create: `backend/app/interfaces/http/app.py`
- Create: `backend/app/interfaces/http/auth.py`
- Create: `backend/app/interfaces/http/dependencies.py`
- Create: `backend/app/interfaces/http/errors.py`
- Create: `backend/app/interfaces/http/schemas.py`
- Create: `backend/main.py`
- Test: `backend/tests/unit/test_auth_policy.py`
- Test: `backend/tests/integration/test_auth_login.py`

**Interfaces:**
- Produces `AuthService.login(login: str, password: str, source_ip: str, trace_id: str) -> LoginResult` with a 30-minute access token and initial refresh token.
- Produces `POST /api/v1/auth/login` with `{login,password}` and a response containing `{access_token, token_type, expires_in, user:{id,login,role}}`.
- Produces `GET /api/v1/me`; it requires `Authorization: Bearer <access_token>` and returns the same user shape.
- Produces `GET /healthz` and `GET /readyz`; readiness verifies the database and never includes connection details.
- Produces stable errors `AUTH_INVALID_CREDENTIALS`, `AUTH_RATE_LIMITED`, `AUTH_REQUIRED`, `AUTH_TOKEN_INVALID`, `AUTH_TOKEN_EXPIRED`, and `SERVICE_NOT_READY`.

- [ ] **Step 1: Write failing policy and API tests**

Policy tests cover exact rolling-window boundaries at 60 seconds and one hour, a 15-minute lockout, independent name/IP counters, and concurrent failures with no lost count. API tests cover a student and administrator login, wrong password, unknown user, disabled user, malformed JSON, oversized fields, missing/bad/expired/wrong-audience access tokens, a valid token with a deleted user, and database readiness failure.

The wrong-password and unknown-user assertions compare public status and body after replacing only `trace_id`. They must both return HTTP 401 and `AUTH_INVALID_CREDENTIALS`. Five failures from one source within a minute make the sixth request return 429, even when the sixth password is correct; after an injected clock advances beyond the window and lock, login succeeds.

Run: `pytest tests/unit/test_auth_policy.py tests/integration/test_auth_login.py -v`  
Expected: FAIL because login and authorization are not implemented.

- [ ] **Step 2: Implement the use case and HTTP boundary**

The application service depends on narrow protocols for account lookup, password verification, source/account throttling, access-token issuance, clock access, and security-event persistence. It does not import FastAPI or SQLAlchemy. Put concrete database operations and token signing in infrastructure.

Use a PostgreSQL transaction-scoped advisory lock keyed by a hash of each throttle identity before counting and inserting a failure. The lock key must be stable across processes. Check an existing active lock before password verification. When a lock is newly reached, stop verifying additional passwords; when account and IP both receive rows, use deterministic lock ordering. Success clears only that source/name failure history appropriate to the specified rules and adds a success security event.

JWT access tokens use an asymmetric or sufficiently strong configured signing secret, explicit issuer, audience, token type, subject, issued-at, expiry, and JWT ID. Validation must pin the accepted algorithm and all claims. Configuration defines secret strength and refuses weak values outside tests.

HTTP handlers translate domain/application errors centrally and attach a trace ID. Add request-size and field-length guards before password hashing. A process-local validator collects security headers and CORS rules; develop same-origin through Vite rather than enabling arbitrary origins.

- [ ] **Step 3: Verify policy and API contracts**

Run focused tests, then all backend tests. Use repeated concurrent test requests to confirm the sixth minute-window request cannot slip through. Inspect responses and logs to confirm no password, bearer token, database URL, or account-existence detail appears.

Run: `pytest tests/unit/test_auth_policy.py tests/integration/test_auth_login.py -v`  
Expected: PASS.

- [ ] **Step 4: Review and commit**

Review authorization dependencies, token claims, clock injection, transaction boundaries, timing/enumeration behavior, error masks, and config validation. Run Ruff and mypy.

```bash
git add backend/app/domain/auth_policy.py backend/app/application backend/app/infrastructure/auth_store.py backend/app/infrastructure/token_issuer.py backend/app/interfaces/http backend/main.py backend/tests/unit/test_auth_policy.py backend/tests/integration/test_auth_login.py
git commit -m "feat: add secure account login"
```

---

### Task 4: Add rotating refresh sessions, reuse detection, and logout

**Files:**
- Modify: `backend/app/application/auth_ports.py`
- Modify: `backend/app/application/auth_service.py`
- Modify: `backend/app/infrastructure/auth_store.py`
- Modify: `backend/app/interfaces/http/auth.py`
- Modify: `backend/app/interfaces/http/dependencies.py`
- Modify: `backend/app/interfaces/http/schemas.py`
- Test: `backend/tests/unit/test_session_policy.py`
- Test: `backend/tests/integration/test_auth_sessions.py`
- Test: `backend/tests/integration/test_auth_concurrency.py`

**Interfaces:**
- Produces `POST /api/v1/auth/refresh` with no request body; only the refresh cookie identifies the chain. It returns a new access token and replaces the cookie.
- Produces `POST /api/v1/auth/logout`, which revokes the presented chain, clears the cookie, and succeeds idempotently.
- Produces `AuthService.refresh(raw_token, trace_id) -> LoginResult` and `.logout(raw_token, trace_id) -> None`.
- Cookie settings are path `/api/v1/auth`, HttpOnly, SameSite Lax, Secure from configuration, with seven-day Max-Age matching database expiry.

- [ ] **Step 1: Write failing lifecycle tests**

Integration assertions:

```python
first = login(student)
second = refresh(first.refresh_cookie)
assert second.refresh_cookie != first.refresh_cookie
assert old_database_hash != new_database_hash
assert refresh(first.refresh_cookie).status == 401
assert refresh(second.refresh_cookie).status == 401  # family revoked after reuse
```

Cover expired tokens, unknown hashes, malformed/duplicate cookies, disabled users, logout, repeated logout, logout after rotation, and chained rotations. Two genuinely parallel refresh calls using the same row lock must produce one 200 and one reuse rejection; afterwards all family sessions must be revoked. Run the concurrency case repeatedly.

Run: `pytest tests/unit/test_session_policy.py tests/integration/test_auth_sessions.py tests/integration/test_auth_concurrency.py -v`  
Expected: FAIL because refresh/logout do not exist.

- [ ] **Step 2: Implement one transactional rotation**

Use `SELECT ... FOR UPDATE` on the presented session row. Bind token hashes to keyed HMAC with a server pepper so a database disclosure does not permit direct token lookup. Validate active user, not-expired session, expected token format, and chain state inside that transaction. Mark the old row rotated and insert exactly one replacement before commit. A second caller observes that rotation and revokes the entire family.

Return identical public errors for unknown, expired, and revoked refresh tokens. Log internal reasons in security events. Logout revokes the entire family, including when the presented token was already rotated; it remains safe after cookies are cleared. Set and clear cookies only at the HTTP boundary after application success, with development/production mode validation.

- [ ] **Step 3: Verify rotation, reuse, and cookie contracts**

Inspect Set-Cookie headers in development and production-style requests. Assert no refresh token is present in JSON bodies, URLs, logs, or database raw values. Confirm old and new browser cookies cannot be used together after replay detection.

Run all Task 4 tests and the full backend suite.  
Expected: PASS.

- [ ] **Step 4: Review and commit**

Review locking isolation, rollback behavior, family revocation, cookie deletion path/options, clock injection, and replay events. Run Ruff and mypy.

```bash
git add backend/app/application/auth_ports.py backend/app/application/auth_service.py backend/app/infrastructure/auth_store.py backend/app/interfaces/http/auth.py backend/app/interfaces/http/dependencies.py backend/app/interfaces/http/schemas.py backend/tests/unit/test_session_policy.py backend/tests/integration/test_auth_sessions.py backend/tests/integration/test_auth_concurrency.py
git commit -m "feat: rotate and revoke refresh sessions"
```

---

### Task 5: Build the login, session-restoration, and role-protected frontend

**Files:**
- Create: `frontend/package.json`, `package-lock.json`, `tsconfig.json`, `vite.config.ts`, `index.html`
- Create: `frontend/src/main.ts`, `App.vue`, `styles/base.css`
- Create: `frontend/src/api/http.ts`, `api/auth.ts`
- Create: `frontend/src/stores/auth.ts`
- Create: `frontend/src/router/index.ts`
- Create: `frontend/src/views/LoginView.vue`, `StudentHomeView.vue`, `AdminHomeView.vue`, `NotFoundView.vue`
- Create: `frontend/src/components/AppShell.vue`
- Test: `frontend/src/api/http.test.ts`, `frontend/src/stores/auth.test.ts`, `frontend/src/views/LoginView.test.ts`
- Test: `frontend/src/router/index.test.ts`

**Interfaces:**
- Produces frontend API functions `login(credentials)`, `refresh()`, `logout()`, and `getMe()` with typed payloads matching Task 3/4.
- Produces Pinia auth state `{accessToken, user, initialized}` and actions `login`, `restore`, `logout`, `expireSession`.
- Produces routes `/login`, `/`, `/admin`, and fallback. `/` requires any authenticated user; `/admin` requires `admin`.
- The HTTP client adds the in-memory bearer token, performs at most one refresh for an eligible 401, retries the original request once, and never retries login or refresh recursively.

- [ ] **Step 1: Write failing component/store tests**

Tests assert:

```ts
expect(useAuthStore().accessToken).toBeNull()
await store.restore()
expect(store.user?.role).toBe("student")
expect(localStorage.length).toBe(0)
expect(sessionStorage.length).toBe(0)
```

Add login success and stable failure cases, expired-session restoration, logout even when the server is temporarily unavailable (local credentials are still cleared with a visible notice), one-refresh-only behavior, concurrent requests sharing one refresh attempt, student denied `/admin`, admin admitted, fallback destination, keyboard submission, disabled submit while pending, and visible accessible error messages.

Run: `npm test -- --run`  
Expected: FAIL because the frontend behavior does not exist.

- [ ] **Step 2: Implement typed API, auth store, and guarded pages**

Use Vue Router metadata for roles and Pinia for state. The access token is never assigned to Web Storage, a readable cookie, a URL query, or a reactive field rendered by a template. Refresh credentials use the browser cookie through same-origin `fetch`. Share an in-flight restore/refresh promise so simultaneous requests do not rotate the same cookie concurrently.

Element Plus supplies form and feedback components without building a general design system. The login page labels every field, associates errors through `aria-describedby`, moves focus to the error summary, and works at 375px and 1366px widths. Student and administrator shells show the current role and logout action; administrator content is explicitly a first-stage placeholder, not fake metrics.

- [ ] **Step 3: Configure local proxy and verify build**

Vite proxies `/api` and `/healthz` to the configurable local backend origin and preserves cookies without rewriting response paths. The development client uses relative URLs. Run component/store tests, TypeScript checking, and production build.

Run: `npm test -- --run && npm run type-check && npm run build`  
Expected: PASS with no generated build artifacts staged.

- [ ] **Step 4: Review and commit**

Review authentication state transitions, request retry loops, stale user state, logout failure behavior, accessibility, responsive layout, and absence of token persistence. Run lint if configured in the package scripts.

```bash
git add frontend/package.json frontend/package-lock.json frontend/tsconfig.json frontend/vite.config.ts frontend/index.html frontend/src
git commit -m "feat: add authenticated browser shell"
```

---

### Task 6: Connect the real local system and prove the full journey

**Files:**
- Modify: `README.md`
- Modify: `.env.example`
- Create: `scripts/start-local.ps1`
- Create: `scripts/stop-local.ps1`
- Create: `backend/tests/integration/test_full_auth_journey.py`
- Create: `frontend/e2e/auth-smoke.spec.ts`
- Create: `frontend/playwright.config.ts`

**Interfaces:**
- Produces local scripts that start backend and frontend as tracked process IDs, refuse duplicate starts, expose logs, and stop only processes recorded by those scripts.
- Produces an end-to-end smoke test using a dedicated seeded student/admin in the test database, not production or development data.

- [ ] **Step 1: Write the failing journey tests**

The API journey logs in, calls `/me`, refreshes, verifies rotation, logs out, and proves both access and refresh credentials no longer restore access. The browser test visits the real Vite origin, logs in as student, reloads without re-entering credentials, verifies storage contains no access token, logs out, rejects the admin route, then logs in as administrator and reaches the protected admin shell.

Run backend journey and browser tests against local processes.  
Expected: FAIL until process scripts, proxy, and cookie behavior are connected.

- [ ] **Step 2: Implement explicit local orchestration**

Scripts load ignored local environment values, run migrations only on an explicit command, and keep runtime PIDs/logs inside ignored `.local/`. They do not auto-create default passwords or reset databases. Readiness waits for `/readyz`; failure stops newly started processes without killing unrelated processes on those ports.

Document exact first-run commands, database bootstrap, account creation, test commands, health checks, and shutdown. Document that pgvector installation remains outside this phase.

- [ ] **Step 3: Run the complete verification matrix**

Run:

```text
python -m pytest backend/tests -q
cd backend && ruff check . && mypy app
cd frontend && npm test -- --run && npm run type-check && npm run build
cd frontend && npm run e2e -- --project=chromium
```

Also perform the documented fresh-start journey manually. Check both 375px and 1366px viewports and inspect browser storage, cookies, network responses, and server logs. Expected: all automated checks pass and no credential/token leaks appear.

- [ ] **Step 4: Review and commit**

Review the scripts for path safety and process cleanup, the README against commands actually run, and the browser evidence against the acceptance criteria.

```bash
git add README.md .env.example scripts/start-local.ps1 scripts/stop-local.ps1 backend/tests/integration/test_full_auth_journey.py frontend/e2e/auth-smoke.spec.ts frontend/playwright.config.ts
git commit -m "test: verify the local authenticated journey"
```

---

### Task 7: Whole-module review and handoff

**Files:**
- Modify: files required by verified findings only
- Create: `docs/reviews/2026-12-15-walking-skeleton-review.md`

**Interfaces:**
- Produces a review record with scope, commands run, findings, and resolutions.

- [ ] **Step 1: Review the complete branch before integration**

Inspect every changed production and test file against the design. Check dependency direction, exported interfaces, error consistency, transaction boundaries, hidden credentials, dead code, test quality, accessibility, and unnecessary abstractions. Run the full verification matrix again after any fix.

- [ ] **Step 2: Record and resolve findings**

Record only real defects, evidence, fixes, and re-run results in the review document. Do not describe rehearsal output as already observed validation. Resolve all blocking findings before proceeding.

- [ ] **Step 3: Commit, push, and report**

```bash
git add docs/reviews/2026-12-15-walking-skeleton-review.md
git commit -m "docs: record walking skeleton review"
git push -u origin codex/auth-foundation
```

Report the tested commit, commands/results, any environment limitation, and the next coherent module boundary. Do not begin the knowledge-system module before this stage is accepted.
