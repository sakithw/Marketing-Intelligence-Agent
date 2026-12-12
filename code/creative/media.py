"""Local image/video inspection helpers; ffmpeg and Pillow are optional capabilities."""
from __future__ import annotations
import base64,json,mimetypes,shutil,subprocess,tempfile
from pathlib import Path
class MediaUnavailable(RuntimeError): pass
def encode_image(path,max_side=1600,quality=88):
 p=Path(path)
 if not p.is_file(): raise MediaUnavailable("image file is missing")
 data=p.read_bytes(); resized=False; mime=mimetypes.guess_type(p.name)[0] or "application/octet-stream"
 try:
  from PIL import Image
  import io
  with Image.open(p) as im:
   original=im.size; im.thumbnail((max_side,max_side)); resized=im.size!=original
   out=io.BytesIO(); im.convert("RGB").save(out,format="JPEG",quality=quality,optimize=True); data=out.getvalue(); mime="image/jpeg"
 except ImportError: pass
 except Exception as e: raise MediaUnavailable("image decode failed: "+type(e).__name__) from None
 encoded=base64.b64encode(data).decode("ascii")
 return {"mime_type":mime,"data_base64":encoded,"data_url":"data:"+mime+";base64,"+encoded,"resized":resized}

def probe_video(path,ffprobe="ffprobe",timeout=20):
 p=Path(path)
 if not p.is_file(): raise MediaUnavailable("video file is missing")
 exe=shutil.which(ffprobe)
 if not exe: raise MediaUnavailable("ffprobe is unavailable")
 cmd=[exe,"-v","error","-show_entries","format=duration:stream=codec_type,width,height,avg_frame_rate","-of","json",str(p)]
 try: out=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout,check=True); obj=json.loads(out.stdout)
 except (OSError,subprocess.SubprocessError,ValueError) as e: raise MediaUnavailable("ffprobe failed: "+type(e).__name__) from None
 streams=obj.get("streams",[]); video=next((x for x in streams if x.get("codec_type")=="video"),{})
 return {"duration_seconds":float(obj.get("format",{}).get("duration",0)),"width":video.get("width"),"height":video.get("height"),"frame_rate":video.get("avg_frame_rate"),"has_audio":any(x.get("codec_type")=="audio" for x in streams)}
def select_video_timestamps(duration,segments=(),window=None,max_frames=5):
 lo,hi=(0.0,float(duration)) if window is None else (max(0,float(window[0])),min(float(duration),float(window[1])))
 if hi<=lo: return []
 candidates=[lo,min(hi,lo+(hi-lo)*.5),max(lo,hi-min(.05,(hi-lo)/1000))]
 segs=[x for x in segments if isinstance(x,dict) and _num(x.get("segment_start_ms")) is not None]
 segs.sort(key=lambda x:(_num(x.get("cta_clicks")) or 0,_num(x.get("playbacks_at_start")) or 0),reverse=True)
 for x in segs[:max(0,max_frames-3)]:
  t=(_num(x.get("segment_start_ms"))+_num(x.get("segment_end_ms",x.get("segment_start_ms")) or x.get("segment_start_ms")))/2000
  if lo<=t<=hi: candidates.append(t)
 out=[]
 for t in candidates:
  if lo<=t<=hi and all(abs(t-z)>.15 for z in out): out.append(round(t,3))
 return sorted(out)[:max_frames]
def extract_video_frames(path,timestamps,ffmpeg="ffmpeg",timeout=30):
 p=Path(path); exe=shutil.which(ffmpeg)
 if not p.is_file(): raise MediaUnavailable("video file is missing")
 if not exe: raise MediaUnavailable("ffmpeg is unavailable")
 frames=[]
 with tempfile.TemporaryDirectory(prefix="marketing-agent-frames-") as tmp:
  for i,t in enumerate(timestamps):
   out=Path(tmp)/f"frame-{i}.jpg"; cmd=[exe,"-v","error","-ss",str(float(t)),"-i",str(p),"-frames:v","1","-vf","scale='min(1280,iw)':-2","-q:v","3",str(out)]
   try: subprocess.run(cmd,capture_output=True,timeout=timeout,check=True)
   except (OSError,subprocess.SubprocessError) as e: raise MediaUnavailable("frame extraction failed: "+type(e).__name__) from None
   if not out.is_file(): raise MediaUnavailable("no frame at requested timestamp")
   b64=base64.b64encode(out.read_bytes()).decode("ascii"); frames.append({"timestamp_seconds":float(t),"mime_type":"image/jpeg","data_url":"data:image/jpeg;base64,"+b64})
 return frames
def _num(x):
 try: return float(x) if x is not None else None
 except (TypeError,ValueError): return None
