<p align="center">
  <a href="https://github.com/edamlabs/e-arbiter/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/edamlabs/e-arbiter/ci.yml?label=test" alt="CI"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.14-166b7e" alt="Python"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/edamlabs/e-arbiter?color=166b7e" alt="License"></a>
</p>

<p align="center">
  <img src="assets/logo.svg" alt="e-arbiter" height="110" />
</p>

**One GPU, many services, no OOM.** e-arbiter is a GPU memory arbiter for Docker Compose. N services share NVIDIA
GPUs; each declares its share with labels, and the arbiter keeps the sum inside the card — Kubernetes-style requests,
on one host, without Kubernetes.

Part of the **EDamLabs eager series**: EDamLabs' own e- products ([EDamLabs families](https://github.com/edamlabs/e-workbench#identity)).

Elastic LLM engines (vLLM or SGLang on [kvcached](https://github.com/ovg-project/kvcached)) take whatever is free and
yield it back in under a second; engines that cannot shrink sleep or stop; services that need the whole card get it
in turn.

## The contract

```yaml
services:
  vllm:
    labels:
      arbiter.class: elastic        # takes what is free, yields on demand
      arbiter.elastic: kvcached     # kvcached | sleep | stop
  docling:
    labels:
      arbiter.class: burst          # reserved while its container runs
      arbiter.request: 3G
  embed:
    labels:
      arbiter.class: resident       # measured, never moved
  transcribe:
    labels:
      arbiter.class: exclusive      # the whole card, in turn
      arbiter.request: 14G
```

| Class | Memory | What the arbiter does |
|---|---|---|
| `elastic` | what is left | sets its KV limit, never under one request's floor; sleeps it when even the floor does not fit |
| `resident` | measured | counts it as fixed |
| `burst` | `arbiter.request`, while running | reserves it, taken from the elastic ones |
| `exclusive` | the card | sleeps every elastic, admits it, wakes them when it leaves |

Labels, all under the prefix (`ARBITER_PREFIX`, default `arbiter.`):

| Label | For | Meaning |
|---|---|---|
| `class` | all | `elastic`, `resident`, `burst` or `exclusive` |
| `request` | elastic, burst, exclusive | bytes (`19GiB`): an elastic's minimum awake footprint (weights + one request's KV), a burst's or exclusive's reservation |
| `priority` | elastic, burst, exclusive | higher keeps memory longer, is admitted first; a burst sleeps only elastics below it |
| `gpu` | all | the device index (default `0`) |
| `elastic` | elastic | how it yields: `kvcached` (KV limit, then sleep), `sleep`, or `stop` |
| `url` | elastic | the engine's base URL, for its sleep endpoints |
| `kv` | elastic + kvcached | the engine's `KVCACHED_IPC_NAME` |
| `needs` | any | services it calls while it runs (`vllm,embed`): never put to sleep under it |

## How it decides

Every pass rebuilds the world — GPU memory from NVML, each GPU process mapped to its container through its cgroup,
each engine's sleep state and KV pool asked of the engine — and a pure arbiter decides, device by device:

- residents are measured; bursts and exclusives reserve `max(request, measured)` while they run; memory no tenant
  holds (other processes, the driver, a desktop) is never given away; a margin stays free;
- what is left goes to the elastic tenants by priority: each needs its `request` awake, a kvcached one's KV limit is
  its floor plus its share of the surplus, and one that does not fit sleeps;
- a burst asked for (`arbiter run`, or Sablier through the gate) may shrink the elastics' KV, but never puts to sleep
  one of its priority or higher: it waits instead — give it a higher `priority` to let it sleep them; an exclusive
  takes the card, every elastic asleep first, so it never races them for memory;
- a tenant another running tenant `needs` is never put to sleep: the decision is held, and reported.

Its invariants are property-tested (hypothesis): no KV limit under a tenant's floor, an exclusive starts alone, a
needed tenant never sleeps, awake elastics fit their card, and the world converges without flapping.

## Run

```bash
docker compose -f examples/compose.yml up -d arbiter     # the daemon: one writer per host
docker exec e-arbiter arbiter status                     # what it sees, and what it would do
docker exec e-arbiter arbiter run transcribe             # admit a burst or an exclusive tenant
```

An elastic vLLM needs its sleep endpoints on, and loopback only — they answer without a key:
`VLLM_SERVER_DEV_MODE=1`, `--enable-sleep-mode`, the port published on `127.0.0.1`. For KV limits it runs on
[kvcached](https://github.com/ovg-project/kvcached) (`ENABLE_KVCACHED=true`, `KVCACHED_AUTOPATCH=1`,
`KVCACHED_IPC_NAME`); the arbiter caps the pool through `docker exec` in the engine's own container, so it carries
neither kvcached nor torch. Never sleep level 2 on quantized weights: it corrupts them on reload.

| Setting | Default | |
|---|---|---|
| `ARBITER_MARGIN` | `512MiB` | free on every card beside what tenants declare |
| `ARBITER_TICK` | `2` | seconds between passes (container events wake it sooner) |
| `ARBITER_TOLERANCE` | `128MiB` | a KV limit change below this is not republished |
| `ARBITER_ADMIT_TIMEOUT` | `900` | seconds an `arbiter run` waits, and an ask lives |
| `ARBITER_STATE` | `/var/lib/e-arbiter` (image) | the lead's lock, the asks, and `state.json` |
| `ARBITER_GATE` | none | the Unix socket the daemon serves the Docker API on, for Sablier |
| `DOCKER_SOCKET` | `/var/run/docker.sock` | the Docker Engine the gate forwards to |
| `SABLIER_URL` | none | Sablier's base URL (`http://sablier:10000`): each session's expiry in `state.json` |
| `VLLM_TIMEOUT` | `120` | seconds for one sleep or wake |

## On demand, with Sablier

A service nobody calls should hold no memory. [Sablier](https://github.com/sablierapp/sablier) stops it when its
session expires and starts it on the next request, each request renewing the session; the arbiter makes room first.
Sablier talks to Docker through the arbiter's gate (`DOCKER_HOST=unix://<ARBITER_GATE>`): the start of a `burst` or
`exclusive` tenant returns only once the arbiter has shrunk or slept what is in its way and started it; every other
call passes through untouched. When the session expires, Sablier stops the tenant and the next pass gives its memory
back to the elastic engines.

```yaml
  embed-tei:
    labels:
      arbiter.class: burst
      arbiter.request: 2GiB
      sablier.enable: "true"
      sablier.group: embed
```

## Watch it

Every pass is published to `<ARBITER_STATE>/state.json` (devices, tenants, their sessions, the plan and the last
actions), replaced atomically and readable by every user. [e-procs](https://github.com/edamlabs/e-procs) shows it live
in its `arbiter` view, with start (through the arbiter), stop, restart and logs on a key.

## Limits

- NVIDIA only (NVML). Docker (or Podman's Docker API).
- Cooperative: only elastic engines shrink. A plain CUDA process cannot be preempted; its declared request protects it.
- A service that loads its models lazily and stays up (an always-on document converter) is no burst: its reservation
  would hold the elastics asleep for as long as it runs. Admit it per job with `arbiter run`, or leave it a resident.
- Not a request router: it moves memory, not traffic.

## License

MIT
