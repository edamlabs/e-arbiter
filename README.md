# e-arbiter

GPU memory arbiter for Docker Compose. N services share NVIDIA GPUs; each declares its share with labels, and the
arbiter keeps the sum inside the card — Kubernetes-style requests, on one host, without Kubernetes.

Elastic LLM engines (vLLM or SGLang on [kvcached](https://github.com/ovg-project/kvcached)) take whatever is free and
yield it back in under a second; engines that cannot shrink sleep or stop; services that need the whole card get it
in turn.

> Status: under construction. The contract below is the target.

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

## Limits

- NVIDIA only (NVML). Docker (or Podman's Docker API).
- Cooperative: only elastic engines shrink. A plain CUDA process cannot be preempted; its declared request protects it.
- Not a request router: it moves memory, not traffic.

## License

MIT
