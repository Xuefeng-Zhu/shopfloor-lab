# Shopfloor Lab demo

Run these from `video/` to install the pinned Remotion dependencies, open Studio or render the demo.

```sh
npm ci --cache /workspace/tools/npm-cache
npm run studio
npm run render
```

Both Studio and render rebuild `src/data.json` from the checked-in experiment records and stage the replay town and live retail console screenshots. The composition uses bundled chapter WAVs and a system monospace font. It reads the WAV durations for chapter boundaries and uses sentence sample offsets for captions.

If the Remotion browser download fails on Linux ARM64, supply the installed headless shell.

```sh
LD_LIBRARY_PATH=/workspace/tools/chromelibs/usr/lib/aarch64-linux-gnu \
  npm run render -- --browser-executable "$(find /workspace/tools/ms-playwright/chromium_headless_shell-* -path '*/chrome-headless-shell-linux-arm64/chrome-headless-shell' -print -quit)"
```

To regenerate the sentence clips, concatenate the chapter WAVs, and record caption timings, run these commands from the repository root with Vertex access. The script requires FFmpeg and `google-genai` in `.venv`. It verifies each sentence clip with Gemini before assembling the chapter WAVs and writes the results to `/workspace/work/shopfloor-video/narration-check.md`.

```sh
python3 scripts/video_data.py
CLOUDSDK_CONFIG=/workspace/tools/gcloud-config-3334 \
GOOGLE_APPLICATION_CREDENTIALS=/workspace/tools/gcloud-config-3334/application_default_credentials.json \
  .venv/bin/python scripts/video_voice.py
```

After rendering, verify the narration and audio/video duration, then regenerate the chapter index and review stills with FFmpeg and ImageMagick.

```sh
CLOUDSDK_CONFIG=/workspace/tools/gcloud-config-3334 \
GOOGLE_APPLICATION_CREDENTIALS=/workspace/tools/gcloud-config-3334/application_default_credentials.json \
  .venv/bin/python scripts/video_voice.py --verify-mp4 docs/demo/shopfloor-demo.mp4
python3 scripts/video_review.py /workspace/work/shopfloor-video/remotion-review/
```
