# Deployment and recovery

Start with [local setup](README.md#run-on-a-linux-host). The public package replaces the hosted Docker network with loopback port 8080 and uses local URLs in the API examples, generated links and schema. The production host configuration is intentionally excluded.

## Expose a private or public instance

1. Point your domain at your reverse proxy. Use a dedicated origin at the site root with HTTPS. The studio uses secure browser storage APIs.
2. In voice_api.py, api.html and openapi.json replace http://localhost:8080 with your external HTTPS origin. Check all three before rebuilding. Keep the local container health probe unchanged.
3. For Caddy on the same Linux host, adapt the following block. The application trusts X-Real-IP for studio limits. Replace any client-provided value at the proxy. Configure trusted upstream proxies separately if using a CDN.

~~~caddyfile
voice.example.org {
    reverse_proxy 127.0.0.1:8080 {
        header_up X-Real-IP {remote_host}
    }
}
~~~

4. Restrict access at the proxy if the studio should be private. The browser routes /voices and /speak are public by design. The API allows cross-origin requests with valid credentials. Enforce proxy traffic and body limits appropriate to your deployment.
5. Run docker compose up -d --build and verify /healthz, /api, /api/ and /api/openapi.json. Check an authenticated short recording, then a multi-part job and all three downloads.

## Routine checks

~~~bash
docker compose ps
docker compose logs --tail 80
curl -fsS http://localhost:8080/healthz
df -h .
~~~

The probe checks the queue supervisor, SQLite query, write access and disk headroom. It does not call the speech provider. Docker's restart policy handles container exits. An unhealthy status alone does not restart the service.

- **503 or unhealthy** — check free disk space and permissions on api-data. The process must read owner.sha256 and write the data directory as UID 65534. Do not make credentials world-readable.
- **429** — back off and respect Retry-After. Queue long scripts instead of holding synchronous connections.
- **502 or missing voices** — check outbound connectivity and upstream availability. The voice catalog has fallback Myanmar entries.
- **Missing Resume** — use the same browser tab after at least one part was saved. Browser quotas, private mode or clearing site data may prevent recovery.

## Backups and upgrades

Use one application container per data directory. Running multiple supervisors on the same SQLite queue is unsupported. Drain work before maintenance. Stop the service, back up api-data and owner.sha256 together to protected storage, then restart. Backups may contain submitted text, audio, captions and key digests. Apply retention rules to backup copies too.

Before upgrading record the current revision and image. Preserve deployment-specific URLs and mounts. Rebuild, check health and test downloads. For rollback, stop the service and restore the matching previous image and consistent data snapshot. Restoring an older snapshot can lose recent work or restore revoked key records. Review credentials before reopening access.
