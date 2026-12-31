# REST API v1

**Studio v1.1.0** keeps the v1 request format. Use [the voice guide](VOICES.md) to map a style to integer rate and pitch values. For the current catalog, request `GET /api/v1/voices` with your app key. [The 309-voice CSV](DigitalNet-309-Voices.csv) records the release test.

[OpenAPI schema](openapi.json) · [Hosted documentation](https://voice.digitalnetmyanmar.tech/api) · [Client](client.py)

The local base URL is http://localhost:8080/api/v1. Send a Bearer app key with every API call including file downloads. Use the owner key only to manage credentials. Keys belong to a particular installation. Keep them on your backend.

| Method | Path relative to base | Result |
|---|---|---|
| GET | /voices | Voice IDs mapped to gender |
| POST | /speech | MP3 response with X-Duration-Ms for short requests |
| POST | /jobs | 202 queued job or 200 on idempotent replay |
| GET | /jobs/{id} | Status, parts_done, parts_total, duration_ms and expiry |
| GET | /jobs/{id}/mp3, /jobs/{id}/srt, /jobs/{id}/vtt | One file after completion |
| DELETE | /jobs/{id} | Cancel and remove job and outputs |
| GET, POST | /keys | Owner only. List keys or issue one with a JSON name field |
| DELETE | /keys/{id} | Owner only. Revoke a key and remove its jobs and outputs |

## First call

Set DN_APP_KEY privately using Bash. Never put app or owner keys into source control, mobile binaries or client-side JavaScript.

~~~bash
read -rsp 'App key: ' DN_APP_KEY
export DN_APP_KEY
curl --fail --show-error http://localhost:8080/api/v1/speech \
  -H "Authorization: Bearer $DN_APP_KEY" \
  -H "Content-Type: application/json" \
  -d '{"text":"မင်္ဂလာပါ။","voice":"my-MM-ThihaNeural","rate":100,"pitch":0}' \
  -o welcome.mp3
~~~

The text field is required. Supply an exact voice ID from /voices. Rate is an integer from 50 to 300 and pitch is an integer from -50 to 50. Defaults are Thiha, 100 and 0.

## Long recordings

~~~bash
python3 client.py Myanmar-100k.txt
unset DN_APP_KEY
~~~

This submits the entire test file. Try a short file first. The Python example uses the standard library and saves results in a unique job folder. To use another instance, set DN_BASE to its trusted HTTPS API base including /api/v1. You can resume polling a known job with the same key by passing --job followed by its ID instead of the text file.

- POST /jobs accepts Idempotency-Key up to 128 characters. Reuse the same key and payload to recover an uncertain submission. Reusing it with different input yields 409.
- Expect queued, running, completed or failed. Download before expiry. The server retains results for 24 hours after completion.
- Allow up to 8 MiB per JSON body, 5 unfinished jobs per key and 24 globally. Current per-key limits are 20 POST and 180 other requests per minute. Concurrency and timeouts also apply.
- Check 400 or 415 for invalid input, 401 for credentials, 403 for owner permissions, 404 for missing jobs, 409 for conflicts and 410 for unavailable files. Respect Retry-After on 429 or 503. Switch to jobs if synchronous speech times out.
- Studio requests use a separate public route. Bearer authentication on /api/v1 does not restrict the Studio. Protect the entire site at your proxy if needed.
