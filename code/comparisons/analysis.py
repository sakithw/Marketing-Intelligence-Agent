"""Conservative design/audit classification; arm metrics are supplied by the numerical backend."""
from __future__ import annotations
import re
from typing import Any,Mapping
INVALID=(r"unlinked roster",r"unlinked .*replay",r"unlinked retry",r"retry.{0,60}unlinked",r"replay accounts",r"household overlap",r"cross[- ]arm household",r"repeat shoppers?",r"audience expansion",r"general .* pool",r"cannot be joined back",r"outcome keys?.{0,50}(?:differ|mismatch)|outcome[- ]key mismatch",r"still open",r"publisher check.{0,40}open",r"verification (?:is )?(?:pending|unsettled|open)")
CONFUSING=(r"cta difference",r"cta changed",r"different languages?",r"language from .{1,30} to ",r"different .*edition",r"different destination",r"attachment changed",r"media changed",r"offer changed")
ISOLATED=(r"opening (?:line|scene|shot)",r"first sentence",r"wording of",r"single (?:image|frame|headline|cta)",r"one element")
def classify_design(rows):
 texts=[" ".join(str(r.get(k,"")) for k in ("assignment_method","changed_element","held_fixed")) for r in rows]; blob=" ".join(texts).lower()
 flags=[p for p in INVALID if _affirmed_match(p,blob)]; conf=[p for p in CONFUSING if _affirmed_match(p,blob)]
 arm_deliveries={}
 for row in rows: arm_deliveries.setdefault(str(row.get("arm_id")),set()).add(str(row.get("delivery_id")))
 overlap=set()
 arms=list(arm_deliveries)
 for i,a in enumerate(arms):
  for other in arms[i+1:]: overlap |= arm_deliveries[a] & arm_deliveries[other]
 if overlap: flags.append("delivery_assigned_to_multiple_arms")
 randomized=bool(re.search(r"random(?:ized|ization|ly)|mutually exclusive|disjoint subjects|independent post-flight",blob,re.I))
 fixed=" ".join(str(r.get("held_fixed","")) for r in rows).lower()
 core_controls=all(re.search(p,fixed,re.I) for p in (r"audience",r"placement",r"offer"))
 isolated=any(re.search(p,blob,re.I) for p in ISOLATED) and core_controls
 if flags: status="invalid_comparison"
 elif conf: status="whole_ad_comparison"
 elif randomized and isolated: status="isolated_creative_effect"
 elif randomized: status="whole_ad_comparison"
 else: status="observational_association"
 return {"design_class":status,"randomized_or_reconciled":randomized,"held_fixed_core_controls":core_controls,"audit_flags":flags,"overlap_delivery_ids":sorted(overlap),"possible_confounders":conf,"delivery_ids":sorted({str(r.get("delivery_id")) for r in rows if r.get("delivery_id") is not None}),"changed_element_notes":_unique(r.get("changed_element") for r in rows),"held_fixed_notes":_unique(r.get("held_fixed") for r in rows)}
def analyze_comparison(bundle:Mapping[str,Any],comparison_id:str):
 as_of=str(bundle.get("as_of","")); rows=[r for r in bundle.get("ab_tests",[]) if isinstance(r,Mapping) and str(r.get("comparison_id"))==str(comparison_id)]
 rows=[r for r in rows if not as_of or not r.get("reported_on") or str(r.get("reported_on"))<=as_of]
 if not rows: return {"comparison_id":comparison_id,"status":"unavailable","design_class":"unknown","arms":[]}
 design=classify_design(rows); creative=_creative_differences(bundle,rows)
 facts=bundle.get("comparison_validity",{}).get(str(comparison_id),{}) if isinstance(bundle.get("comparison_validity",{}),Mapping) else {}
 if isinstance(facts,Mapping):
  fact_flags=facts.get("audit_flags",facts.get("invalid_reasons",[]))
  if isinstance(fact_flags,(list,tuple)) and fact_flags:
   design["audit_flags"].extend(str(x) for x in fact_flags)
   design["design_class"]="invalid_comparison"
 if len(creative["different_fields"])>1:
  design["possible_confounders"].append("multiple_served_creative_fields_changed")
  if design["design_class"]!="invalid_comparison": design["design_class"]="whole_ad_comparison"
 elif creative["different_fields"] and not _difference_matches_intent(creative["different_fields"][0],rows):
  design["possible_confounders"].append("served_creative_difference_not_isolated_by_design_notes")
  if design["design_class"]!="invalid_comparison": design["design_class"]="whole_ad_comparison"
 groups={}
 allowed_deliveries={str(x.get("delivery_id")) for x in bundle.get("deliveries",[]) if isinstance(x,Mapping)}
 foreign=sorted({str(x.get("delivery_id")) for x in rows if str(x.get("delivery_id")) not in allowed_deliveries})
 if foreign: design["audit_flags"].append("assignment_delivery_outside_case_bundle"); design["delivery_ids_outside_case"]=foreign; design["design_class"]="invalid_comparison"
 for r in rows: groups.setdefault(str(r.get("arm_id","unknown")),[]).append(r)
 arm_results=bundle.get("comparison_results",{}).get(str(comparison_id),{}) if isinstance(bundle.get("comparison_results",{}),Mapping) else {}
 arms=[]
 for arm,records in groups.items():
  entry={"arm_id":arm,"delivery_ids":sorted({str(x.get("delivery_id")) for x in records}),"changed_element_notes":_unique(x.get("changed_element") for x in records),"held_fixed_notes":_unique(x.get("held_fixed") for x in records)}
  metrics=arm_results.get(arm) if isinstance(arm_results,Mapping) else None
  if metrics is None and isinstance(arm_results,Mapping):
   metrics=next((value for key,value in arm_results.items() if str(key).casefold()==str(arm).casefold()),None)
  if metrics is not None: entry["metrics"]=metrics
  arms.append(entry)
 settled=all(_metrics_settled(a.get("metrics")) for a in arms)
 windows=_reporting_window_check(bundle,rows,arm_results)
 if len(groups)<2: design["possible_confounders"].append("comparison_requires_at_least_two_arms")
 if windows["status"]=="mismatch":
  design["possible_confounders"].append("different_reporting_windows")
 elif windows["status"]=="unavailable":
  design["possible_confounders"].append("reporting_windows_unverified")
 status="analyzed" if len(groups)>=2 and design["design_class"] in {"isolated_creative_effect","whole_ad_comparison"} and settled and windows["status"]=="consistent" else "inconclusive"
 scope_check=_scope_check(bundle,rows)
 if scope_check["status"]=="mismatch":
  design["possible_confounders"].append("audience_or_placement_mismatch")
  if design["design_class"]!="invalid_comparison": design["design_class"]="whole_ad_comparison"
  status="inconclusive"
 language=_language_check(bundle,rows)
 if language.get("status")=="mismatch":
  design["possible_confounders"].append("audience_language_mismatch")
  if design["design_class"]!="invalid_comparison": design["design_class"]="whole_ad_comparison"
  status="inconclusive"
 elif language.get("status")=="copy_language_unverified":
  design["possible_confounders"].append("copy_language_not_verified_from_metadata")
  status="inconclusive"
 return {"comparison_id":str(comparison_id),"status":status,"as_of":as_of,"design":design,"creative_differences":creative,"scope_consistency":scope_check,"language_check":language,"reporting_window_check":windows,"arms":arms,"interpretation_limit":"Arm metric movement is available only when supplied by the deterministic numerical backend; do not infer causal lift from design notes alone."}
def classify_test_feasibility(backend_result):
 """Expose both-arm feasibility fields verbatim; never estimate missing fields."""
 required=("media_cost_per_arm_usd","one_time_fees_usd","rollout_residual_usd","available_for_test_usd","delivery_and_reporting_days","fits_budget","fits_deadline")
 if not isinstance(backend_result,Mapping): return {"status":"unavailable","fits_budget":None,"fits_deadline":None,"missing_fields":list(required)}
 missing=[key for key in required if key not in backend_result]
 return {"status":"evaluated" if not missing else "incomplete","fits_budget":backend_result.get("fits_budget"),"fits_deadline":backend_result.get("fits_deadline"),"media_cost_per_arm_usd":backend_result.get("media_cost_per_arm_usd"),"one_time_fees_usd":backend_result.get("one_time_fees_usd"),"rollout_residual_usd":backend_result.get("rollout_residual_usd"),"available_for_test_usd":backend_result.get("available_for_test_usd"),"delivery_and_reporting_days":backend_result.get("delivery_and_reporting_days"),"missing_fields":missing,"backend_result":dict(backend_result)}
def _metrics_settled(metrics):
 if not isinstance(metrics,Mapping): return False
 primary=metrics.get("primary",{}); secondary=metrics.get("secondary",{})
 return isinstance(primary,Mapping) and isinstance(secondary,Mapping) and primary.get("status")=="confirmed" and secondary.get("status")=="confirmed"
def _creative_differences(bundle,rows):
 deliveries={str(x.get("delivery_id")):x for x in bundle.get("deliveries",[]) if isinstance(x,Mapping)}
 ads={str(x.get("ad_id",x.get("ad_variant_id"))):x for x in bundle.get("ads",[]) if isinstance(x,Mapping)}
 by_arm={}
 for row in rows:
  d=deliveries.get(str(row.get("delivery_id")),{}); aid=str(d.get("ad_id","")); ad=ads.get(aid,{})
  by_arm.setdefault(str(row.get("arm_id")),[]).append({"delivery_id":str(row.get("delivery_id")),"ad_id":aid,"ad_copy":ad.get("ad_copy"),"cta":ad.get("cta"),"media_path":ad.get("media_path"),"offer":ad.get("offer")})
 fields=[]
 for field in ("ad_copy","cta","media_path","offer"):
  values={str(x.get(field)) for arm_rows in by_arm.values() for x in arm_rows if x.get(field) not in (None,"")}
  if len(values)>1: fields.append(field)
 return {"by_arm":by_arm,"different_fields":fields,"inspection_note":"Catalog differences are compared to the assignment notes; copy wording may need multimodal/semantic review to isolate sub-elements."}
def _difference_matches_intent(field,rows):
 text=" ".join(str(r.get("changed_element","")) for r in rows).lower()
 terms={"ad_copy":("copy","caption","headline","opening","sentence","wording","language","text"),"cta":("cta","call to action","button"),"media_path":("media","video","image","attachment","still","frame","creative attached"),"offer":("offer","incentive","price","discount")}
 return any(x in text for x in terms.get(field,()))

def _scope_check(bundle,rows):
 deliveries={str(x.get("delivery_id")):x for x in bundle.get("deliveries",[]) if isinstance(x,Mapping)}
 scopes={str(x.get("scope_id")):x for x in bundle.get("scopes",[]) if isinstance(x,Mapping)}
 fields=("country","region","audience","platform","channel","device","os","language","age_band")
 by_arm={}
 for row in rows:
  d=deliveries.get(str(row.get("delivery_id")),{}); s=scopes.get(str(d.get("scope_id")),{})
  by_arm.setdefault(str(row.get("arm_id")),[]).append({k:s.get(k) for k in fields})
 signatures={arm:{tuple(x.get(k) for k in fields) for x in values} for arm,values in by_arm.items()}
 within_arm_consistent=all(len(vals)<=1 for vals in signatures.values())
 arms=list(signatures)
 equal_between=len(arms)<2 or all(signatures[a]==signatures[arms[0]] for a in arms[1:])
 return {"status":"unavailable" if not any(any(v is not None for v in row.values()) for vals in by_arm.values() for row in vals) else "consistent" if within_arm_consistent and equal_between else "mismatch","within_arm_consistent":within_arm_consistent,"same_scope_profile_across_arms":equal_between,"by_arm":by_arm}

def _language_check(bundle,rows):
 delivery={str(x.get("delivery_id")):x for x in bundle.get("deliveries",[]) if isinstance(x,Mapping)}
 scopes={str(x.get("scope_id")):x for x in bundle.get("scopes",[]) if isinstance(x,Mapping)}
 ads={str(x.get("ad_id",x.get("ad_variant_id"))):x for x in bundle.get("ads",[]) if isinstance(x,Mapping)}
 values={}
 for row in rows:
  d=delivery.get(str(row.get("delivery_id")),{}); scope=scopes.get(str(d.get("scope_id")),{}); ad=ads.get(str(d.get("ad_id")),{})
  lang=scope.get("language"); copy_lang=ad.get("language") or ad.get("copy_language")
  values.setdefault(str(row.get("arm_id")),[]).append({"audience_language":lang,"copy_language_label":copy_lang})
 audience={_language_primary(x.get("audience_language")) for vs in values.values() for x in vs if x.get("audience_language") not in (None,"")}
 copy={_language_primary(x.get("copy_language_label")) for vs in values.values() for x in vs if x.get("copy_language_label") not in (None,"")}
 status="mismatch" if len(audience)>1 or len(copy)>1 or bool(audience and copy and audience!=copy) else "copy_language_unverified" if audience and not copy else "consistent" if audience else "unavailable"
 return {"status":status,"by_arm":values,"note":"Metadata can identify labeled language mismatches; inspect actual ad copy to confirm language when labels are absent."}

def _language_primary(value):
 return str(value).replace("_","-").split("-",1)[0].casefold() if value not in (None,"") else None

def _affirmed_match(pattern,text):
 for match in re.finditer(pattern,text,re.I):
  prefix=text[max(0,match.start()-55):match.start()]
  if not re.search(r"\b(?:no|not|without|never|zero|none|did not|does not)\b[^.;]{0,45}$",prefix,re.I): return True
 return False

def _reporting_window_check(bundle,rows,arm_results=None):
 deliveries={str(x.get("delivery_id")):x for x in bundle.get("deliveries",[]) if isinstance(x,Mapping)}
 outcome_windows={}; secondary_windows={}
 objective=str((bundle.get("request") or {}).get("success_event","")); secondary=str((bundle.get("request") or {}).get("secondary_metric",""))
 cutoff=str(bundle.get("as_of",""))
 for row in bundle.get("outcomes",[]):
  if not isinstance(row,Mapping) or (cutoff and str(row.get("reported_on",""))>cutoff) or row.get("event")!=objective or row.get("stage")!="outcome": continue
  outcome_windows.setdefault(str(row.get("delivery_id")),set()).add(row.get("window_days",row.get("window_start",row.get("window_end"))))
 for row in bundle.get("secondary_metrics",[]):
  if not isinstance(row,Mapping) or (cutoff and str(row.get("reported_on",""))>cutoff) or row.get("metric")!=secondary: continue
  secondary_windows.setdefault(str(row.get("delivery_id")),set()).add(row.get("window_days"))
 by_arm={}
 for row in rows:
  did=str(row.get("delivery_id")); arm=str(row.get("arm_id"))
  by_arm.setdefault(arm,{"outcome_windows":set(),"secondary_windows":set()})
  by_arm[arm]["outcome_windows"].update(x for x in outcome_windows.get(did,set()) if x is not None)
  by_arm[arm]["secondary_windows"].update(x for x in secondary_windows.get(did,set()) if x is not None)
  metric=(arm_results or {}).get(arm,{}) if isinstance(arm_results,Mapping) else {}
  if isinstance(metric,Mapping):
   primary=metric.get("primary",{}); secondary_metric=metric.get("secondary",{})
   if isinstance(primary,Mapping):
    value=primary.get("window_days",primary.get("reporting_window_days"))
    if value is not None: by_arm[arm]["outcome_windows"].add(value)
   if isinstance(secondary_metric,Mapping):
    value=secondary_metric.get("window_days",secondary_metric.get("reporting_window_days"))
    if value is not None: by_arm[arm]["secondary_windows"].add(value)
 profiles={arm:(tuple(sorted(map(str,value["outcome_windows"]))),tuple(sorted(map(str,value["secondary_windows"])))) for arm,value in by_arm.items()}
 mismatch=len(set(profiles.values()))>1
 complete=bool(profiles) and all(outcomes and secondary for outcomes,secondary in profiles.values())
 return {"status":"mismatch" if mismatch else "consistent" if complete else "unavailable","by_arm":{arm:{"outcome_windows":list(value["outcome_windows"]),"secondary_windows":list(value["secondary_windows"])} for arm,value in by_arm.items()},"note":"A comparison is analyzed only when both arms' qualifying-outcome and guardrail reporting windows can be checked."}

def _unique(xs):
 return list(dict.fromkeys(str(x) for x in xs if x not in (None,"")))
