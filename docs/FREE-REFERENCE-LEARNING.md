# Free reference-learning pack (fail-closed)

The pack collects a YouTube item's basic public metadata and thumbnail plus English/Hindi caption tracks when available. It does **not** download the video stream. Optional frame sampling accepts only a local video file supplied by the operator together with an authorization basis; never use the Empire own-channel fetcher to pull third-party streams.

## Install / run

```sh
python3 -m pip install yt-dlp
# ffmpeg is needed only for local authorized frame sampling
python3 scripts/reference_learning_pack.py 'https://www.youtube.com/watch?v=VIDEO_ID' --out runtime/reference-study/VIDEO_ID
python3 scripts/reference_learning_pack.py 'https://www.youtube.com/watch?v=VIDEO_ID' --out runtime/reference-study/VIDEO_ID --authorized-local-video /path/to/authorized-copy.mp4 --authorization-basis 'Permission from rights holder for private study'
```

Evidence output: `metadata.json`, any available `caption*.vtt`, an unmodified `thumbnail.*` explicitly marked reference-only, optional individually timestamped JPEG frames, and `evidence.json` with hashes and provenance. Runtime folders are scratch; do not commit large source media. The tool uses no paid service/API.

## Review protocol

A human must inspect the thumbnail and frames, read captions while checking them against the source, and actually watch/listen to any authorized full copy before recording observations in `scripts/reference_video_review.py`. Captions can be missing, auto-generated or inaccurate; they are not proof of performance, timing, emotion, visuals, or full audio. Sampled frames are not full-video review. Learn only general craft principles—opening question, escalation, pacing, composition hierarchy, contrast—and make materially original choices. Never copy dialogue, jokes, characters, staging, artwork, logos, music, or a distinctive composition. This pack does not grant rights, validate originality, complete human review, clear episode gates, or authorize publishing.

## Safety / limitations

Only YouTube watch and youtu.be URLs are accepted. Metadata/caption/thumbnail access depends on yt-dlp and source availability and may fail. Respect platform terms, copyright, privacy and applicable law; obtain permission where needed. Do not bypass access controls, download restricted material, or republish reference assets. The optional local-frame extraction requires an explicit truthful authorization basis and uses ffmpeg locally. `evidence.json` begins `human_review_status: PENDING` and no automatic workflow changes it to complete.

If the extractor is refused by YouTube, the pack keeps the exact refusal in `collection_errors`, takes only title, channel and thumbnail from YouTube's public endpoints, records `transcript_collected: false`, and exits non-zero. It never uses cookies, logins or proxies to get around a refusal.
