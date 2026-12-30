FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never PATH=/opt/venv/bin:$PATH
COPY pyproject.toml uv.lock /opt/app/
RUN uv sync --frozen --no-cache --project /opt/app && useradd --create-home --uid 1000 jupyter
USER jupyter
WORKDIR /work
CMD ["jupyter", "lab", "--ip=0.0.0.0", "--no-browser"]
