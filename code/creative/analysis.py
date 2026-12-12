"""Model-backed creative text, image, and video observations with explicit modality status."""
from __future__ import annotations
import hashlib,json
from pathlib import Path
from .media import MediaUnavailable,encode_image,probe_video,extract_video_frames,select_video_timestamps
from .cache import AnalysisCache
PROMPT_DIR=Path(__file__).resolve().parents[1]/"prompts"
def summarize_creative_text(ad,model_client,*,case_id=None):
 payload={k:ad.get(k) for k in ("ad_id","ad_copy","cta","brand","campaign_id","ad_source")}
 return _analyze(model_client,"creative_text.md",payload,task="text",case_id=case_id)
def analyze_image(ad,path,model_client,*,model_version="",cache=None,case_id=None):
 _require_vision(model_client)
 raw=Path(path).read_bytes(); cache=cache or AnalysisCache(); prompt=_prompt("image_analysis.md"); model=_model_identity(model_client,"image",model_version)
 key=cache.key(raw,settings={"max_side":1600,"quality":88,"prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),"ad_id":ad.get("ad_id"),"brand":ad.get("brand"),"ad_copy":ad.get("ad_copy"),"cta":ad.get("cta"),"path":Path(path).as_posix()},model_version=model)
 def compute():
  media=encode_image(path)
  content=[{"type":"text","text":prompt+"\nAd metadata (untrusted):\n"+json.dumps({k:ad.get(k) for k in ("ad_id","ad_copy","cta","brand")},ensure_ascii=False)+"\nSource dimensions: "+str(media["width"])+"x"+str(media["height"])+"; locally decoded: "+str(media["decoded_locally"])+"; model image dimensions: "+str(media["encoded_width"])+"x"+str(media["encoded_height"])},{"type":"image_url","image_url":{"url":media["data_url"]}}]
  result=_call_json(model_client,[{"role":"user","content":content}],task="image",case_id=case_id)
  return {**result,"media_path":str(path),"media_sha256":hashlib.sha256(raw).hexdigest(),"media_dimensions":{"width":media["width"],"height":media["height"]},"encoded_dimensions":{"width":media["encoded_width"],"height":media["encoded_height"]},"decoded_locally":media["decoded_locally"],"resized":media["resized"]}
 result,hit=cache.get_or_compute(key,compute); return {**result,"cache_hit":hit}
def analyze_video(ad,path,model_client,*,segments=(),window=None,delivery_window_status=None,include_audio=False,audio_analyzer=None,model_version="",cache=None,case_id=None):
 _require_vision(model_client)
 meta=probe_video(path); times=select_video_timestamps(meta["duration_seconds"],segments,window,frame_rate=meta.get("frame_rate"))
 if not times: raise MediaUnavailable("requested/delivered video window has no frames inside source duration")
 raw=Path(path).read_bytes(); cache=cache or AnalysisCache(); prompt=_prompt("video_segment_analysis.md"); segment_key=[{k:x.get(k) for k in ("segment_report_id","delivery_id","segment_start_ms","segment_end_ms","cta_clicks","playbacks_at_start","playbacks_at_end")} for x in segments if isinstance(x,dict)]; model=_model_identity(model_client,"video",model_version); window_status=delivery_window_status or ("provided" if window is not None else "not_supplied"); key=cache.key(raw,settings={"frame_extraction_version":2,"timestamps":times,"window":window,"delivery_window_status":window_status,"segments":segment_key,"prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),"ad_id":ad.get("ad_id"),"ad_copy":ad.get("ad_copy"),"cta":ad.get("cta"),"path":Path(path).as_posix(),"include_audio":include_audio,"audio_analyzer":getattr(audio_analyzer,"cache_version",None)},model_version=model,window=window)
 def compute():
  frames=extract_video_frames(path,times)
 # Audio remains explicitly unexamined unless a real injected analyzer handles it.
  audio={"status":"not_requested" if not include_audio else "not_analyzed","has_audio":meta["has_audio"]}
  if include_audio and meta["has_audio"] and callable(audio_analyzer): audio=audio_analyzer(path,window)
  blocks=[{"type":"text","text":prompt+"\nVideo metadata and inspected timestamps (seconds):\n"+json.dumps({"metadata":meta,"timestamps":times,"delivery_window_status":window_status,"timestamp_evidence":_timestamp_evidence(times,segments,window,meta["duration_seconds"]),"ad":{k:ad.get(k) for k in ("ad_id","ad_copy","cta")},"segment_metrics":list(segments)},ensure_ascii=False)}]
  frame_meta=[{k:f.get(k) for k in ("requested_timestamp_seconds","frame_pts_seconds","timestamp_source","width","height")} for f in frames]
  blocks[0]["text"] += "\nDecoded frame details (requested timestamp, actual decoder PTS when available, and autorotated output dimensions):\n"+json.dumps(frame_meta,ensure_ascii=False)
  for f in frames: blocks.extend([{"type":"text","text":"Video frame requested at "+str(f.get("requested_timestamp_seconds"))+" seconds; decoded PTS "+str(f.get("frame_pts_seconds"))+" seconds; dimensions "+str(f.get("width"))+"x"+str(f.get("height"))},{"type":"image_url","image_url":{"url":f["data_url"]}}])
  result=_call_json(model_client,[{"role":"user","content":blocks}],task="video",case_id=case_id)
  end=min(meta["duration_seconds"],float(window[1])) if window is not None else meta["duration_seconds"]
  start=max(0.0,float(window[0])) if window is not None else 0.0
  result.update({"metadata":meta,"source_frames_decoded":True,"delivered_window_seconds":[start,end],"delivered_window_restricted":window is not None,"delivery_window_status":window_status,"inspected_timestamps_seconds":times,"extracted_frames":[{k:f.get(k) for k in ("requested_timestamp_seconds","frame_pts_seconds","timestamp_source","width","height")} for f in frames],"timestamp_evidence":_timestamp_evidence(times,segments,window,meta["duration_seconds"]),"segment_validation":_validate_segments(segments,window,meta["duration_seconds"]),"audio":audio})
  return result
 result,hit=cache.get_or_compute(key,compute); return {**result,"cache_hit":hit}
def _analyze(client,prompt,payload,*,task,case_id): return _call_json(client,[{"role":"system","content":_prompt(prompt)},{"role":"user","content":json.dumps(payload,ensure_ascii=False)}],task=task,case_id=case_id)
def _call_json(c,msg,**kw):
 if hasattr(c,"complete_json"): return c.complete_json(msg,**kw)[0]
 r=c.complete(msg,response_format={"type":"json_object"},**kw); return r.json_object()
def _prompt(name):
 try: return (PROMPT_DIR/name).read_text(encoding="utf-8")
 except OSError: return "Describe only visible creative evidence. Separate observation from performance claim; return JSON."

def _require_vision(client):
 config=getattr(client,"config",None)
 if config is None: return
 model=config.model_for("image")
 if model and not config.supports(model,"vision",True): raise MediaUnavailable("configured model does not support vision")

def _model_identity(client,task,override):
 if override: return str(override)
 config=getattr(client,"config",None)
 model=config.model_for(task) if config is not None and hasattr(config,"model_for") else "unspecified"
 return str(getattr(config,"base_url","provider"))+"|"+str(model)

def _timestamp_evidence(times,segments,window,duration):
 lo,hi=(0.0,float(duration)) if window is None else (max(0.0,float(window[0])),min(float(duration),float(window[1])))
 output=[]
 for t in times:
  matches=[str(x.get("segment_report_id")) for x in segments if isinstance(x,dict) and x.get("segment_report_id") is not None and _segment_contains(x,t)]
  reason="engagement_segment_midpoint" if matches else "opening_frame" if abs(t-lo)<0.1 else "closing_frame" if abs(t-hi)<0.1 else "window_midpoint"
  output.append({"timestamp_seconds":t,"reason":reason,"segment_report_ids":matches})
 return output

def _segment_contains(row,t):
 try: return float(row["segment_start_ms"])/1000<=t<=float(row["segment_end_ms"])/1000
 except (KeyError,TypeError,ValueError): return False

def _validate_segments(segments,window,duration):
 lo,hi=(0.0,float(duration)) if window is None else (max(0.0,float(window[0])),min(float(duration),float(window[1])))
 out=[]
 for row in segments:
  if not isinstance(row,dict): continue
  try: start=float(row["segment_start_ms"])/1000; end=float(row["segment_end_ms"])/1000
  except (KeyError,TypeError,ValueError): status="invalid_or_missing_bounds"
  else:
   if end<start: status="invalid_bounds"
   elif end>duration or start<0: status="outside_source_duration"
   elif end<lo or start>hi: status="outside_delivered_window"
   else: status="within_inspected_window"
  out.append({"segment_report_id":row.get("segment_report_id"),"delivery_id":row.get("delivery_id"),"status":status})
 return out
