"""OpenAI-compatible stdlib client with retries, JSON output, and token/cost tracking."""
from __future__ import annotations
import json,os,random,re,threading,time,urllib.error,urllib.request
from dataclasses import dataclass,field
from decimal import Decimal
from typing import Any,Mapping,Sequence
@dataclass(frozen=True)
class ModelConfig:
 base_url:str="https://api.openai.com/v1"; api_key_env:str="MARKETING_AGENT_API_KEY"; text_model:str=""; vision_model:str=""; reasoning_model:str=""; timeout_seconds:float=45; max_concurrency:int=3; max_tokens:int=1800; retry_limit:int=2; retry_base_seconds:float=.5; prices_per_million:Mapping[str,tuple[Decimal,Decimal]]=field(default_factory=dict); capabilities:Mapping[str,Mapping[str,bool]]=field(default_factory=dict); fallback_model:str=""
 @classmethod
 def from_env(cls,env=None):
  e=os.environ if env is None else env
  try: prices={k:(Decimal(str(v[0])),Decimal(str(v[1]))) for k,v in json.loads(e.get("MARKETING_AGENT_MODEL_PRICES","{}")).items()}
  except Exception: prices={}
  try: caps=json.loads(e.get("MARKETING_AGENT_MODEL_CAPABILITIES","{}"))
  except ValueError: caps={}
  return cls(e.get("MARKETING_AGENT_API_BASE_URL",cls.base_url).rstrip("/"),e.get("MARKETING_AGENT_API_KEY_ENV",cls.api_key_env),e.get("MARKETING_AGENT_TEXT_MODEL",""),e.get("MARKETING_AGENT_VISION_MODEL",""),e.get("MARKETING_AGENT_REASONING_MODEL",""),_num(e.get("MARKETING_AGENT_TIMEOUT_SECONDS"),45.0),_int(e.get("MARKETING_AGENT_MAX_CONCURRENCY"),3),_int(e.get("MARKETING_AGENT_MAX_TOKENS"),1800),max(0,_int(e.get("MARKETING_AGENT_RETRY_LIMIT"),2)),_num(e.get("MARKETING_AGENT_RETRY_BASE_SECONDS"),.5),prices,caps if isinstance(caps,dict) else {},e.get("MARKETING_AGENT_FALLBACK_MODEL",""))
 def model_for(self,task): return self.vision_model if task in {"image","video"} and self.vision_model else self.reasoning_model if task in {"reasoning","evaluation"} and self.reasoning_model else self.text_model or self.fallback_model
 def supports(self,model,cap,default=True): return bool(self.capabilities.get(model,{}).get(cap,default))
@dataclass
class ModelResponse:
 content:str; tool_calls:list[dict[str,Any]]=field(default_factory=list); model:str=""; input_tokens:int|None=None; output_tokens:int|None=None; estimated_cost_usd:str|None=None; latency_ms:int=0; retry_count:int=0; raw_metadata:dict[str,Any]=field(default_factory=dict)
 def json_object(self):
  t=self.content.strip(); fence=chr(96)*3
  if t.startswith(fence):
   lines=t.splitlines(); t="\n".join(lines[1:-1] if lines[-1].startswith(fence) else lines[1:])
  x=json.loads(t)
  if not isinstance(x,dict): raise ValueError("response must be object")
  return x
class ModelAPIError(RuntimeError):
 def __init__(self,message,status=None,retryable=False): super().__init__(message); self.status=status; self.retryable=retryable
class ModelClient:
 def __init__(self,config=None,*,opener=None,sleeper=time.sleep,jitter=random.random):
  self.config=config or ModelConfig.from_env(); self.opener=opener or urllib.request.urlopen; self.sleep=sleeper; self.jitter=jitter; self.sem=threading.BoundedSemaphore(max(1,self.config.max_concurrency)); self.lock=threading.Lock(); self.usage=[]; self.requests=set()
 def register_request(self,case_id):
  if case_id is not None:
   with self.lock: self.requests.add(str(case_id))
 def complete(self,messages,*,task="text",model=None,tools=None,response_format=None,max_tokens=None,case_id=None):
  model=model or self.config.model_for(task)
  if not model: raise ModelAPIError("No model configured")
  key=os.environ.get(self.config.api_key_env,"")
  if not key: raise ModelAPIError("Missing configured API key environment variable")
  body={"model":model,"messages":list(messages),"max_tokens":max_tokens or self.config.max_tokens}
  if response_format and self.config.supports(model,"json_mode"): body["response_format"]=dict(response_format)
  if tools and self.config.supports(model,"tools"): body.update(tools=list(tools),tool_choice="auto")
  req=urllib.request.Request(self._url(),data=json.dumps(body,ensure_ascii=False).encode(),method="POST",headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
  start=time.monotonic(); retries=0
  with self.sem:
   while True:
    try:
     with self.opener(req,timeout=self.config.timeout_seconds) as r: payload=json.loads(r.read().decode("utf-8"))
     result=self._parse(payload,model,retries,start)
     with self.lock: self.usage.append({"case_id":case_id,"task":task,"model":result.model,"input_tokens":result.input_tokens,"output_tokens":result.output_tokens,"estimated_cost_usd":result.estimated_cost_usd,"latency_ms":result.latency_ms,"retry_count":retries})
     return result
    except urllib.error.HTTPError as e:
     status=int(e.code); retryable=status==429 or status>=500
     raw=e.read(); e.close(); msg=_provider_error(raw,key)
     if not retryable or retries>=self.config.retry_limit: raise ModelAPIError(f"Provider HTTP {status}: {msg}",status,retryable) from None
    except (urllib.error.URLError,TimeoutError,ConnectionError) as e:
     if retries>=self.config.retry_limit: raise ModelAPIError(_redact(str(e),key),retryable=True) from None
    except (json.JSONDecodeError,KeyError,IndexError,TypeError) as e: raise ModelAPIError("Invalid provider response: "+type(e).__name__) from None
    self.sleep(self.config.retry_base_seconds*2**retries*(.75+.5*self.jitter())); retries+=1
 def complete_json(self,messages,**kw):
  r=self.complete(messages,response_format={"type":"json_object"},**kw); return r.json_object(),r
 def usage_report(self):
  with self.lock: rows=[dict(r) for r in self.usage]; request_count=len(self.requests)
  costs=[r["estimated_cost_usd"] for r in rows]
  cost=str(sum((Decimal(x) for x in costs),Decimal(0))) if costs and all(x is not None for x in costs) else "0" if not costs else None
  by_model={}
  for row in rows:
   item=by_model.setdefault(row["model"],{"calls":0,"input_tokens":[],"output_tokens":[],"costs":[]}); item["calls"]+=1; item["input_tokens"].append(row["input_tokens"]); item["output_tokens"].append(row["output_tokens"]); item["costs"].append(row["estimated_cost_usd"])
  for item in by_model.values():
   item["input_tokens"]=_total(item.pop("input_tokens")); item["output_tokens"]=_total(item.pop("output_tokens")); values=item.pop("costs"); item["estimated_cost_usd"]=str(sum((Decimal(x) for x in values),Decimal(0))) if values and all(x is not None for x in values) else None
  requests=request_count or len({r["case_id"] for r in rows if r.get("case_id") is not None})
  it=_sum(rows,"input_tokens"); ot=_sum(rows,"output_tokens")
  return {"calls":len(rows),"requests":requests,"records":rows,"by_model":by_model,"input_tokens":it,"output_tokens":ot,"total_tokens":it+ot if it is not None and ot is not None else None,"average_input_tokens_per_request":it/requests if it is not None and requests else None,"average_output_tokens_per_request":ot/requests if ot is not None and requests else None,"estimated_cost_usd":cost,"estimated_cost_per_request_usd":str(Decimal(cost)/requests) if cost is not None and requests else None}
 def _url(self):
  b=self.config.base_url.rstrip("/"); return b if b.endswith("/chat/completions") else b+"/chat/completions"
 def _parse(self,p,model,retry,start):
  c=p["choices"][0]; m=c.get("message",{}); content=m.get("content") or ""
  if isinstance(content,list): content="".join(str(x.get("text","")) for x in content if isinstance(x,dict))
  calls=[]
  for x in m.get("tool_calls") or []:
   f=x.get("function",{}); a=f.get("arguments","{}")
   try: a=json.loads(a) if isinstance(a,str) else a
   except ValueError: a={"_invalid_arguments":True}
   calls.append({"id":str(x.get("id","")),"name":str(f.get("name","")),"arguments":a})
  u=p.get("usage") or {}; it=_int_or_none(u.get("prompt_tokens",u.get("input_tokens"))); ot=_int_or_none(u.get("completion_tokens",u.get("output_tokens"))); actual=str(p.get("model",model)); prices=self.config.prices_per_million.get(actual)
  cost=str((prices[0]*it+prices[1]*ot)/Decimal(1000000)) if prices and it is not None and ot is not None else None
  return ModelResponse(str(content),calls,actual,it,ot,cost,round((time.monotonic()-start)*1000),retry,{"finish_reason":c.get("finish_reason"),"provider_id":p.get("id")})
class MockModelClient:
 def __init__(self,responses=()): self.responses=list(responses); self.calls=[]; self.requests=set()
 def register_request(self,case_id):
  if case_id is not None: self.requests.add(str(case_id))
 def complete(self,messages,**kw):
  self.calls.append({"messages":list(messages),**kw})
  if not self.responses: raise ModelAPIError("Mock response queue empty")
  x=self.responses.pop(0)
  if isinstance(x,Exception): raise x
  if isinstance(x,ModelResponse): return x
  if isinstance(x,Mapping) and "content" in x: return ModelResponse(str(x.get("content","")),list(x.get("tool_calls",[])),str(x.get("model","mock")),x.get("input_tokens"),x.get("output_tokens"),x.get("estimated_cost_usd"),int(x.get("latency_ms",0)),int(x.get("retry_count",0)))
  return ModelResponse(json.dumps(x,ensure_ascii=False) if isinstance(x,Mapping) else str(x),model="mock")
 def complete_json(self,messages,**kw): r=self.complete(messages,**kw); return r.json_object(),r
def _int(x,d):
 try: n=int(x); return n if n>0 else d
 except (ValueError,TypeError): return d
def _num(x,d):
 try: n=float(x); return n if n>0 else d
 except (ValueError,TypeError): return d
def _int_or_none(x):
 try: return int(x) if x is not None else None
 except (ValueError,TypeError): return None
def _sum(rows,key):
 v=[r[key] for r in rows]; return sum(v) if v and all(x is not None for x in v) else 0 if not v else None
def _total(values): return sum(values) if values and all(x is not None for x in values) else None
def _redact(text,key):
 if key: text=text.replace(key,"[REDACTED]")
 return re.sub(r"(?i)bearer\s+[^\s,;]+|\bsk-[A-Za-z0-9_-]{12,}\b","[REDACTED]",text)[:300]
def _provider_error(raw,key):
 try: msg=json.loads(raw.decode("utf-8",errors="replace")).get("error",{}).get("message","provider error")
 except Exception: msg="provider error"
 return _redact(str(msg),key)
