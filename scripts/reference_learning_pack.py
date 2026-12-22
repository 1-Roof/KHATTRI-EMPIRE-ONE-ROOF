#!/usr/bin/env python3
"""Free, bounded reference-learning pack: public metadata/captions/thumb + authorized local frames.

Does not download third-party video streams. Frames are extracted only from a local
copy supplied with a documented authorization basis. No output is a license to reuse.
"""
from __future__ import annotations
import argparse, hashlib, json, re, shutil, subprocess, sys, urllib.request
from pathlib import Path
from urllib.parse import quote, urlparse, parse_qs

ID_RE = re.compile(r"[A-Za-z0-9_-]{11}\Z")
MAX_CAPTION_BYTES = 8_000_000
MAX_IMAGE_BYTES = 12_000_000

def video_id(url: str) -> str:
    u=urlparse(url)
    vid=parse_qs(u.query).get('v',[''])[0] if u.hostname in ('youtube.com','www.youtube.com','m.youtube.com') else (u.path.strip('/').split('/')[-1] if u.hostname=='youtu.be' else '')
    if not ID_RE.fullmatch(vid): raise ValueError('unsupported_or_invalid_youtube_url')
    return vid

def run(cmd, timeout=60):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True)

def reason(error) -> str:
    """One bounded printable line; the tool's own last stderr line when there is one."""
    text=(getattr(error,'stderr',None) or str(error) or type(error).__name__).strip().splitlines()
    return re.sub(r'[^ -~]','?',text[-1] if text else type(error).__name__)[:300]

def http_get(url: str, limit: int) -> bytes:
    with urllib.request.urlopen(url,timeout=30) as r:
        data=r.read(limit+1)
    if len(data)>limit: raise ValueError('response_too_large')
    return data

def public_fallback(vid: str, out: Path) -> dict:
    """Title/channel from YouTube's public oEmbed API plus its public thumbnail. Never captions."""
    watch=f'https://www.youtube.com/watch?v={vid}'
    o=json.loads(http_get('https://www.youtube.com/oembed?format=json&url='+quote(watch,safe=''),200_000))
    thumb=f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg'
    image=http_get(thumb,MAX_IMAGE_BYTES)
    if not image.startswith(b'\xff\xd8'): raise ValueError('thumbnail_is_not_a_jpeg')
    (out/'thumbnail.jpg').write_bytes(image)
    return {'id':vid,'title':o.get('title'),'channel':o.get('author_name'),'webpage_url':watch,'thumbnail':thumb}

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def make_pack(url: str, out: Path, local_video: Path|None=None, authority: str='') -> dict:
    vid=video_id(url); ytdlp=shutil.which('yt-dlp'); ffmpeg=shutil.which('ffmpeg')
    if not ytdlp: raise ValueError('yt_dlp_not_installed')
    out.mkdir(parents=True,exist_ok=True)
    # Metadata only; never request a video format or video stream.
    errors={}; source='yt-dlp'
    try:
        info=json.loads(run([ytdlp,'--skip-download','--no-playlist','--dump-single-json','--no-warnings',url],90).stdout)
    except (subprocess.SubprocessError,json.JSONDecodeError) as e:
        # Do not work around the refusal: keep its reason, use only public endpoints.
        errors['extractor']=reason(e); source='youtube-oembed-and-public-thumbnail'
        info=public_fallback(vid,out)
    metadata={k:info.get(k) for k in ('id','title','channel','uploader','upload_date','duration','description','webpage_url','thumbnail')}
    (out/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n')
    # Thumbnail is a public-facing reference; record source URL/hash, do not reuse in deliverables.
    thumb=info.get('thumbnail')
    if thumb and source=='yt-dlp':
        run([ytdlp,'--skip-download','--write-thumbnail','--no-playlist','--no-warnings','-o',str(out/'thumbnail.%(ext)s'),url],90)
        thumbs=[p for p in out.glob('thumbnail.*') if p.is_file()]
        if thumbs and thumbs[0].stat().st_size>MAX_IMAGE_BYTES: thumbs[0].unlink()
    # Request captions only. No auto-translation; preserve original language/subtitle labels.
    # One language may fail while the other is written, so trust files, not the exit code.
    if source=='yt-dlp':
        try: run([ytdlp,'--skip-download','--write-subs','--write-auto-subs','--sub-langs','en,hi','--sub-format','vtt/best','--no-playlist','--no-warnings','-o',str(out/'caption.%(ext)s'),url],90)
        except subprocess.SubprocessError as e: errors['captions']=reason(e)
    captions=[]
    for p in sorted(out.glob('caption*.vtt')):
        if p.stat().st_size<=MAX_CAPTION_BYTES:
            captions.append({'file':p.name,'bytes':p.stat().st_size,'sha256':sha(p)})
        else: p.unlink()
    frames=[]
    if local_video is not None:
        if not authority.strip(): raise ValueError('local_video_authorization_basis_required')
        if not ffmpeg: raise ValueError('ffmpeg_not_installed')
        if not local_video.is_file(): raise ValueError('local_video_missing')
        # Small contact-independent individual frames sampled at 10%, 30%, 50%, 70%, 90%.
        duration=float(info.get('duration') or 0)
        if duration<=0: raise ValueError('duration_unavailable_for_sampling')
        frame_dir=out/'frames'; frame_dir.mkdir(exist_ok=True)
        for pct in (10,30,50,70,90):
            t=duration*pct/100; dest=frame_dir/f'frame-{pct:02d}pct.jpg'
            run([ffmpeg,'-nostdin','-v','error','-ss',f'{t:.3f}','-i',str(local_video),'-frames:v','1','-vf','scale=960:-2','-q:v','4','-y',str(dest)],30)
            if dest.exists() and dest.stat().st_size<=MAX_IMAGE_BYTES: frames.append({'file':str(dest.relative_to(out)),'timestamp_seconds':round(t,3),'sha256':sha(dest)})
            elif dest.exists(): dest.unlink()
    report={'schema':'REFERENCE_LEARNING_PACK_V1','source_url':url,'video_id':vid,'metadata_file':'metadata.json','metadata_source':source,'collection_errors':errors,'transcript_collected':bool(captions),'captions':captions,'thumbnail_file':next((p.name for p in out.glob('thumbnail.*') if p.is_file()),None),'thumbnail_is_reference_only':True,'frames':frames,'frame_source_sha256':sha(local_video) if frames else None,'frame_authorization_basis':authority if frames else None,'media_stream_downloaded':False,'paid_tools_used':False,'rights_boundary':'Study only high-level craft (hook, pacing, visual hierarchy, contrast, edit rhythm). Do not reuse wording, jokes, characters, compositions, artwork, music, branding or distinctive expression. Human must inspect/hear source; this pack does not claim viewing, listening, originality, rights clearance, or publication approval.','human_review_status':'PENDING'}
    (out/'evidence.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    return report

def report_lines(out: Path) -> list[str]:
    """GitHub annotations stating only what exists on disk, with hashes."""
    path=out/'evidence.json'
    if not path.is_file(): return ['::error title=Reference evidence::No evidence.json was produced.']
    e=json.loads(path.read_text()); lines=[]
    thumb=e.get('thumbnail_file')
    if thumb and (out/thumb).is_file(): lines.append(f"::notice title=Thumbnail::{thumb} bytes={(out/thumb).stat().st_size} sha256={sha(out/thumb)}")
    else: lines.append('::error title=Thumbnail::NOT collected')
    for c in e['captions']: lines.append(f"::notice title=Transcript::{c['file']} bytes={c['bytes']} sha256={sha(out/c['file'])}")
    if not e['captions']: lines.append('::error title=Transcript::NOT collected')
    for k,v in e['collection_errors'].items(): lines.append(f"::warning title=Refused by source ({k})::{v.replace('%','%25')}")
    return lines

def main():
    if len(sys.argv)==3 and sys.argv[1]=='--report':
        print('\n'.join(report_lines(Path(sys.argv[2])))); return 0
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('url'); p.add_argument('--out',type=Path,required=True); p.add_argument('--authorized-local-video',type=Path); p.add_argument('--authorization-basis',default=''); a=p.parse_args()
    try:
        r=make_pack(a.url,a.out,a.authorized_local_video,a.authorization_basis); print(json.dumps({'status':'PACK_CREATED_PENDING_HUMAN_REVIEW' if r['captions'] and r['thumbnail_file'] else 'PARTIAL_EVIDENCE','captions':len(r['captions']),'frames':len(r['frames']),'out':str(a.out)}))
    except (ValueError,OSError,subprocess.SubprocessError,json.JSONDecodeError) as e: print(f'blocked: {reason(e)}',file=sys.stderr); return 2
    return 0 if r['captions'] and r['thumbnail_file'] else 3
if __name__=='__main__': raise SystemExit(main())
