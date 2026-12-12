"""Stdlib validators for nested model-generated output."""
def validate_enrichment(x):
 e=[]
 if not isinstance(x,dict): return ["response must be an object"]
 for k in ("creative_recommendations_json","comparisons_json","evidence_refs_json"):
  if k in x and not isinstance(x[k],list): e.append(k+" must be array")
 for i,y in enumerate(x.get("creative_recommendations_json",[])):
  if not isinstance(y,dict) or not all(k in y for k in ("ad_variant_id","element","proposed_change","claim_type","evidence_refs")) or not isinstance(y.get("element"),str) or not isinstance(y.get("proposed_change"),str): e.append(f"creative recommendation {i} invalid")
  elif y.get("claim_type") not in {"creative_observation","performance_association","causal_claim","hypothesis"} or not isinstance(y.get("evidence_refs"),list) or not y["evidence_refs"] or any(not isinstance(v,str) for v in y["evidence_refs"]): e.append(f"creative recommendation {i} needs a labeled claim type and evidence IDs")
  elif y.get("claim_type")=="creative_observation" and not isinstance(y.get("inspection_evidence"),dict): e.append(f"creative recommendation {i} needs this-run inspected media evidence")
 for i,y in enumerate(x.get("comparisons_json",[])):
  if not isinstance(y,dict) or y.get("status") not in {"analyzed","proposed"} or not all(isinstance(y.get(k),list) and all(isinstance(v,str) for v in y[k]) for k in ("arms","varied","held_fixed")): e.append(f"comparison {i} invalid")
  elif y.get("status")=="proposed":
   if y.get("comparison_id") is not None: e.append(f"proposed comparison {i} must use null comparison_id")
   required=("control","treatment","primary_metric","secondary_guardrail","minimum_criteria","switch_rule","feasibility")
   if any(not isinstance(y.get(k),str) or not y[k].strip() for k in required): e.append(f"proposed experiment {i} needs arms, metrics, decision criteria, switch rule, and feasibility status")
   elif y.get("feasibility") not in {"available","unavailable","incomplete","not_evaluated","not_feasible"}: e.append(f"proposed experiment {i} has an unsupported feasibility status")
  elif y.get("evidence_refs") is not None and (not isinstance(y.get("evidence_refs"),list) or any(not isinstance(v,str) for v in y["evidence_refs"])): e.append(f"completed comparison {i} evidence_refs must be source IDs")
 for i,y in enumerate(x.get("evidence_refs_json",[])):
  if not isinstance(y,dict) or not isinstance(y.get("source_id"),str) or not isinstance(y.get("detail"),str): e.append(f"evidence reference {i} invalid")
 if "rationale" in x and not isinstance(x["rationale"],str): e.append("rationale must be string")
 proposal=x.get("allocation_proposal")
 if proposal is not None and (not isinstance(proposal,list) or any(not isinstance(a,dict) for a in proposal)): e.append("allocation_proposal must be an array of objects or null")
 return e
