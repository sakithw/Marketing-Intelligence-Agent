"""Optional per-case JSONL traces written outside the repository by default."""
import json,os,re,tempfile,threading
from datetime import datetime,timezone
from pathlib import Path
_LOCK=threading.Lock(); SECRET=re.compile(r"(?i)(bearer\s+)[^\s,;]+|\bsk-[A-Za-z0-9_-]{12,}\b")
def _safe(x):
 if isinstance(x,str): return SECRET.sub(lambda m:(m.group(1)+"[REDACTED]") if m.group(1) else "[REDACTED]",x)
 if isinstance(x,dict): return {str(k):("[REDACTED]" if re.search(r"(?i)(api.?key|token|secret|password|credential)",str(k)) else _safe(v)) for k,v in x.items()}
 if isinstance(x,(list,tuple)): return [_safe(v) for v in x]
 return x
class TraceRecorder:
 def __init__(self,case_id,directory=None):
  self.case_id=str(case_id); self.directory=Path(directory or os.environ.get("MARKETING_AGENT_TRACE_DIR",Path(tempfile.gettempdir())/"marketing-agent-traces")); safe=re.sub(r"[^A-Za-z0-9_.-]","_",self.case_id)[:100] or "case"; self.path=self.directory/(safe+".jsonl")
 def record(self,event,**data):
  row={"timestamp":datetime.now(timezone.utc).isoformat(),"case_id":self.case_id,"event":event,**_safe(data)}; self.directory.mkdir(parents=True,exist_ok=True)
  with _LOCK,self.path.open("a",encoding="utf-8",newline="\n") as f: f.write(json.dumps(row,ensure_ascii=False,separators=(",",":"))+"\n")

def record_numerical_validation(case_id,result,*,directory=None):
 """Append CODEX A's independent numeric verdict/checks to the shared case trace."""
 trace=TraceRecorder(case_id,directory)
 if isinstance(result,dict):
  trace.record("numerical_validation",verdict=result.get("verdict"),checks=result.get("checks",[]),errors=result.get("errors",[]),warnings=result.get("warnings",[]))
 else:
  trace.record("numerical_validation",verdict="unavailable",result_type=type(result).__name__)
