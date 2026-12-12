"""Conservative design/audit classification; arm metrics are supplied by the numerical backend."""
from __future__ import annotations
import re
from typing import Any,Mapping
INVALID=(r"unlinked roster",r"unlinked .*replay",r"unlinked retry",r"retry.{0,60}unlinked",r"replay accounts",r"household overlap",r"repeat shoppers",r"audience expansion",r"general .* pool",r"cannot be joined back",r"outcome keys?.{0,50}differ",r"still open",r"publisher check.{0,40}open")
CONFUSING=(r"cta difference",r"cta changed",r"different languages?",r"language from .{1,30} to ",r"different .*edition",r"different destination",r"attachment changed",r"media changed",r"offer changed")
ISOLATED=(r"opening (?:line|scene|shot)",r"first sentence",r"wording of",r"single (?:image|frame|headline|cta)",r"one element")
def classify_design(rows):
 texts=[" ".join(str(r.get(k,"")) for k in ("assignment_method","changed_element","held_fixed")) for r in rows]; blob=" ".join(texts).lower()
 flags=[p for p in INVALID if re.search(p,blob,re.I)]; conf=[p for p in CONFUSING if re.search(p,blob,re.I)]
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
  if metrics is not None: entry["metrics"]=metrics
  arms.append(entry)
 settled=all(_metrics_settled(a.get("metrics")) for a in arms)
 status="analyzed" if design["design_class"] in {"isolated_creative_effect","whole_ad_comparison"} and settled else "inconclusive"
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
 return {"comparison_id":str(comparison_id),"status":status,"as_of":as_of,"design":design,"creative_differences":creative,"scope_consistency":scope_check,"language_check":language,"arms":arms,"interpretation_limit":"Arm metric movement is available only when supplied by the deterministic numerical backend; do not infer causal lift from design notes alone."}
def classify_test_feasibility(backend_result):
 """Expose backend feasibility without recomputing costs or deadlines."""
 if not isinstance(backend_result,Mapping): return {"status":"unavailable","fits_budget":None,"fits_deadline":None}
 return {"status":"evaluated","fits_budget":backend_result.get("fits_budget"),"fits_deadline":backend_result.get("fits_deadline"),"estimated_cost_usd":backend_result.get("estimated_cost_usd"),"available_for_test_usd":backend_result.get("available_for_test_usd"),"delivery_and_reporting_days":backend_result.get("delivery_and_reporting_days")}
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
 audience={str(x.get("audience_language")) for vs in values.values() for x in vs if x.get("audience_language") not in (None,"")}
 status="mismatch" if len(audience)>1 else "consistent" if audience else "unavailable"
 return {"status":status,"by_arm":values,"note":"Ad-copy language must be checked from creative text; no language detector is assumed."}

def _unique(xs):
 return list(dict.fromkeys(str(x) for x in xs if x not in (None,"")))
