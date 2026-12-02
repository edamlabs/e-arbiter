# e-arbiter: the daemon image. Build stage resolves the locked environment with uv; the runtime stage carries only it.
# NVML comes from the host driver through the NVIDIA container runtime (capability `utility`): no CUDA in the image.
ARG PYTHON=3.14
FROM ghcr.io/astral-sh/uv:0.12.15 AS uv

FROM python:${PYTHON}-slim-bookworm AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
ARG VERSION=0.0.0
RUN UV_DYNAMIC_VERSIONING_BYPASS=${VERSION} uv sync --locked --no-dev --no-editable

FROM python:${PYTHON}-slim-bookworm
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH APP_ENV=prod ARBITER_STATE=/var/lib/e-arbiter
ENTRYPOINT ["arbiter"]
CMD ["serve"]
