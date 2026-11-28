# Shopfloor Lab demo source

[Watch the published demo on YouTube](https://youtu.be/HmjLU9zRpmc) · [YouTube chapter links](../docs/demo/chapters.txt)

## Regenerate the demo

Install Node.js, npm, FFmpeg and FFprobe. Set up the [Shopfloor Python
environment](../docs/SETUP.md). Narration generation uses Vertex AI
Application Default Credentials and `GOOGLE_CLOUD_PROJECT` for a project
with access to the TTS and transcription models in [the voice script](../scripts/video_voice.py).

From the repository root, with the Python environment active:

```bash
python scripts/video_data.py
python scripts/video_voice.py
npm --prefix video ci
npm --prefix video run render
```

The voice script verifies sentence clips, writes chapter WAVs to
`video/public/audio/`, and updates the caption timings in
`video/src/narration.json`. Remotion stages the screenshots and reads the
chapter lengths from the WAVs. The render lands at
`video/out/shopfloor-demo.mp4`. New narration can change chapter timings.
Use `npm --prefix video run studio` to preview the composition after
generating narration.

With ImageMagick installed, run the following from the repo root to verify
the local render and produce review stills and its local chapter index:

```bash
python scripts/video_voice.py --verify-mp4 video/out/shopfloor-demo.mp4
python scripts/video_review.py video/out/review
```
