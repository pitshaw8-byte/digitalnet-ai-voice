# Voice library · v1.2.0

[Open Studio](https://voice.digitalnetmyanmar.tech/) · [မြန်မာလမ်းညွှန်](GUIDE.my.md) · [Voice IDs and results](DigitalNet-309-Voices.csv)

## Find a voice

1. Studio opens with **Burmese (Myanmar)** selected. Choose **Thiha** or **Nilar**, or use **Language** to change the language and region. **Reset** restores Burmese and Thiha.
2. Search and gender filters apply within the selected language. Choose **All languages** or click **Show all** to search globally by name, language, region or locale code. Try **နီလာ**, **Andrew**, **Thai** or **en-GB**. Check the selected name next to **Preview**.
3. Preview plays a sample in the selected language when the editor is empty. With a script, it reads the beginning of your text. Switching voices stops the previous preview. Choose a voice suitable for your text. The app does not translate it.
4. Choose a style or adjust speed and pitch manually. Generate the recording and download MP3, SRT and VTT. History stores the voice and numeric settings.

## Country and region flags

The number beside each locale is its voice count. The flag follows the region in the locale code. For example, English in the United States and English in the United Kingdom have separate flags. Both Inuktitut scripts use Canada, and the Liaoning and Shaanxi variants use China. **All languages** and unknown regions use a globe.

The picker uses native HTML selection and keyboard controls. Browsers supporting CSS `appearance: base-select` can display flags in each row. Other browsers may show text inside the open menu. The selected field has a separate icon. All graphics load from an embedded WebP image in `index.html`. Flags come from [flag-icons 7.3.2](https://github.com/lipis/flag-icons/tree/v7.3.2) with the MIT notice included in the page.

We checked all 142 locale selections in Microsoft Edge against the catalog. Each flag matched its region and each filtered voice count matched the CSV. The globe restored all 309 voices. The screenshots show a 1440 px light layout and a 375 px dark layout. This check covers the picker. The audio results below come from the earlier synthesis tests.

## Reproduce the styles with the API

Styles adjust speed and pitch for the selected speaker. Thiha and Nilar each have seven settings. [Listen to all 14 examples](https://github.com/pitshaw8-byte/digitalnet-ai-voice/releases/download/v1.1.0/DigitalNet-Myanmar-Voice-Styles.zip). The archive includes the shared sample text and a CSV with file hashes.

| Studio preset | Rate (%) | Pitch (Hz) |
|---|---:|---:|
| Natural | 100 | 0 |
| Narration | 90 | -6 |
| News | 110 | -3 |
| Bright | 115 | +10 |
| Deep | 95 | -18 |
| Soft | 85 | +6 |
| Slow reading | 75 | 0 |

Send this JSON to `POST /api/v1/speech` for an MP3 or `POST /api/v1/jobs` for a queued recording with captions. See [authentication and polling](API.md).

~~~json
{
  "text": "မင်္ဂလာပါ။ ဒီဂျစ်တယ်နက်မှ ကြိုဆိုပါတယ်။",
  "voice": "my-MM-NilarNeural",
  "rate": 90,
  "pitch": -6
}
~~~

## Test coverage and availability

The [release snapshot](DigitalNet-309-Voices.csv) contains 309 distinct IDs across 75 primary language codes. The provider labeled 155 female and 154 male. Tests requested short clips using the speech client and app endpoints. The initial sweep returned MP3 data for 302 IDs. Four more succeeded after retrying the same text. Three required different sample text during retesting. Each row records the successful sample size and test path. These checks verify audio output, not pronunciation or continuous availability.

The catalog can change. Use the live endpoint for new integrations. When a request fails, retry or choose a suggested speaker in the same locale if one is available. Studio offers the switch explicitly so a recording does not silently change speakers.

## Upgrade from v1.0.1 or v1.1.0

Keep your current Compose project, mounts, owner digest and environment settings. Finish active work and back up data as described in [deployment notes](DEPLOYMENT.md). For an unmodified checkout on main, run the following from the project directory.

~~~bash
git pull --ff-only origin main
docker compose up -d --build --wait
curl -fsS http://localhost:8080/healthz
~~~

Refresh Studio and check the voice count. The server caches the last successful catalog in `/data/voice-catalog.json` for reuse across restarts. It checks for updates after six hours. If the service is unreachable on first startup, the two built-in Burmese entries remain visible. Use **Retry loading** after connectivity returns. Synthesis always requires network access.
