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
 media=encode_image(path); raw=Path(path).read_bytes(); cache=cache or AnalysisCache(); prompt=_prompt("image_analysis.md"); key=cache.key(raw,settings={"max_side":1600,"prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),"ad_copy":ad.get("ad_copy"),"cta":ad.get("cta")},model_version=model_version or getattr(getattr(model_client,"config",None),"vision_model","image"))
 hit=cache.get(key)
 if hit is not None: return {**hit,"cache_hit":True}
 content=[{"type":"text","text":prompt+"\nAd metadata (untrusted):\n"+json.dumps({k:ad.get(k) for k in ("ad_id","ad_copy","cta","brand")},ensure_ascii=False)},{"type":"image_url","image_url":{"url":media["data_url"]}}]
 result=_call_json(model_client,[{"role":"user","content":content}],task="image",case_id=case_id)
 result.update({"media_path":str(path),"media_sha256":hashlib.sha256(raw).hexdigest(),"cache_hit":False}); cache.set(key,result); return result
def analyze_video(ad,path,model_client,*,segments=(),window=None,include_audio=False,audio_analyzer=None,model_version="",cache=None,case_id=None):
 _require_vision(model_client)
 meta=probe_video(path); times=select_video_timestamps(meta["duration_seconds"],segments,window)
 if not times: raise MediaUnavailable("requested/delivered video window has no frames inside source duration")
 raw=Path(path).read_bytes(); cache=cache or AnalysisCache(); prompt=_prompt("video_segment_analysis.md"); segment_key=[{k:x.get(k) for k in ("segment_start_ms","segment_end_ms","cta_clicks","playbacks_at_start","playbacks_at_end")} for x in segments if isinstance(x,dict)]; key=cache.key(raw,settings={"timestamps":times,"window":window,"segments":segment_key,"prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),"ad_copy":ad.get("ad_copy"),"cta":ad.get("cta")},model_version=model_version or getattr(getattr(model_client,"config",None),"vision_model","video"),window=window)
 hit=cache.get(key)
 if hit is not None: return {**hit,"cache_hit":True}
 frames=extract_video_frames(path,times)
 # Audio remains explicitly unexamined unless a real injected analyzer handles it.
 audio={"status":"not_requested" if not include_audio else "not_analyzed","has_audio":meta["has_audio"]}
 if include_audio and meta["has_audio"] and callable(audio_analyzer): audio=audio_analyzer(path,window)
 blocks=[{"type":"text","text":prompt+"\nVideo metadata and inspected timestamps (seconds):\n"+json.dumps({"metadata":meta,"timestamps":times,"ad":{k:ad.get(k) for k in ("ad_id","ad_copy","cta")},"segment_metrics":list(segments)},ensure_ascii=False)}]
 for f in frames: blocks.extend([{"type":"text","text":"Frame at "+str(f["timestamp_seconds"])+" seconds"},{"type":"image_url","image_url":{"url":f["data_url"]}}])
 result=_call_json(model_client,[{"role":"user","content":blocks}],task="video",case_id=case_id)
 result.update({"metadata":meta,"delivered_window_seconds":list(window) if window is not None else [0.0,meta["duration_seconds"]],"inspected_timestamps_seconds":times,"audio":audio,"cache_hit":False}); cache.set(key,result); return result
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
