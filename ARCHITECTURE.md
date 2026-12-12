# Meridian — Architecture

> **Status:** living document, last reviewed 2026-11-24.
> **Scope:** how Meridian is put together — components, responsibilities, invariants, tradeoffs.
> **Out of scope:** per-endpoint API reference (FastAPI serves it at `/api/docs`), prompt engineering (see `backend/docs/LLM_ROUTING.md`), backup procedures (see `backend/docs/BACKUP.md`), access policy rules (see `backend/docs/ACCESS_POLICY.md`), changelog (see `CHANGELOG.md`).
> **How to keep this accurate:** see §15.

## Table of contents

1. Purpose and scope
2. System overview
3. Backend
4. Data model
5. Frontend
6. Cross-cutting invariants
7. Failure modes
8. Deployment
9. Testing philosophy
10. Design tradeoffs
11. Known limitations
12. Contributor recipes
13. Open questions / future work
14. References
15. Keeping this document accurate

---
## 1. Purpose and scope

Meridian is a self-hosted web application for checking ideas. Users record observations, form hypotheses, make predictions, hold beliefs, ask questions, and define tasks — all connected in a graph. Shared workspaces called *laboratories* let a group test an idea together, with forecast calibration and a local LLM for translation, classification, embeddings, and image description.

The product is pre-1.0 (the version lives in `frontend/package.json` and is bumped by `scripts/release.sh`). The data model, API, and interface may change. Laboratories are not finished.

**What this document covers.** Components, responsibilities, data flow, invariants that must hold when the code changes, and design tradeoffs that look odd from the outside but are deliberate.

**What it does not cover.** Line-by-line behavior (read the code; every complex module has a Russian docstring explaining *why*). LLM prompt details (see `LLM_ROUTING.md`). Access-policy rules (see `ACCESS_POLICY.md`). Backup and restore (see `BACKUP.md`). Event-log and cascade-cleanup details (see `EVENT_LOG_AND_CLEANUP.md`). Laboratory checkpoints (see `LAB_CHECKPOINTS.md`).
## 2. System overview

### 2.1 Context

~~~mermaid
flowchart LR
  U[User] -->|HTTPS| P[Caddy reverse proxy]
  P -->|/api/*| B[Backend: FastAPI]
  P -->|/*| F[Frontend: Next.js]
  B -->|SQL| DB[(PostgreSQL + pgvector)]
  B -->|cache / queues| R[(Redis)]
  B -->|HTTP| O[Ollama on host]
  B -->|SMTP| M[SMTP relay]
  B -->|HTTPS| T[Cloudflare Turnstile]
  B -->|HTTPS| G[Google OAuth optional]
  B -->|HTTPS| D[DB-IP geo database optional]
~~~
### 2.2 Container topology

| Container | Role | Built from | Depends on |
|---|---|---|---|
| `postgres` | PostgreSQL 16 + pgvector | `pgvector/pgvector@sha256:ccc6e83d…` | — |
| `redis` | Cache, recheck queue, presence | `redis:7-alpine` | — |
| `backend` | FastAPI app (uvicorn) | `./backend` | postgres, redis, mailpit |
| `frontend` | Next.js (SSR + client) | `./frontend` | backend |
| `recheck-worker` | Background worker: Redis queue, session purge | `./backend` | postgres, redis |
| `mailpit` | Local email catcher; the backend depends on it, so the production overlay starts it too and it delivers nothing (see README) | `axllent/mailpit` | — |
| `backend-test` | Test runner for pytest (dev only) | `./backend` | postgres-test, redis |
| `postgres-test` | Test database (dev only) | same image as prod | — |
| `caddy` | HTTPS reverse proxy (production overlay) | `caddy:2-alpine` | backend, frontend |

`backend` and `recheck-worker` share the same image but different commands (`uvicorn app.main:app` vs `python -m app.services.recheck_worker`). `backend-test` is the same image with `sleep infinity` and mounted sources.

---
## 3. Backend

### 3.1 Layers and entry points

~~~text
app/main.py              — FastAPI app, lifespan, router registration
app/api/v1/*.py          — routers, one per domain area
app/core/*.py            — config, deps, security, access policy, i18n, registries
app/services/*.py        — domain services, background jobs, LLM, files, event log
app/models/*.py          — SQLAlchemy ORM
app/db/*.py              — engine, session, redis
app/schemas/*.py         — Pydantic
app/main.py::lifespan    — APScheduler setup, config warnings, stale-embedding log
~~~

Every router is mounted under `/api/v1`. FastAPI docs at `/api/docs`. `/api/health` returns hardcoded `{"status": "ok", "version": "1.0.0"}` — see §11.

### 3.2 Configuration and startup

`pydantic-settings`, `.env`, `core/config.py`. Two-tier validation:
- **Errors** stop the process at import time (e.g., placeholder `SECRET_KEY` in production). Runs before Alembic.
- **Warnings** printed once from `lifespan` (e.g., empty `TURNSTILE_SECRET_KEY`, `SMTP_HOST=mailpit`).

`backend/entrypoint.sh` runs `python -m scripts.migrate_with_lock` before `uvicorn`. `migrate_with_lock.py` takes a PostgreSQL advisory lock (`pg_advisory_lock(727271001)`), preventing replica races.
### 3.3 Sessions and event log

`AsyncSessionLocal` uses `sync_session_class=AppSession` — the only class that emits `Event` rows. See §6 invariant 1.

**Event log mechanism.** `services/event_log.py` uses `@event.listens_for(AppSession, "before_flush")`.
- `created` rows written manually in routers via `emit_event()`.
- `updated` and `deleted` captured automatically. Per-model `_EXCLUDED_FIELDS` skips cache fields.
- `status_changed` manually emitted and **deliberately duplicated** in `updated` (§10).

**Cascade cleanup.** `deleted` events trigger cleanup of `POLYMORPHIC_CHILD_MODELS`, `Link`, `EntityHypothesis`, `RecordShare`, `EntityMention`, and files. Files collected in `session.info["_pending_file_cleanup"]`, removed in `after_commit`, cleared in `after_rollback` (invariant 5).

**actor_id.** Set via `session.info["actor_id"] = user.id` in `deps.py`. Fallback: system user. Raises `RuntimeError` if missing.

### 3.4 Access model

`core/lab_access.py` — rules documented in `backend/docs/ACCESS_POLICY.md`. Summary:
- **VIEW** — Owner OR lab member OR `public`. Guests — only `public`. Default `403`; `hide_as_404` only in `comments.py`.
- **LINK** — `can_link` = `get_entity_for_view`. Linking is deliberate publication.
- **LAB MANAGE** — Organizational ops only (hypotheses, scales). Content is owner-only.
- **CONTRIBUTE** — *deliberately absent*.
- **`opened_via_link_condition`** — Private record readable via link only with explicit consent (`RecordShare`), one step deep, never to guests.
- **Frozen visibility** — Closed predictions cannot change lab/visibility (`ensure_prediction_visibility_not_frozen`).

**Publication consent.** `require_publication_consent` returns `409 needs_consent`; client retries with `share=me|lab|public`. `revoke_shares` on link delete. `reset_shares_on_visibility_change` clears consents.

**Guest access.** `frontend/lib/guest-access.ts::GUEST_ALLOWED` is the single source of truth. `providers.tsx` opens `AuthGateModal` on 403 if no user.
### 3.5 Files

Two pipelines.
- **Images (`EntityImage`)**: `uploads/`, mounted at `/api/uploads`. Access by `_require_view`.
- **Attachments (`EntityAttachment`)**: `attachments/`, **outside** static. Served only via authenticated endpoints. Type determined by whitelist + magic bytes/zip/UTF-8. `Content-Type` ignored. HTML/SVG/XML/exec rejected. Name is `uuid4().hex + ext`. `resolve_attachment_path` defends against traversal. Limits: 10 MB / 256 KB inline. Soft delete; physical in `attachment_gc` after 180 days.

### 3.6 Soft delete, trash, undo

`SoftDeleteMixin` on 6 first-class entities. `Result` exception (§11). Trash unbounded; physical delete via `purge_entity` (`_PRE_PURGE_HOOKS` for `prediction`). `soft_deleted`/`restored` events explicitly emitted.

`POST /undo/.../undo/{event_id}` reverts a field. Owner-only. `reverts_event_id` marks "undo of undo".

### 3.7 Internationalization

- `UIStringTranslation` (public).
- `ContentTranslation` (encrypted via `EncryptedText`), keyed by `(type, id, field, lang)`.

Server: `/i18n/ensure` and `/i18n/ensure-content`. Whitelist `_ROWS` in `translatable_fields.py`. `ensure_ui_translations` is the shared core of the endpoint and of `scripts/warm_i18n.py`. A guest gets ready translations from the cache only and never makes the model work, except for the strings in `AUTH_UI_STRINGS`, which are rate-limited in memory. A new language is therefore filled by a signed-in user or by the warm-up script, not by guests.

A model answer is accepted key by key (`_reliable_translations` in `services/ai.py`): the key must match, the value must be a non-empty string with the same placeholders, and a key repeated in the answer is rejected. Values are never assigned by position. Missing keys are asked again (`_TRANSLATE_ATTEMPTS`); what is still missing is returned in `missing` and stays untranslated. The key sent to the model is derived from the source text (`_to_model_payload`), so an omitted answer cannot shift the others.

Frontend: `lib/i18n/` with `chunked-loader`, `useT`, `useContentT`, `useDynamicT`. The loader sends strings in sequential batches: keys the screen already asked for through `useT` go first, and a batch is capped by text volume (`CHUNK_MAX_CHARS`) because the reverse proxy cuts a request after a minute. `translationScope: "content"` is placeholder.

Record text with links is translated as the field `preview_html`. `services/html_translate.py` replaces every tag with a numbered marker before the model sees the text and puts the tags back from the original afterwards, so an address can never be changed by the translation. If a marker is lost, duplicated or the model adds markup of its own, the translation falls back to plain text without links. The translation mode is kept in the browser (`restoreTranslationScope` in `store.ts`). `useT` does not read it, so the interface follows the language alone, and only the content hook honors the mode. Statuses stored with the letter yo are shown without it through `useDynamicT` with the option `noYo`.
### 3.8 AI / LLM routing

`llm_router.py` routes 5 tasks (`translate`, `analysis`, `reflection`, `vision`, `embedding`) with budget-aware truncation (`_water_fill`, `fit_texts`).

`ai.py` does business logic. `_call_llm` uses lanes. `AIUnavailable` → global `503`.

Local Ollama only. Without it, app runs, AI features unavailable.

### 3.9 Background tasks

1. **APScheduler in-process.** Every job is a `CronTrigger` in UTC taken from one constant, `SCHEDULE_UTC` in `app/main.py`, and registered by `setup_scheduler_jobs` (`misfire_grace_time=600`, `coalesce=True`, `max_instances=1`). There is no `interval` trigger and no `next_run_time`, so the schedule does not depend on when the backend started or how often it is redeployed.
   - Daily: `run_delayed_recheck` (enqueue only) 03:00, `run_attachment_gc` 03:10, `run_attachment_version_gc` 03:20, `run_checkpoint_blob_gc` 03:30, `run_anchor_round` 03:40, `send_due_prediction_reminders` 06:00, `send_fork_update_emails` 06:05.
   - Every six hours: `run_anchor_upgrade` at 01:15, 07:15, 13:15 and 19:15.
   - Limitation: APScheduler keeps no run history. A restart at the exact moment a job fires loses that run; it waits for the next scheduled time (the next day for daily jobs, at most six hours for the anchor upgrade). The jobs are idempotent, so a lost run is only a delay.
2. **`recheck-worker`**: Redis `BLPOP` on `recheck:queue`, 60s timeout, daily `purge_dead_sessions`, SIGTERM handling.

### 3.10 Database migrations

Alembic. `migrate_with_lock.py` wraps `alembic upgrade head` in advisory lock. `create_all()` deliberately removed.

### 3.11 Client address

`core/client_ip.py::client_ip` is the only place that reads the client address: country checks, sign-in session records and the guest rate limit all use it. It trusts `X-Real-IP`, so the proxy must overwrite that header with the client address, and the backend port must not be reachable around the proxy. Reading the connection address directly would give the address of the proxy for every client.

### 3.12 Feed previews

Feed cards carry a preview of the record text, which is HTML from the editor. `services/html_truncate.py::truncate_html` cuts it by visible text, not by characters of markup, so a link is never lost to a cut inside a tag and a long address does not eat the budget. The full text is sent only for a single record page.

### 3.13 Rate limiting

`core/rate_limit.py` counts requests per window in Redis. The counter and its expiry are set in one script, so a key can never be left without a lifetime. Sign-in is limited by address, by the pair of name and address, and by name alone: a stranger from another address cannot lock the owner out, while a guessing run spread over many addresses still meets the per-name ceiling. Password reset is limited by address and by e-mail, and unknown e-mails are counted too, so the answer does not reveal which accounts exist. Sign-up is limited by address and counts only the attempts that passed the Turnstile check, so a failed check does not use up the budget. Names and e-mails are stored as hashes. The thresholds are settings (`RATE_LIMIT_LOGIN_PAIR` and its neighbors in `core/config.py`). If Redis is unavailable, requests pass and a warning is logged, in line with the failure table below.

### 3.14 Feed groups and personal assemblies

Feed cards are built from links by `services/feed_groups.py`. `_edges_for` and `_edges_around` (`api/v1/feed.py`) collect the links from three sources: the `links` table, `entity_hypotheses` and `predictions.hypothesis_id`. The last one produces a link whose kind follows `confirms_hypothesis_if_true` (`FIELD_STANCE`), and for that pair it replaces the kinds from the other sources, because the field is what feeds the hypothesis signal. `build_groups` groups the records of the chosen feed. `build_personal_cores` builds a card around a record the viewer has assigned; it replaces the automatic card with the same centre. The interface calls this an assembly, while the code keeps the older name `PersonalCoreAssignment` (table `personal_core_assignments`).

- An assignment is a private view preference. It changes neither visibility nor links, and other people do not see it. Lab checkpoints exclude it, the data export includes it (`feed_assemblies`), and it is removed with the account or with a purged record (`POLYMORPHIC_CHILD_MODELS`).
- In a given feed an assignment is in exactly one state: assembled (the record has at least one linked record there), waiting (the record is there without links) or outside (the record is not in that feed). The group endpoints return the three counts and accept a filter for the assembled cards; waiting and outside assignments have their own paginated lists (`_assignment_list`).
- A title and a preview in those lists pass `entity_visibility_filter`. A record the viewer can no longer open is listed without content and without a reason.
- A laboratory feed admits members and, for a public laboratory, anyone signed in (`_lab_feed_access`).
- `has_links` describes links inside the returned feed or record page only (`_mark_viewer_state`).

---
## 4. Data model

### 4.1 First-class entities
Six types with `TimestampMixin` and `SoftDeleteMixin`: `Observation`, `Hypothesis`, `Prediction`, `Worldview`, `Question`, `ResearchTask`. `Result` is separate: it has no `SoftDeleteMixin` and is not first-class in the event log or graph (§11).

Shared: `id`, `user_id`, `visibility`, `lab_id`. Slugs use `UniqueConstraint` + `soft_delete_index`.

`Observation.importance` nullable (`None ≠ 0`). `Hypothesis.evidence_signal` (surprisal), `evidence_diversity_cache` (JSONB). `Prediction.confidence`, `signal_contribution`, `lab_signal_contribution`.

### 4.2 Graph
Single `Link` table with `from_type/from_id/to_type/to_id`, `link_type`.

### 4.3 Polymorphic children
`EntityTag`, `EntityImage`, `EntityAttachment`, `SourceDocument`, `EntityEmbedding`, `EntityStage`, `EntityComment`, `UserCommentSeen`, `EntityReflection`, `EntityReflectionInsight`, `ScaleValue`, `ContentTranslation`, `PersonalCoreAssignment`. Cleanup via `POLYMORPHIC_CHILD_MODELS`.

### 4.4 Audit, versions, checkpoints
`Event`, `Session`, `EntityAttachmentVersion`, `LabCheckpoint`/`LabCheckpointItem`, `RecordShare`.

**Forking** (spec: `backend/docs/FORKING.md`). A hypothesis or a worldview record (`FORK_ROOT_TYPES` in `services/fork_graph.py`) can be forked together with its directly connected records, which enter the branch only as surroundings of the root; a whole laboratory can be forked too, its records and links into a new closed laboratory (`services/fork_lab.py`, with the same dialog as for records). The copy belongs to the user who forked it and records the original author as provenance. Public records carry CC BY-SA 4.0 (`PUBLIC_TERMS` in `core/record_terms.py`), granted when a record becomes public (`services/terms.py`), and a copy keeps the terms of its source (`ForkItem.source_terms`). Laboratory forks are designed to build on the checkpoint machinery: `LabCheckpoint.parent_id` already permits a cross-lab parent (a snapshot of another lab), `object_key` (`LabCheckpointItem.object_key`) stays stable for diff/merge, and the hash chain (`commit_hash`, `parent_commit_hash` in `services/checkpoint_hash.py`) is preserved on the copy rather than made temporary. Copied predictions never enter calibration: they carry `calibration_source = "fork"` and `PredictionCalibrationResidue` is not written for them (`services/calibration_source.py:calibration_rows`, `services/soft_delete.py:_PRE_PURGE_HOOKS`). Execution is asynchronous: a request creates a `forks` row and queues it on Redis, and the `fork-worker` service copies everything in one transaction and only then marks the fork ready, so half-copied records are never visible and cancelling before that commit leaves no rows or files.
**Notifications and merge of fork updates** (spec: `backend/docs/NOTIFICATIONS.md`). The bell is a computed view over provider modules (`services/notifications/`: comments, contradictions, fork updates), each call isolated by a savepoint, with exact counts and 20 items per kind; there is no event table. A change in the original of a branch is detected by comparing a hash of the content fields of the source (`services/fork_content.py`, `services/fork_updates.py`) with the baseline stored per `fork_items` row, and a daily job mails one letter per person (`services/fork_updates_mail.py`). The owner of a branch resolves each change by hand (`services/fork_merge.py`, `api/v1/fork_merge_api.py`): accept (plain assignment of the content fields, so the event log and undo work, links rewritten to the copies of the branch), keep, add a new record with its links, or dismiss it.
**External anchor** (spec: `backend/docs/LAB_CHECKPOINTS.md`, the section on the external anchor). Snapshot hashes are anchored to Bitcoin through OpenTimestamps, so that the existence of a snapshot at a date can be shown without trusting the server. Each snapshot is one leaf, `b"meridian.checkpoint.v1:" + bytes.fromhex(commit_hash)`; the leaves of one round (all snapshots without an anchor yet) form a Merkle tree with RFC 6962 hashing, and its root goes to the public calendars listed in `anchor_ots.CALENDARS`. Rounds are stored in `checkpoint_anchors` (root, proof, `btc_height`, `confirmed_at`) and their leaves in `checkpoint_anchor_leaves`. The leaves outlive the snapshot and its laboratory (`checkpoint_id` becomes NULL), because without them the tree could not be recomputed. Snapshots that existed before the first round are anchored retroactively, so an anchor date means "no later than". `run_anchor_round` creates a round and `run_anchor_upgrade` upgrades pending proofs and records the block when one confirms them. `commit_hash` is computed with the schema version stored on the snapshot itself (`LabCheckpoint.schema_version`), so raising `SCHEMA_VERSION` does not break the verification of older snapshots.

## 5. Frontend

### 5.1 Routing
Next.js 16 App Router with three route groups: `(app)` for the signed-in application and its public reading pages, `(auth)` for the sign-in pages, and `(site)` for the public site, whose home page lives at the root address. The site group is wrapped by `SiteShell`, which does not wait for the session: the text of the page and the header links are in the server HTML, and the sign-in buttons are replaced when the session is confirmed. `GUEST_ALLOWED` and `PRERENDERED_PATHS` in `guest-access.ts` list the paths a guest may open and the paths whose text is in the server HTML; the root address is in both, and it is matched only as itself, never as a prefix of other paths. The home page holds a sandbox (`HomeSandbox`) that works only in the browser: tests check that nothing typed into it is sent or stored, and the limits of its confidence slider come from the maturity model served by the backend. The calibration test (`HomeQuiz`, statements in `lib/site/calibration-quiz.ts`) and the branching example (`HomeFork`) run entirely in the browser and store nothing.

### 5.2 State
Zustand (`store.ts`): user, locale, translations, authGate. TanStack Query: `staleTime: 30s`, `retry: 1`.

### 5.3 API client
`api.ts` — axios, `withCredentials: true`. 409 `needs_consent` → `askConsent`; 401 → refresh, redirect only if not guest path.

### 5.4 i18n
See §3.7.

### 5.5 Components
`entities/`, `ui/`, `labs/`, `layout/`, `feed/`, etc. under `frontend/components/`.

### 5.6 Guard tests
`*.guard.test.ts` — no hardcoded ru, no native alerts, no trackers, etc. `html-sinks.test.ts` allows `dangerouslySetInnerHTML` only with sanitized HTML (`sanitizeHtml`, `renderableHtml`) or `safeJsonLd`.

### 5.7 Search and sharing

- The language is not part of the URL: interface language and content language are switched independently, and a record has one canonical address.
- The home page at the root address is its own canonical address (it used to redirect to the feed) and has the highest sitemap priority. Russian is the only indexed language by decision, not by omission: other languages come from the client translation for a live visitor, and no English traffic is expected.
- Public pages with server text are listed in `PRERENDERED_PATHS` (`guest-access.ts`). `sitemap.ts` lists exactly those plus public records from `/feed/public/sitemap`. Client-only lists, sign-in pages and pages closed in `robots.ts` are not listed.
- The discussion page is split in two: `page.tsx` is a server component that fetches the record group with `fetchEntityGroup` and passes it to `discussion-client.tsx` as initial data, so the record text is in the server HTML. The data is anonymous, so it is marked stale and refetched with the rights of the person. A record the guest cannot see gives `null`, and the client loads it itself.
- `generateMetadata` in the discussion layout builds the title, description and OpenGraph from the record. Only a public record is indexable, and the author is never put into metadata. `articleJsonLd` builds the structured data and `safeJsonLd` is the only serializer allowed inside a script tag.
- Section pages use `pageMetadata`: title, description, canonical address and share tags come from one place. The share image of a record is `opengraph-image.tsx` next to the discussion page and draws text only for a public record. The site image is `app/opengraph-image.tsx`. Fonts are read from `assets/fonts` through `ogFonts`, because a `fetch` of a file address does not work in the server runtime.
- Link text inside feed cards appears after mount. The server has no DOM and cleans HTML differently, so the first render is plain text (`useSyncExternalStore` with a server value) and the markup of the server and the browser stay equal.

### 5.8 Creating records from a laboratory

A creation form opened with a laboratory offers no visibility choice: it shows the resulting visibility (`LabLockedNote`) and sends that laboratory, and the server derives the visibility. `LabAwareAddMenu` passes the laboratory only to its members, because the server rejects a record attached by anyone else. It is used by the cards of a laboratory feed, by the discussion page of a laboratory record and by the hypotheses rail. Cards of the public feed pass no laboratory.

---
## 6. Cross-cutting invariants

1. **Event log via `AppSession` only** — Bare `Session` loses audit silently.
2. **Polymorphic children in `POLYMORPHIC_CHILD_MODELS`** — Orphans on hard delete otherwise.
3. **New `Text` columns in `text_fields.py`** — `RICH` or `PLAIN`.
4. **New translatable fields in `_ROWS`** — Guard test ensures sync.
5. **Files removed after `after_commit`** — Prevents orphaned files on rollback.
6. **Version bumped by `release.sh` only** — Does not touch `main.py` (see §11).
7. **Feed event types in `FEED_EVENT_TYPES`** — Feed reads only from `events`.
8. **New entities via `entity_registry.py`** — Avoid 3rd copy of `_ENTITY_MODELS`.
9. **`Result` not first-class** — Not in `ENTITY_MODELS`. Cleanup in router, not event log.
10. **Closed predictions frozen** — `ensure_prediction_visibility_not_frozen`.
11. **A new table or GET route needs a recorded decision** — a table tied to users or records is either captured by lab checkpoints or excluded with a reason, and a GET route without a visibility guard in its body is classified in `test_get_routes_registry.py`. Selected test files do not include these guards, so run them whenever such a change is made.

---
## 7. Failure modes

| Failure | Handling |
|---|---|
| Ollama down | 503, app runs |
| Redis down | Silent degradation; rate limits are not applied and a warning is logged |
| PostgreSQL down | 500 |
| Turnstile down | **Fail-closed** (sign-up blocked) |
| GeoIP missing | **Fail-open** (country unknown) |
| Wrong encryption key | **Silent ciphertext** (§11) |
| System user missing | `RuntimeError` |
| Migration fails | `set -e` in entrypoint |
| Caddy restart | `lb_try_duration 20s` retries |

## 8. Deployment

Production: `docker-compose.prod.yml` + `Caddyfile`. HTTPS, `max_size 20MB`, `/api/*` → backend, `X-Real-IP` overwritten. The backend reads the client address only through `core/client_ip.py`, so any other proxy must overwrite this header too, and the backend port must not be reachable around the proxy.

Backups: `scripts/backup/` with age-encryption. You supply your own age public key; none ships with the repository.

## 9. Testing philosophy

- **Backend**: pytest + real PostgreSQL + real Ollama.
- **Frontend**: vitest + Playwright.
- **Infra**: bash scripts in `scripts/`. **No GitHub Actions**.
- **Routes**: tests walk the routes through `iter_api_routes` (`tests/route_utils.py`), because FastAPI wraps included routers.

## 10. Design tradeoffs

1. `status_changed` duplicated in `updated`.
2. Event log opt-in via `AppSession`.
3. APScheduler in-process (duplicates on scale).
4. "Opened via link" one step deep.
5. Publication consent required (409).
6. `reset_shares` clears all consents.
7. `Result` without soft-delete (hard delete only for draft).
8. `EncryptedText` at app layer (no server compromise protection).
9. No refresh-token rotation (30-day session).
10. Turnstile fail-closed, GeoIP fail-open.
11. `release.sh` doesn't touch the API version reported by `/api/health`.

## 11. Known limitations

- **No CI** (manual bash tests).
- **Two older counters** in the contradiction and question endpoints set the expiry in a separate call, so a crash between the two calls can leave a key without a lifetime. They should move to `core/rate_limit.py`.
- **`/i18n/ensure` rate limit in-memory**.
- **`EncryptedText` returns ciphertext** silently.
- **`_generate_username_from_email` race condition** (500 instead of friendly error).
- **`translationScope: "content"` is a placeholder**: only the content hook reads the scope, the interface follows the language alone.
- **`/api/health` reports a hardcoded version `1.0.0`**, unrelated to the product version.
- **`API_BASE_URL` default `localhost:8000`**.
- **`Result` outside event log.** `DELETE` uses `db.delete(res)`. Cascade doesn't run (`Result` not in `ENTITY_MODELS`). `EntityMention` cleanup expected by test but not visible. Needs attention.
- **`_ENTITY_MODELS` duplicated** in `recheck_worker.py` and `contradiction_recheck.py`.
- **`print()` instead of `logger`** in workers.
- **Translation of record text with links is best effort**: when the model loses a marker, the translation keeps the text and drops the links.
- **Layout shifts to the right on very wide screens.** Seen in a television browser with a very wide screen, on every page checked, including the signed-in application. The cause is not investigated.
- **A prediction linked to a hypothesis through the link dialog does not feed its signal.** Linking an existing hypothesis or prediction, and creating a hypothesis from a prediction, add a row in `links`. The signal calculations read only `predictions.hypothesis_id`, which is set when a prediction is created for a hypothesis or edited, so a linked prediction changes nothing even after it is checked, although the dialog offers the confirming and refuting kinds. Wanted: such links count once the prediction is checked. This needs a design for several hypotheses per prediction (a stored contribution per pair), a pair that has both the field and a row, and predictions that are already closed.
- **Reverse link race.** `add_link` looks for a mirrored link before the insert, while the unique constraint on `links` respects direction, so two concurrent requests can still create both rows. Closing this needs a database constraint and a migration.
- **Personal feed grouping: deferred interface work.**
  - Preview the result next to the action: before the click, say how many records will be gathered around this one. The count comes from the server and covers only the links of the current feed that the viewer can access.
  - On desktop, show the action on a group member on hover or keyboard focus, and keep the assigned mark always visible. On touch devices, keep the action visible in a muted style.
  - Show one dismissible hint with a practical example when the user first meets the feature.
  - Check comprehension with a person who has not seen the feature, by asking what happens after pressing the action and who will see the result.
- **Personal assemblies have no limits, by decision.** Load was measured only for one viewer with sequential requests. Not measured: concurrent requests, many assignments that each have many linked records, and a much larger feed. The assignment lists read all records of the feed on every request, and linked records inside a card are not paginated, so the response grows with them. The first response to load problems is measuring these cases.
- **A new private record does not show up in the public feed.** A record created from a card there is private by default, so the card still says that the feed has no linked records and does not explain why. Linking an existing record that is outside the feed looks the same.
- **Two dialog shells.** `Modal` in `components/ui/modal.tsx` keeps the older grey look. Its `meridian` prop switches to the shell that matches `ConfirmHost`, and `ForkDialog` uses it. Wanted: every dialog on the new shell, with matching buttons, checked on a narrow screen.
- **The fork worker runs one fork at a time and sets its heartbeat only when a fork starts.** `fork_runner._claim` writes `heartbeat_at` once and `fork_worker` handles the queue sequentially, so the sweep for stuck forks never runs while a fork is being copied and a long copy only delays the forks behind it. With a second worker process or concurrent forks, the stale window (`FORK_STALE_SECONDS`, 300 s) would let another worker take a fork that is still being copied. Trigger to fix: a second fork-worker, concurrent forks, or a laboratory of about a hundred records (today the largest has 7 and `FORK_MAX_ITEMS` is 300). Fix: refresh `heartbeat_at` from a separate session while copying, with a test that holds a slow copy open and asserts that a second `_claim` fails.
- **Record forms are built separately.** The creation and edit forms of the record types do not share one skeleton (`components/entities/forms/observation-form.tsx`, `components/entities/forms/prediction-form.tsx`, and separate modals and pages for the other types), so a change that must reach every form, such as the visibility warning, has to be repeated and can be missed. Wanted: one form skeleton for all record types.
- **Translation check has a blind spot:** two values swapped under correct keys that carry no placeholders cannot be detected.
- **Fork is partly implemented** (`backend/docs/FORKING.md`). The server side of the first stage is in place: one record with its directly connected records is copied by `services/fork_copy.py`, `services/fork_graph.py` and `services/fork_files.py`, run by `services/fork_runner.py` and `services/fork_worker.py`, and exposed by `api/v1/forks.py`. The interface for one record (the branch dialog, the origin block, publishing and deleting a branch) is in `components/forks/ForkDialog.tsx`, `components/forks/OriginBlock.tsx` and `components/forks/PublishDialog.tsx`. Laboratory forks are in place, server and interface (`services/fork_lab.py`, the same `ForkDialog`); copies of a deleted account's work stay with their owners, and only the author's name leaves them (FORKING.md §13).
- **Anchor proof check needs a Bitcoin node.** The specialist recipe in `LAB_CHECKPOINTS.md` ends with `ots verify -d <root> file.ots`, which needs a local Bitcoin node (the `ots` client reads its cookie file or `bitcoin.conf`, and has a `--bitcoin-node` option), and the recipe does not say so. The root computation was checked against an independent implementation, but the proof stored for the first round was seen only through a truncated `ots info`, so it is not confirmed that it contains the Bitcoin attestation. Wanted: inspect the stored proof in full, state the node requirement in the recipe, and choose a check that needs no node if one exists.

---
## 12. Contributor recipes

**12.1 Add first-class entity type:** model, migration, `ENTITY_MODELS`, `_ROWS`, `text_fields.py`, `_EXCLUDED_FIELDS`, cascade branch, router, `include_router`, `ENTITY_ROUTES`, API client, test.

**12.2 Add polymorphic child:** model, migration, `POLYMORPHIC_CHILD_MODELS`, file cleanup if needed, test.

**12.3 Add translatable field:** `_ROWS`, `useContentT`, guard test.

**12.4 Add `Text` column:** `text_fields.py`, guard test.

**12.5 Add feed event:** `emit_event`, `FEED_EVENT_TYPES`.

## 13. Open questions

- Refresh-token rotation.
- Lab federation.
- `recheck_worker` scaling.
- `_ENTITY_MODELS` deduplication.
- `EncryptedText` observability.
- CI.
- **Fork:** merge conflicts on equal `object_key`, cross-instance naming for federation, and an optional "keep anonymously / keep my name" choice at account deletion (not built: nobody asked, see FORKING.md §13).
- **Home page:** compare the result of the calibration test with the real calibration of a signed-in user. It needs stored results, and the home page stores nothing today.
- Branching another user's non-public content of a closed laboratory — not supported; depends on access-control design, deferred to open questions.
- A copy of a closed prediction remains private forever — conflicts with status transfer, not resolved here.

## 14. References

**Repo:** `README.md`, `CHANGELOG.md`, `SECURITY.md`, `LICENSE`, `backend/docs/*`.
**External:** FastAPI, SQLAlchemy, Alembic, PostgreSQL + pgvector, Redis, Next.js 16, React 19, Tailwind 4, Ollama, Turnstile.

## 15. Keeping this document accurate

- Update §6 on invariant changes.
- Update §10 on new tradeoffs.
- Update §11 on new limitations.
- Do not duplicate companion docs.

## Technical debt after v0.28.0

- Forms unification: the create and edit forms of the six record types differ, so a new notice has to be added in several places. One shared form shape removes that.
- Orphan comment-image cleanup: files in `uploads/comments` stay after their comments or branches are deleted. A periodic cleaner should remove the unreferenced ones.
- Move `_check_entity_access` and `_entity_display_title` from the API layer into services: notifications and merge import them from a router module, which breaks the layering.
