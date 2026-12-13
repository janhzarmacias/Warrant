# Imagen del Gateway con la política de Warrant dentro (deploy.ps1 la prepara).
ARG BASE
FROM ${BASE}
COPY warrant.yaml /app/config/warrant.yaml
