import json, sys
for path in sys.argv[1:]:
    r = json.load(open(path, encoding="utf-8"))
    cats = {k: round(v["score"] * 100) if v["score"] is not None else None for k, v in r["categories"].items()}
    a = r["audits"]
    perf = {k: a[k]["displayValue"] for k in ("first-contentful-paint", "largest-contentful-paint", "total-blocking-time",
                                               "cumulative-layout-shift", "total-byte-weight") if k in a and "displayValue" in a[k]}
    print(path.replace("\\", "/").split("/")[-1], cats, perf)
    for cat in [c for c in ("accessibility", "best-practices", "seo") if c in r["categories"]]:
        for ref in r["categories"][cat]["auditRefs"]:
            au = a[ref["id"]]
            if au["score"] is not None and au["score"] < 1 and au["scoreDisplayMode"] in ("binary", "numeric"):
                items = (au.get("details") or {}).get("items", [])
                sel = [((i.get("node") or {}).get("selector") or "")[:60] for i in items[:3]]
                print("   FAIL", cat, ref["id"], "-", au["title"][:70], sel)
