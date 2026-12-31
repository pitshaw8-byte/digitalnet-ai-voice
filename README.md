# DigitalNet AI Voice

[Voice Studio](https://voice.digitalnetmyanmar.tech/) · [API documentation](https://voice.digitalnetmyanmar.tech/api) · [OpenAPI](openapi.json) · [မြန်မာလမ်းညွှန်](GUIDE.my.md) · [Test report](TEST-REPORT.my.txt)

Turn a UTF-8 script into an MP3 recording with SRT and WebVTT captions. Search for a voice, listen to a sample and choose **Generate Audio**. Long scripts can resume after a refresh.

**[v1.2.0 · Language flags and Burmese defaults](https://github.com/pitshaw8-byte/digitalnet-ai-voice/releases/tag/v1.2.0)** adds 110 country and region flags to the language picker. Studio opens with Thiha and Nilar. Select a region to narrow your search or use the globe to browse [309 voices across 75 languages and 142 locales](DigitalNet-309-Voices.csv).

<img src="docs/language-1440.png" alt="English language picker with Myanmar selected in light mode" width="325"> <img src="docs/language-375.png" alt="Burmese language picker in dark mode at mobile width" width="270">

[Read the voice guide and browser notes](VOICES.md) · [Compare 14 Burmese style samples from v1.1.0](https://github.com/pitshaw8-byte/digitalnet-ai-voice/releases/download/v1.1.0/DigitalNet-Myanmar-Voice-Styles.zip)

> **Privacy** — The third-party edge-tts client sends text to Microsoft's online speech service. Self-hosting runs the studio and queue locally. Synthesis still requires internet access. Review applicable service terms before processing sensitive material.

## Start here

| Goal | First step |
|---|---|
| Generate a recording now | [Open the hosted studio](https://voice.digitalnetmyanmar.tech/) and choose Open TXT |
| Read the Burmese guide | [မြန်မာဘာသာဖြင့် အသုံးပြုနည်း](GUIDE.my.md) |
| Run your own instance | [Install with Docker Compose](#run-on-a-linux-host) |
| Connect a backend | [Read the REST guide](API.md) and try [client.py](client.py) |
| Test a large export | [Download the practice script](Myanmar-100k.txt) and follow the [verification steps](#100000-character-burmese-test) |

## Features

- Studio opens with Burmese selected and shows Thiha and Nilar. Choose another language and region to browse its voices. Choose **All languages** or **Show all** to search the entire library. **Reset** returns to Burmese and Thiha. With an empty editor, Preview plays a sample for the selected language.
- Natural, Narration, News, Bright, Deep, Soft and Slow reading are speed and pitch presets. They use the selected speaker. To reproduce the sound via the API, send that voice ID and the displayed rate and pitch. For example, Narration uses rate 90 and pitch -6.
- The voice list comes from the upstream service. The server stores the last successful catalog in the data directory for restarts. The list and language support can change. Audio generation still needs internet access.
- Sky-blue interface in English and Burmese, theme switcher, voice previews and local History for up to 50 results.
- Long scripts split at punctuation into chunks of up to 900 JavaScript code units. The studio retries temporary failures. Actual capacity depends on memory, storage and the upstream service.
- Refresh the same tab and press **Resume** to continue after a saved part. Download finished results before clearing site data.
- Click **API** beside **History** to open documentation in a new tab. Expand **Connect your app** or open the OpenAPI schema separately.
- Queue jobs from a backend, check progress, cancel requests and download results using an app key.

## Run on a Linux host

Use rootful Docker with Compose v2, Bash, OpenSSL and curl. The service runs as UID 65534. Reserve at least 2 GiB of free disk space plus room for jobs.

~~~bash
git clone https://github.com/pitshaw8-byte/digitalnet-ai-voice.git
cd digitalnet-ai-voice
sudo install -d -m 700 -o 65534 -g 65534 api-data
~~~

Run this once in a private terminal. Save the printed key in your password manager. The application reads only its SHA-256 digest. Keep the same digest on upgrades.

~~~bash
(
  set -eu
  umask 077
  test ! -e owner.sha256
  owner=$(openssl rand -hex 32)
  printf '%s' "$owner" | sha256sum | cut -d ' ' -f1 > owner.sha256
  sudo chown 65534:65534 owner.sha256
  sudo chmod 400 owner.sha256
  echo "Save this owner key now: $owner"
)
docker compose config -q
docker compose up -d --build --wait
curl -fsS --retry 10 --retry-connrefused http://localhost:8080/healthz
~~~

Open [local Studio](http://localhost:8080/) or [local API](http://localhost:8080/api). In **Owner · App key management**, enter your owner key, give the app a name and choose **Create key**. Save the new app key immediately. Use a separate key for each integration.

See [deployment notes](DEPLOYMENT.md) for DN_ORIGIN, existing project names, the optional subnet override and the [end-to-end test](smoke_test.py). Run the test only on a disposable local installation.

## Connect an application

[REST endpoints, authentication and Python example](API.md) · [Deployment and maintenance](DEPLOYMENT.md)

## How recovery works

| Layer | Saved state | Recovery |
|---|---|---|
| Studio | Script, settings, completed audio and captions in IndexedDB with a tab ID in sessionStorage | Refresh the same tab and press Resume. An in-flight part may run again. |
| API jobs | SQLite job rows, caption counts, file offsets and duration | The worker flushes output before committing progress. After restart it truncates uncommitted output and resumes at the saved part. |
| Downloads | MP3, SRT and VTT per job | Authenticated downloads expire 24 hours after completion or earlier on deletion. |

Browser and API jobs are separate. Closing the tab can lose access to the draft. Stale browser drafts are checked for removal on future page loads after 24 hours. Use the jobs API for unattended work.

## 100,000-character Burmese test

The hosted studio processed [329 generated practice records](Myanmar-100k.txt) with Thiha at 1× and 0 Hz. After a mid-run refresh it restored 64 parts and started part 65. All 126 parts completed in about 19 minutes including the interruption.

| Measurement | Observed result |
|---|---|
| Input | 109,928 Unicode code points, 100,110 excluding whitespace |
| MP3 | 01:50:25.080 · mono · 24 kHz · 48 kbps · 276,045 frames |
| Recovery boundary | 00:56:14.496 between cues 1,186 and 1,187 |
| Captions | 2,310 identical SRT and VTT cues, zero overlaps, normalized text matched |
| Last cue vs audio end | 0 ms difference |
| Estimated absolute onset offset | 76 ms median, 143 ms at the 95th percentile, 183 ms maximum |

[Part audit](Myanmar-100k-audit.csv) · [Per-cue estimates](Myanmar-100k-timing.csv) · [Method and limitations](TEST-REPORT.my.txt)

Estimates use acoustic phrase matching. Two ambiguous cues were checked with independent recordings of their full sentences. This does not establish pronunciation accuracy or guarantee results for other voices.

To reproduce the structural checks, download your three exports and give them the same stem as the source text file. With FFmpeg and Python 3.10+ installed, run the following.

~~~bash
python3 verify.py Myanmar-100k
~~~

The [verifier](verify.py) decodes the studio's raw constant-bitrate Burmese MP3, checks frame headers, compares subtitle text and timestamps and checks the final duration. Acoustic matching is a separate analysis.

## Stack

Python 3.13, aiohttp, edge-tts, SQLite, HTML, CSS and JavaScript. The Dockerfile pins Python dependencies. This distribution defaults to localhost. The hosted service uses a reverse proxy. No live credentials, private jobs or user recordings are included. This independent project depends on upstream voices and audio formats that can change.
