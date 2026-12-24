from core import init_kompas, open_or_find_cdw, extract_views_from_doc, classify_views_eskd, analyze_view_polys

_, k7, const, _, k5, app = init_kompas()
doc2d = open_or_find_cdw(app)
d5 = k5.ActiveDocument2D()
raw, _ = extract_views_from_doc(doc2d, k7, k5, d5, const)
views = classify_views_eskd(raw)

for k in ("FRONT", "TOP", "LEFT"):
    res = analyze_view_polys(views[k]['lines'], views[k]['circles'])
    print(f"\n=== {k} (raw w={views[k]['w']:.1f}, h={views[k]['h']:.1f}) ===")
    for i, p in enumerate(res['material_polys']):
        print(f"  MAT[{i}]: bounds={tuple(round(x,1) for x in p.bounds)}, area={p.area:.1f}")
    for i, p in enumerate(res['inner_polys']):
        print(f"  INN[{i}]: bounds={tuple(round(x,1) for x in p.bounds)}, area={p.area:.1f}")
