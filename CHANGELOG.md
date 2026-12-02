# Changelog

## [Unreleased]

- An exclusive is admitted against the card less what its sleeping elastics still hold: vLLM asleep keeps ~1 GiB (CUDA
  context, measured live with h2o and clef on the 4090), which the budget counted nowhere — h2o (18.7 GiB) was admitted
  with a 1 GiB over-count. Scoped to exclusive admission: counting it in the elastics' own fit made hypothesis find
  wake/sleep flapping between several elastics, twice; the elastic fit stays as it was.
- A hold is logged and published to `recent` once, when it appears, not on every pass: with docling labelled (2 GiB
  burst) and both TEIs up, the card is over-committed and vLLM is held at its floor for as long as it lasts — every
  2 s a warning, and the e-procs view's recent actions buried under the same line.
- An awake elastic that no longer fits stays awake at its KV floor (Hold, reported) when the over-commit comes from
  tenants it outranks or from memory nobody declared; it sleeps only for other elastics or a burst that outranks it.
  A burst is admitted only when every awake elastic of its priority or higher still fits beside it. Found live under
  load (12 vLLM generations + both TEIs cold + docling converting, 2026-12-02): all 200, 0 OOM, peak 22.2/24 GiB — but
  docling's model load (memory no tenant declared) put vLLM to sleep for seconds. vLLM first: the newcomer meets the
  full card, never the engine already serving.
- The KV limit of an elastic kept awake past its fit is its floor (surplus 0); before, the surplus was counted as if
  it had not been kept.
- Gate: the daemon serves the Docker Engine API on `ARBITER_GATE` (aiohttp, Unix socket) for Sablier; a burst or
  exclusive tenant's `POST /containers/{id}/start` waits for the arbiter's admission (ask → leader makes room →
  starts it → 204), every other call is streamed through to `DOCKER_SOCKET`. Sablier v1.22.1 honours `DOCKER_HOST`
  (`client.FromEnv`) and has no pre-start hook: the socket is the hook, Sablier unmodified (TODO_lease).
- Snapshot: every pass written atomically to `<ARBITER_STATE>/state.json` (0644): devices, tenants, plan, the last 20
  actions; the view of e-procs reads it.
- Sessions: `SABLIER_URL` → each tenant's `expires_at` from Sablier's `sablier_session_expires_at_timestamp_seconds`
  gauge (reading it never renews a session); `prometheus-client` parses the exposition format.
- `ReconcileRunner.request(ref)`: a start asked by container name, id or id prefix (≥ 12), admitted through the leader.
- Priority: a burst is admitted only when it puts to sleep no elastic of its priority or higher — it may shrink their
  KV, never sleep them; it waits (Hold) otherwise. Found live: embed-tei (2 GiB reserved) put vLLM (19 GiB) to sleep
  on a 24 GiB card; Damien's rule is vLLM first. Bursts that must sleep vLLM (docling 2B) declare a higher priority.
- the arbiter (TODO_arbiter steps 2–5): labels `arbiter.{class,request,priority,gpu,elastic,needs,url,kv}`; `MemoryArbiter` — pure, per device: residents measured, bursts and exclusives reserved while they run, memory no tenant holds never given away, elastics by priority, a kvcached one's KV limit = its floor + its share of the surplus, a needed tenant never slept, a pending exclusive or burst started only once its card is ready; 21 tests incl. 5 hypothesis invariants (floor, exclusive alone, needed never sleeps, budget holds, settles within three passes) that found three real bugs (cross-device needs, a footprint past its request, a generator fault).
- providers: NVML (adapter), Docker (aiodocker; PID → container by cgroup), vLLM sleep mode (aiohttp), kvcached limits through `docker exec` of banked statements (no kvcached or torch in the arbiter), an intent store (flock-elected single writer + expiring asks).
- `ReconcileRunner`: level-triggered — the world rebuilt each pass, Docker events wake it, a tick covers the rest; one writer per host (the first live run had `arbiter run` and the daemon fighting: sleep/wake every 4 s — fixed by the lead lock).
- CLI: `arbiter status | serve | run NAME`.
- live on the 4090: idle → `SetLimit(vllm, 2.38 GiB)`, once; burst 6 GiB via `arbiter run` → vLLM asleep, burst in 8.6 s, survived (exit 0, no OOM), vLLM awake on its death event at once and answering; moss exclusive → in 8.7 s, healthy at 120 s with 14 GiB; `kill -9` of the daemon mid-exclusive → nothing moved, restart reconverged with zero actions; moss stopped → vLLM woke. A foreign GPU process (another harness' docling) survived every scenario.
- tests: 120, coverage 100 % (744 statements). A sixth invariant — convergence without flapping — found a fourth real bug: the greedy fit summed an elastic that did not fit, starving every one after it; fixed (skip it, unless an active tenant needs it awake). Providers tested on fakes of pynvml and aiodocker, a real in-process aiohttp server and a real flock; their tests found a fifth: invalid JSON from vLLM escaped as JSONDecodeError instead of ServeError.
- packaging: Dockerfile (uv 0.12.15 pinned, locked env, slim runtime, NVML from the host runtime), `examples/compose.yml`, `.github/workflows/image.yml` (GHCR on every `v*` tag, actions pinned by SHA, zizmor clean); README: labels, how it decides, run, engine requirements, settings, limits.
- live as a container of the house stack (`~/.config/compose/arbiter`, `arbiter.service`): `arbiter run hog` through the leading daemon → admitted in 8.7 s, exit 0, no OOM, vLLM awake on exit.
- bootstrap (TODO_arbiter step 1): the house Python stack — uv, ruff, ty, tach, pytest (100 % coverage gate), zensical, prek, gitleaks, zizmor — and e-law 0.5.4 (`[tool.law] catalog = ["eager"]`) in `make check`, `make ci`, prek and CI. No `gates/`.
- the floor from e-arkhetypo common (`infra/logger.py`, `infra/proxy.py` and their tests) materialized by `scripts/common.py` (allow-list, libcst import rewrite) at a pinned `ARKHETYPO_REF`, committed, held by `make common-check` in CI; its e-law exceptions travel with it. `infra/config/infra.py` is e-arbiter's own (`Env` without common's crypto).
- the `arbiter` door: `cli/app.py` builds the cyclopts tree, `arbiter version`; `main.py` the console entry.
- e-law >=0.5.6.
- identity: `assets/logo.svg` from the family wordmark builder (`taxis logo e-arbiter`, the generator that reproduces e-law's byte for byte), README with the e-series header (badges, logo, the eager-series line), `[tool.edamlabs] kind = "service", family = "eager"`.
