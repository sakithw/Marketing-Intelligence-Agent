"""Local image/video inspection helpers; ffmpeg and Pillow are optional capabilities."""
from __future__ import annotations
import base64,json,mimetypes,os,re,shutil,subprocess,tempfile,sys
from pathlib import Path
class MediaUnavailable(RuntimeError): pass
def encode_image(path,max_side=1600,quality=88,*,max_bytes=20_000_000):
 p=Path(path)
 if not p.is_file(): raise MediaUnavailable("image file is missing")
 if max_side<1 or quality<1 or quality>100: raise ValueError("max_side and quality must be positive; quality cannot exceed 100")
 if p.stat().st_size>max_bytes: raise MediaUnavailable("image exceeds configured byte limit")
 data=p.read_bytes(); resized=False; mime=mimetypes.guess_type(p.name)[0] or "application/octet-stream"
 dimensions=_jpeg_dimensions(data) if data.startswith(b"\xff\xd8") else None; encoded_dimensions=dimensions; decoded_locally=False
 try:
  from PIL import Image
  import io
  with Image.open(p) as im:
   original=im.size; im.load(); im.thumbnail((max_side,max_side)); resized=im.size!=original; dimensions=original; encoded_dimensions=im.size; decoded_locally=True
   out=io.BytesIO(); im.convert("RGB").save(out,format="JPEG",quality=quality,optimize=True); data=out.getvalue(); mime="image/jpeg"
 except ImportError:
  if os.name=="nt" and shutil.which("powershell"):
   data,dimensions,encoded_dimensions,resized=_powershell_resize(p,max_side,quality); decoded_locally=True
 except Exception as e: raise MediaUnavailable("image decode failed: "+type(e).__name__) from None
 if dimensions is None: raise MediaUnavailable("unsupported or unreadable image format")
 encoded=base64.b64encode(data).decode("ascii")
 return {"mime_type":mime,"data_base64":encoded,"data_url":"data:"+mime+";base64,"+encoded,"resized":resized,"decoded_locally":decoded_locally,"width":int(dimensions[0]),"height":int(dimensions[1]),"encoded_width":int(encoded_dimensions[0]),"encoded_height":int(encoded_dimensions[1]),"encoded_bytes":len(data)}

def _jpeg_dimensions(data):
 """Read JPEG SOF dimensions without treating a header parse as pixel decoding."""
 i=2; size=len(data)
 while i+4<=size:
  while i<size and data[i]!=0xff: i+=1
  while i<size and data[i]==0xff: i+=1
  if i>=size: break
  marker=data[i]; i+=1
  if marker in (0xd8,0xd9) or 0xd0<=marker<=0xd7: continue
  if i+2>size: break
  length=int.from_bytes(data[i:i+2],"big")
  if length<2 or i+length>size: break
  if marker in (0xc0,0xc1,0xc2,0xc3,0xc5,0xc6,0xc7,0xc9,0xca,0xcb,0xcd,0xce,0xcf) and length>=7:
   return (int.from_bytes(data[i+5:i+7],"big"),int.from_bytes(data[i+3:i+5],"big"))
  i+=length
 return None

def _powershell_resize(path,max_side,quality):
 """Use Windows GDI+ when Pillow is absent; paths are passed only in an environment variable."""
 command=("$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Drawing; "
  "$im=[System.Drawing.Image]::FromFile($env:MARKETING_AGENT_IMAGE_PATH); "
  "$w=$im.Width; $h=$im.Height; $scale=[Math]::Min(1.0,[Math]::Min([double]$env:MARKETING_AGENT_MAX_SIDE/$w,[double]$env:MARKETING_AGENT_MAX_SIDE/$h)); "
  "$nw=[Math]::Max(1,[int][Math]::Floor($w*$scale)); $nh=[Math]::Max(1,[int][Math]::Floor($h*$scale)); "
  "$bmp=[System.Drawing.Bitmap]::new($nw,$nh); $g=[System.Drawing.Graphics]::FromImage($bmp); "
  "$g.InterpolationMode=[System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic; $g.DrawImage($im,0,0,$nw,$nh); "
  "$ms=[System.IO.MemoryStream]::new(); $codec=[System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object {$_.MimeType -eq 'image/jpeg'} | Select-Object -First 1; "
  "$ep=[System.Drawing.Imaging.EncoderParameters]::new(1); $ep.Param[0]=[System.Drawing.Imaging.EncoderParameter]::new([System.Drawing.Imaging.Encoder]::Quality,[long]$env:MARKETING_AGENT_JPEG_QUALITY); $bmp.Save($ms,$codec,$ep); "
  "$o=@{width=$w;height=$h;encoded_width=$nw;encoded_height=$nh;resized=($nw -ne $w -or $nh -ne $h);base64=[Convert]::ToBase64String($ms.ToArray())}; "
  "$ep.Dispose(); $ms.Dispose(); $g.Dispose(); $bmp.Dispose(); $im.Dispose(); "
  "[Console]::Out.Write((ConvertTo-Json -Compress -InputObject $o))")
 env=dict(os.environ,MARKETING_AGENT_IMAGE_PATH=str(path),MARKETING_AGENT_MAX_SIDE=str(max_side),MARKETING_AGENT_JPEG_QUALITY=str(quality))
 try:
  result=subprocess.run([shutil.which("powershell"),"-NoProfile","-NonInteractive","-Command",command],capture_output=True,text=True,timeout=20,check=True,env=env)
  obj=json.loads(result.stdout.strip()); return base64.b64decode(obj["base64"],validate=True),(int(obj["width"]),int(obj["height"])),(int(obj["encoded_width"]),int(obj["encoded_height"])),bool(obj["resized"])
 except (OSError,subprocess.SubprocessError,ValueError,KeyError,TypeError):
  raise MediaUnavailable("Windows image decode/resize failed") from None

def _resolve_executable(explicit,env_name,default):
 """Resolve an explicit binary path, an environment override, then PATH."""
 if explicit:
  path=Path(str(explicit)).expanduser()
  return str(path.resolve()) if path.is_file() else shutil.which(str(explicit))
 configured=os.environ.get(env_name)
 candidates=[configured,default]
 for candidate in candidates:
  if not candidate: continue
  path=Path(str(candidate)).expanduser()
  if path.is_file(): return str(path.resolve())
  found=shutil.which(str(candidate))
  if found: return found
 return None

def probe_video(path,ffprobe=None,timeout=20):
 p=Path(path)
 if not p.is_file(): raise MediaUnavailable("video file is missing")
 exe=_resolve_executable(ffprobe,"MARKETING_AGENT_FFPROBE","ffprobe")
 if not exe: return _probe_mp4(p)
 cmd=[exe,"-v","error","-show_entries","format=duration:stream=codec_type,width,height,avg_frame_rate","-of","json",str(p)]
 try: out=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout,check=True); obj=json.loads(out.stdout)
 except (OSError,subprocess.SubprocessError,ValueError) as e: raise MediaUnavailable("ffprobe failed: "+type(e).__name__) from None
 streams=obj.get("streams",[]); video=next((x for x in streams if x.get("codec_type")=="video"),{})
 return {"container":"mp4_or_ffprobe_supported","duration_seconds":float(obj.get("format",{}).get("duration",0)),"width":video.get("width"),"height":video.get("height"),"frame_rate":video.get("avg_frame_rate"),"has_audio":any(x.get("codec_type")=="audio" for x in streams),"metadata_source":"ffprobe","decoded_frames":False}

def _boxes(data,start,end):
 pos=start
 while pos+8<=end:
  size=int.from_bytes(data[pos:pos+4],"big"); kind=data[pos+4:pos+8].decode("latin1"); header=8
  if size==1:
   if pos+16>end: break
   size=int.from_bytes(data[pos+8:pos+16],"big"); header=16
  elif size==0: size=end-pos
  if size<header or pos+size>end: break
  yield kind,pos+header,pos+size
  pos+=size

def _child(data,parent,kind):
 return next(((start,end) for name,start,end in _boxes(data,*parent) if name==kind),None)

def _probe_mp4(path):
 """Read ISO-BMFF metadata without claiming that compressed frames were decoded."""
 try: data=path.read_bytes()
 except OSError as exc: raise MediaUnavailable("video read failed: "+type(exc).__name__) from None
 if len(data)>250_000_000: raise MediaUnavailable("video exceeds configured metadata scan limit")
 top=list(_boxes(data,0,len(data)))
 if not any(name=="ftyp" for name,_,_ in top): raise MediaUnavailable("unsupported video container and ffprobe is unavailable")
 moov=next(((start,end) for name,start,end in top if name=="moov"),None)
 if not moov: raise MediaUnavailable("MP4 movie metadata atom is missing")
 mvhd=_child(data,moov,"mvhd"); duration=0.0
 if mvhd:
  a,z=mvhd; version=data[a]
  if version==1 and z-a>=32:
   scale=int.from_bytes(data[a+20:a+24],"big"); ticks=int.from_bytes(data[a+24:a+32],"big")
  elif z-a>=20:
   scale=int.from_bytes(data[a+12:a+16],"big"); ticks=int.from_bytes(data[a+16:a+20],"big")
  else: scale=ticks=0
  if scale: duration=ticks/scale
 width=height=None; rates=[]; has_audio=False
 for kind,start,end in _boxes(data,*moov):
  if kind!="trak": continue
  trak=(start,end); tkhd=_child(data,trak,"tkhd"); mdia=_child(data,trak,"mdia")
  if not mdia: continue
  media=(mdia[0],mdia[1]); hdlr=_child(data,media,"hdlr")
  handler=data[hdlr[0]+8:hdlr[0]+12].decode("latin1") if hdlr and hdlr[1]-hdlr[0]>=12 else ""
  if handler=="soun": has_audio=True
  elif handler=="vide":
   if tkhd and tkhd[1]-tkhd[0]>=8:
    width=int.from_bytes(data[tkhd[1]-8:tkhd[1]-4],"big")>>16; height=int.from_bytes(data[tkhd[1]-4:tkhd[1]],"big")>>16
   minf=_child(data,media,"minf"); stbl=_child(data,(minf[0],minf[1]),"stbl") if minf else None
   stts=_child(data,(stbl[0],stbl[1]),"stts") if stbl else None
   if stts and stts[1]-stts[0]>=8:
    a,z=stts; count=int.from_bytes(data[a+4:a+8],"big"); pos=a+8; samples=ticks=0
    for _ in range(count):
     if pos+8>z: break
     n=int.from_bytes(data[pos:pos+4],"big"); delta=int.from_bytes(data[pos+4:pos+8],"big"); samples+=n; ticks+=n*delta; pos+=8
    mdhd=_child(data,media,"mdhd")
    if mdhd:
     a,z=mdhd; version=data[a]
     scale=int.from_bytes(data[a+20:a+24],"big") if version==1 and z-a>=32 else int.from_bytes(data[a+12:a+16],"big") if z-a>=20 else 0
     if scale and ticks: rates.append(samples*scale/ticks)
 frame_rate=round(rates[0],3) if rates else None
 if duration<=0 or not width or not height: raise MediaUnavailable("MP4 metadata is incomplete")
 return {"container":"mp4","duration_seconds":duration,"width":width,"height":height,"frame_rate":frame_rate,"has_audio":has_audio,"metadata_source":"iso_bmff","decoded_frames":False}
def select_video_timestamps(duration,segments=(),window=None,max_frames=5,frame_rate=None):
 duration=_num(duration)
 if duration is None or duration<=0: return []
 if window is None: lo,hi=0.0,duration
 else:
  try: lo,hi=float(window[0]),float(window[1])
  except (TypeError,ValueError,IndexError): return []
  if lo<0 or hi<=lo: return []
  lo,hi=max(0.0,lo),min(duration,hi)
 if hi<=lo: return []
 fps=_frame_rate(frame_rate); margin=max(.5,2.0/fps) if fps else .5
 end=max(lo,hi-min(margin,(hi-lo)/2))
 anchors=[lo,min(end,lo+(hi-lo)*.5),end]
 segs=[x for x in segments if isinstance(x,dict) and _num(x.get("segment_start_ms")) is not None and _num(x.get("segment_end_ms")) is not None and _num(x.get("segment_end_ms"))>=_num(x.get("segment_start_ms"))]
 segs.sort(key=lambda x:((_num(x.get("cta_clicks")) or 0)/max(1,_num(x.get("playbacks_at_start")) or 1),_num(x.get("cta_clicks")) or 0),reverse=True)
 out=[]
 for t in anchors:
  if lo<=t<=end and all(abs(t-z)>.15 for z in out): out.append(round(t,3))
 for x in segs:
  t=(_num(x.get("segment_start_ms"))+_num(x.get("segment_end_ms")))/2000
  if lo<=t<=end and len(out)<max_frames and all(abs(t-z)>.15 for z in out): out.append(round(t,3))
 return sorted(out)
def _frame_rate(value):
 try:
  if isinstance(value,str) and "/" in value:
   n,d=value.split("/",1); result=float(n)/float(d)
  else: result=float(value)
  return result if result>0 else None
 except (TypeError,ValueError,ZeroDivisionError): return None
def extract_video_frames(path,timestamps,ffmpeg=None,timeout=30):
 p=Path(path); exe=_resolve_executable(ffmpeg,"MARKETING_AGENT_FFMPEG","ffmpeg")
 if not p.is_file(): raise MediaUnavailable("video file is missing")
 if not exe: raise MediaUnavailable("ffmpeg is unavailable")
 frames=[]
 with tempfile.TemporaryDirectory(prefix="marketing-agent-frames-") as tmp:
  for i,t in enumerate(timestamps):
   out=Path(tmp)/f"frame-{i}.jpg"; cmd=[exe,"-hide_banner","-loglevel","info","-copyts","-ss",str(float(t)),"-i",str(p),"-frames:v","1","-vf","showinfo,scale='min(1280,iw)':-2","-q:v","3",str(out)]
   try: result=subprocess.run(cmd,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=timeout,check=True)
   except subprocess.CalledProcessError as e:
    detail=(e.stderr or "").strip().splitlines()
    raise MediaUnavailable("frame extraction failed (exit "+str(e.returncode)+"): "+" | ".join(detail[-3:])[:400]) from None
   except (OSError,subprocess.SubprocessError) as e: raise MediaUnavailable("frame extraction failed: "+type(e).__name__) from None
   if not out.is_file(): raise MediaUnavailable("no frame at requested timestamp")
   frame_bytes=out.read_bytes(); dimensions=_jpeg_dimensions(frame_bytes); match=re.search(r"pts_time:([-+0-9.eE]+)",result.stderr or "")
   try: frame_pts=float(match.group(1)) if match else None
   except (TypeError,ValueError): frame_pts=None
   b64=base64.b64encode(frame_bytes).decode("ascii"); frames.append({"timestamp_seconds":frame_pts if frame_pts is not None else float(t),"requested_timestamp_seconds":float(t),"frame_pts_seconds":frame_pts,"timestamp_source":"decoded_frame_pts" if frame_pts is not None else "requested_timestamp_fallback","width":dimensions[0] if dimensions else None,"height":dimensions[1] if dimensions else None,"mime_type":"image/jpeg","data_url":"data:image/jpeg;base64,"+b64})
 return frames
def _num(x):
 try: return float(x) if x is not None else None
 except (TypeError,ValueError): return None
