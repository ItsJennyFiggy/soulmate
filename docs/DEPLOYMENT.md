# Deployment

Soulmate is designed to run **next to slskd** in the same compose stack, the
same way slskd itself is deployed: one container, env-driven configuration,
a bind-mounted config file, and the shared storage volume.

## Next to slskd (recommended)

Add the service from the repo-root `docker-compose.yml` to your existing
compose file (or run the repo compose standalone with
`SOULMATE_STORAGE_ROOT` pointing at the same storage slskd mounts):

```yaml
  soulmate:
    image: ghcr.io/<owner>/soulmate:latest   # or build: context: <repo path>
    container_name: soulmate
    restart: unless-stopped
    ports:
      - "${SOULMATE_PORT:-8091}:8091"
    env_file: [.env]
    environment:
      - SOULMATE_SLSKD_BASE_URL=http://slskd:5030
      - SOULMATE_SLSKD_COMPLETE_DIR=/data/slskd/complete
      - SOULMATE_STAGING_DIR=/data/soulmate/staging
      - SOULMATE_QUARANTINE_DIR=/data/soulmate/quarantine
      - SOULMATE_LIBRARY_DIR=/data/media/music
      - SOULMATE_RULES_PATH=/app/config/rules.yaml
      - SOULMATE_DRY_RUN=true
    volumes:
      - ./config/rules.yaml:/app/config/rules.yaml:ro
      - soulmate_data:/app/data
      - storage_root:/data            # the same volume slskd uses
```

Create a dedicated slskd API key (readwrite, CIDR-scoped to your docker
networks) in slskd's config and set `SOULMATE_SLSKD_API_KEY` in `.env`.

## Image releases

Tag `v*` on main; the `release-ghcr.yml` workflow pushes
`ghcr.io/<owner>/soulmate:<tag>` and `:latest` to GHCR.

## Environment variables

See `.env.example` — all configuration is env-driven (`SOULMATE_*`), with
behavior policy in the mounted `config/rules.yaml`.

## Safety defaults

`SOULMATE_DRY_RUN=true` by default: plans are computed and previewed, nothing is
written to the library until you flip it. Writes are restricted to the path
allowlist in `rules.yaml`.
