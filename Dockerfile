FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY services ./services
RUN pip install --no-cache-dir . && useradd --uid 10001 --create-home warrant && mkdir /keys /public && chown warrant /keys /public
COPY policies ./policies
ENV WARRANT_ROOT=/app
USER warrant
