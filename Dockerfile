FROM python:3.15-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/bin/uv
WORKDIR /shop
COPY pyproject.toml uv.lock ./
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
FROM build AS testing
RUN uv sync --frozen --no-install-project
COPY app app
COPY demo demo
COPY migrations migrations
COPY alembic.ini .
COPY scripts scripts
COPY tests tests
ENV PATH="/shop/.venv/bin:$PATH"
CMD ["python","-m","pytest","--cov=app"]
FROM python:3.15-slim AS runtime
ENV PATH="/shop/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /shop
RUN useradd -u 10001 -m shop && mkdir uploads && chown shop uploads
COPY --from=build /shop/.venv .venv
COPY LICENSE .
COPY app app
COPY migrations migrations
COPY alembic.ini .
COPY demo demo
USER shop
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--no-access-log"]
