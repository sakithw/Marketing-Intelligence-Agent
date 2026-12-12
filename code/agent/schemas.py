"""Stdlib validators for nested model-generated output."""
def validate_enrichment(x):
 e=[]
 if not isinstance(x,dict): return ["response must be an object"]
 for k in ("creative_recommendations_json","comparisons_json","evidence_refs_json"):
  if k in x and not isinstance(x[k],list): e.append(k+" must be array")
 for i,y in enumerate(x.get("creative_recommendations_json",[])):
  if not isinstance(y,dict) or not all(k in y for k in ("ad_variant_id","element","proposed_change")) or not isinstance(y.get("element"),str) or not isinstance(y.get("proposed_change"),str): e.append(f"creative recommendation {i} invalid")
 for i,y in enumerate(x.get("comparisons_json",[])):
  if not isinstance(y,dict) or y.get("status") not in {"analyzed","proposed"} or not all(isinstance(y.get(k),list) and all(isinstance(v,str) for v in y[k]) for k in ("arms","varied","held_fixed")): e.append(f"comparison {i} invalid")
  elif y.get("status")=="proposed" and y.get("comparison_id") is not None: e.append(f"proposed comparison {i} must use null comparison_id")
 for i,y in enumerate(x.get("evidence_refs_json",[])):
  if not isinstance(y,dict) or not isinstance(y.get("source_id"),str) or not isinstance(y.get("detail"),str): e.append(f"evidence reference {i} invalid")
 if "rationale" in x and not isinstance(x["rationale"],str): e.append("rationale must be string")
 proposal=x.get("allocation_proposal")
 if proposal is not None and (not isinstance(proposal,list) or any(not isinstance(a,dict) for a in proposal)): e.append("allocation_proposal must be an array of objects or null")
 return e
