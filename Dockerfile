FROM node:26.13.1-slim@sha256:abe7e5a82b61a8ef67b315b85497c9e65173387ccf2f4a029248184b8e020be5 AS assets
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY assets ./assets
COPY tools/build-assets.mjs ./tools/build-assets.mjs
RUN npm run check

FROM python:3.14.10-slim@sha256:22eafb370920ad8b429e0aec3fff433e0669968519f5d60469d83729c138b28b AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home --uid 1000 planner && chown planner:planner /app
COPY --chown=planner:planner . .
COPY --from=assets --chown=planner:planner /build/static/build ./static/build
USER planner
EXPOSE 8000
CMD ["python", "web/manage.py", "runserver", "0.0.0.0:8000"]

FROM runtime AS development
USER root
COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt
USER planner
