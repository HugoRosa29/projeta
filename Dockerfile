# Imagem única da esteira DevOps da Terracap (docs/guides/deploy.md): interface e API juntas.
# O nginx escuta na porta 80, serve a interface e repassa /api e /health ao uvicorn, que fica
# em 127.0.0.1:8000 dentro do mesmo contêiner. Desenvolvimento local segue pelo docker-compose.yml.
#
# O pipeline grava o .env de cada ambiente na raiz do projeto (.env.develop, .env.homol,
# .env.devatual, .env.prod) e passa --build-arg AMBIENTE. Build local:
#   docker build --build-arg AMBIENTE=develop -t projeta .   (com um .env.develop na raiz)

FROM node:22-alpine AS front
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ARG AMBIENTE
RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx supervisor \
    && rm -rf /var/lib/apt/lists/* /etc/nginx/sites-enabled/default /etc/nginx/conf.d/default.conf \
    && useradd --system --uid 10001 projeta
WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/src ./src
RUN pip install --no-cache-dir .
# O pacote instalado fica em site-packages, longe de backend/migrations: o caminho vem do ambiente.
COPY backend/migrations ./migrations
ENV MIGRATIONS_DIR=/app/migrations
COPY --from=front /app/dist /usr/share/nginx/html
COPY .ci/nginx.conf /etc/nginx/conf.d/projeta.conf
COPY .ci/supervisord.conf /etc/supervisord.conf
# A API lê o .env do diretório de trabalho. Mudar uma variável pede build novo.
COPY .env.${AMBIENTE} /app/.env
RUN chown projeta /app/.env && chmod 600 /app/.env
EXPOSE 80
# As migrações do banco rodam na partida da API (lifespan).
CMD ["supervisord", "-c", "/etc/supervisord.conf"]
