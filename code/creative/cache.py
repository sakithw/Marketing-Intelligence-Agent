"""Content-addressed JSON cache outside the repository by default."""
import hashlib,json,os,tempfile,threading
from pathlib import Path
_LOCK=threading.Lock(); _KEY_LOCKS={}
class AnalysisCache:
 def __init__(self,directory=None): self.root=Path(directory or os.environ.get("MARKETING_AGENT_CACHE_DIR",Path(tempfile.gettempdir())/"marketing-agent-cache"))
 @staticmethod
 def key(content:bytes,*,settings,model_version,window=None):
  h=hashlib.sha256(); h.update(content); h.update(json.dumps({"settings":settings,"model":model_version,"window":window},sort_keys=True,ensure_ascii=False,default=str).encode()); return h.hexdigest()
 def get(self,key):
  try: return json.loads((self.root/(key+".json")).read_text(encoding="utf-8"))
  except (OSError,ValueError): return None
 def set(self,key,value):
  self.root.mkdir(parents=True,exist_ok=True); target=self.root/(key+".json"); raw=json.dumps(value,ensure_ascii=False,separators=(",",":"))
  with _LOCK:
   fd,name=tempfile.mkstemp(prefix=key+"-",suffix=".tmp",dir=self.root)
   try:
    with os.fdopen(fd,"w",encoding="utf-8",newline="\n") as f: f.write(raw)
    os.replace(name,target)
   finally:
    if os.path.exists(name): os.unlink(name)
 def get_or_compute(self,key,compute):
  """Serialize same-key work in process so concurrent cases do not duplicate model calls."""
  with _LOCK: lock=_KEY_LOCKS.setdefault((str(self.root),key),threading.Lock())
  with lock:
   hit=self.get(key)
   if hit is not None: return hit,True
   value=compute(); self.set(key,value); return value,False
