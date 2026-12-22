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

## CH2 primary reference: Hard Toonz (read 2026-12-22)

Owner: "Reference Hard Toonz se seekho, Not Your Type sirf related hai." The workflow's default source is therefore an official Hard Toonz video.

| Official video | Length | What was read |
| --- | --- | --- |
| [Scary Indian High School EP 03](https://www.youtube.com/watch?v=5mmWjrhfQ14) | 10:26 | full captions |
| [Career Options in India vs Indian Parents](https://www.youtube.com/watch?v=vVgtZC5vHa8) | 10:25 | full captions |
| [Indian Middle Class Family](https://www.youtube.com/watch?v=-H2MAsPk2LQ) | 11:50 | full captions |
| [Scary Indian High School EP 01](https://www.youtube.com/watch?v=g5XHXSOmONk) | 13:16 | metadata and replay graph only; no captions returned |

Captions were read through a web page reader, not collected by the workflow, and are not stored here. **Not studied:** picture, thumbnail, acting, camera, voice delivery and exact timing. The lessons below cover writing only.

### Writing lessons for original Toonbaazi stories

1. **Start inside a problem.** All three open mid-situation, with no introduction. Two of them greet the audience only after the first joke has landed.
2. **Small stakes, treated as huge.** An ordinary home or school problem is handled with the seriousness of a crime or a disaster.
3. **One narrator who is also the victim.** He explains calmly while the scene around him contradicts him; he is never the hero.
4. **One clear want per character.** Each parent, teacher or friend repeats one fixed obsession, so the reaction is anticipated and then twisted.
5. **Reality first, then exaggeration.** A beat begins with something viewers recognise, grows by one step at a time, and cuts at its peak.
6. **Plant early, pay off late.** A throwaway object or line returns later as a consequence, and the ending reuses an earlier running joke.
7. **Give the second half an engine.** The school episode moves from loose incidents to one mystery; the family episode builds to one quarrel. Loose sketches alone do not carry a full video.
8. **Let a scene breathe.** Music and quiet moments sit between dense dialogue passages.
9. **Build a returning world.** Numbered episodes reuse the same place and cast, but each has its own problem.

On EP 01, YouTube marks 5:42-5:58 as most replayed. That says where viewers returned, not why.

### Use it on a Toonbaazi script (5:30 minutes)

- First line: is a problem already happening?
- Can each character's want be said in five words?
- Is there a plant in the first two minutes that pays off in the last one?
- From the midpoint on, is there one question the viewer wants answered?
- Is every joke, name, setting detail and line our own?

**Do not take:** their characters, lines, jokes, catchphrases, songs, school or family set pieces, or look. Also leave out toilet humour, jokes about beating children, and trading or betting-style promotions.
