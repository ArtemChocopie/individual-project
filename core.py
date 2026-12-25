import os
import math
import time
import pythoncom
import win32com.client
from win32com.client import Dispatch, gencache, CastTo
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union, snap


def get_line_style(obj):
    return getattr(obj, "Style", getattr(obj, "LineStyle", 1))


def is_main_line(obj):
    return get_line_style(obj) in (0, 1)


def is_dashed_line(obj):
    return get_line_style(obj) == 4


def init_kompas():
    kompas_api5 = gencache.EnsureModule("{0422828C-F174-495E-AC5D-D31014DBBE87}", 0, 1, 0)
    kompas_api7 = gencache.EnsureModule("{69AC2981-37C0-4379-84FD-5DD2F3C0A520}", 0, 1, 0)
    kompas6_constants = gencache.EnsureModule("{75C9F5D0-B5B8-4526-8681-9903C567D2ED}", 0, 1, 0).constants
    kompas6_constants_3d = gencache.EnsureModule("{2CAF168C-7961-4B90-9DA2-701419BEEFE3}", 0, 1, 0).constants

    raw5 = None
    try:
        raw5 = Dispatch("Kompas.Application.5")
    except Exception:
        try:
            raw5 = win32com.client.GetActiveObject("Kompas.Application.5")
        except Exception as e2:
            raise RuntimeError(f"Не удалось подключиться к КОМПАС-3D (API5): {e2}")

    kompas_object = kompas_api5.KompasObject(
        raw5._oleobj_.QueryInterface(kompas_api5.KompasObject.CLSID, pythoncom.IID_IDispatch)
    )

    raw7 = None
    try:
        raw7 = Dispatch("Kompas.Application.7")
    except Exception:
        try:
            raw7 = win32com.client.GetActiveObject("Kompas.Application.7")
        except Exception as e2:
            raise RuntimeError(f"Не удалось подключиться к КОМПАС-3D (API7): {e2}")

    application = kompas_api7.IApplication(
        raw7._oleobj_.QueryInterface(kompas_api7.IApplication.CLSID, pythoncom.IID_IDispatch)
    )
    application.Visible = True
    return kompas_api5, kompas_api7, kompas6_constants, kompas6_constants_3d, kompas_object, application


def build_rect_contour(x, y, w, h, a, corners, arc_steps=24):
    sx = 1.0 if w >= 0 else -1.0
    sy = 1.0 if h >= 0 else -1.0
    aw, ah = abs(w), abs(h)
    bx = x if w >= 0 else x + w
    by = y if h >= 0 else y + h

    idx_map = {}
    for orig_idx, info in corners.items():
        nx = (orig_idx in (1, 2))
        ny = (orig_idx in (2, 3))
        if sx < 0:
            nx = not nx
        if sy < 0:
            ny = not ny
        mapped = {(False, False): 0, (True, False): 1, (True, True): 2, (False, True): 3}[(nx, ny)]
        idx_map[mapped] = info

    base_pts = [(bx, by), (bx + aw, by), (bx + aw, by + ah), (bx, by + ah)]
    poly_pts = []

    for idx in range(4):
        p_curr = base_pts[idx]
        p_prev = base_pts[(idx - 1) % 4]
        p_next = base_pts[(idx + 1) % 4]

        v_prev = (p_prev[0] - p_curr[0], p_prev[1] - p_curr[1])
        len_prev = math.hypot(*v_prev)
        u_prev = (v_prev[0] / len_prev, v_prev[1] / len_prev)

        v_next = (p_next[0] - p_curr[0], p_next[1] - p_curr[1])
        len_next = math.hypot(*v_next)
        u_next = (v_next[0] / len_next, v_next[1] / len_next)

        c_info = idx_map.get(idx)
        if not c_info or (c_info['l1'] <= 1e-6 and c_info['l2'] <= 1e-6):
            poly_pts.append(p_curr)
            continue

        l1, l2, is_fillet = c_info['l1'], c_info['l2'], c_info['fillet']
        if is_fillet and abs(l1 - l2) < 1e-4 and l1 > 1e-6:
            r = min(l1, len_prev * 0.5, len_next * 0.5)
            p_start = (p_curr[0] + u_prev[0] * r, p_curr[1] + u_prev[1] * r)
            p_end = (p_curr[0] + u_next[0] * r, p_curr[1] + u_next[1] * r)
            cx = p_curr[0] + (u_prev[0] + u_next[0]) * r
            cy = p_curr[1] + (u_prev[1] + u_next[1]) * r
            ang1 = math.atan2(p_start[1] - cy, p_start[0] - cx)
            ang2 = math.atan2(p_end[1] - cy, p_end[0] - cx)
            diff = ang2 - ang1
            while diff <= -math.pi:
                diff += 2 * math.pi
            while diff > math.pi:
                diff -= 2 * math.pi
            for s in range(arc_steps + 1):
                ang = ang1 + diff * s / arc_steps
                poly_pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        else:
            d1 = min(l1, len_prev * 0.99)
            d2 = min(l2, len_next * 0.99)
            poly_pts.append((p_curr[0] + u_prev[0] * d1, p_curr[1] + u_prev[1] * d1))
            poly_pts.append((p_curr[0] + u_next[0] * d2, p_curr[1] + u_next[1] * d2))

    if abs(a) > 1e-9:
        if abs(a) > 4 * math.pi:
            a = math.radians(a)
        ca, sa = math.cos(a), math.sin(a)
        poly_pts = [(x + (px - x) * ca - (py - y) * sa, y + (px - x) * sa + (py - y) * ca) for px, py in poly_pts]

    return [(*poly_pts[j], *poly_pts[(j + 1) % len(poly_pts)]) for j in range(len(poly_pts))]


def get_rect_lines(container, k5, d5, const):
    main_lines, dashed_lines = [], []
    try:
        rects = container.Rectangles
        if rects is None or rects.Count == 0:
            return main_lines, dashed_lines
        for i in range(rects.Count):
            try:
                rect = CastTo(rects.Rectangle(i), "IRectangle")
                if not (is_main_line(rect) or is_dashed_line(rect)):
                    continue
                x, y, w, h = float(rect.X), float(rect.Y), float(rect.Width), float(rect.Height)
                a = float(getattr(rect, "Angle", 0.0))
                corners = {}
                try:
                    rp = k5.GetParamStruct(const.ko_RectangleParam)
                    if rp:
                        d5.ksGetObjParam(rect.Reference, rp, -1)
                        arr = rp.GetPCorner()
                        if arr:
                            for idx in range(arr.ksGetArrayCount()):
                                cp = k5.GetParamStruct(const.ko_CornerParam)
                                arr.ksGetArrayItem(idx, cp)
                                corners[int(cp.index)] = {'fillet': bool(cp.fillet), 'l1': float(cp.l1), 'l2': float(cp.l2)}
                except Exception:
                    pass
                seg_list = build_rect_contour(x, y, w, h, a, corners)
                if is_dashed_line(rect):
                    dashed_lines.extend(seg_list)
                else:
                    main_lines.extend(seg_list)
            except Exception:
                pass
    except Exception:
        pass
    return main_lines, dashed_lines


def get_arc_lines(container, steps=96):
    main_lines, dashed_lines, main_arcs = [], [], []
    try:
        arcs = container.Arcs
        if arcs is None or arcs.Count == 0:
            return main_lines, dashed_lines, main_arcs
        for i in range(arcs.Count):
            try:
                arc = CastTo(arcs.Arc(i), "IArc")
                if not (is_main_line(arc) or is_dashed_line(arc)):
                    continue
                xc, yc, r = float(arc.Xc), float(arc.Yc), float(arc.Radius)
                a1_deg, a2_deg = float(arc.Angle1), float(arc.Angle2)
                a1, a2 = math.radians(a1_deg), math.radians(a2_deg)
                is_cw = bool(arc.Direction)
                if is_cw:
                    while a2 >= a1 - 1e-9:
                        a2 -= 2 * math.pi
                else:
                    while a2 <= a1 + 1e-9:
                        a2 += 2 * math.pi
                pts = [(xc + r * math.cos(a1 + (a2 - a1) * k / steps),
                        yc + r * math.sin(a1 + (a2 - a1) * k / steps)) for k in range(steps + 1)]
                segs = [(*pts[k], *pts[k + 1]) for k in range(steps)]
                if is_dashed_line(arc):
                    dashed_lines.extend(segs)
                else:
                    main_lines.extend(segs)
                    # Сохраняем параметры настоящей дуги: центр, радиус, углы, направление API5 (-1=CW, 1=CCW), концы
                    main_arcs.append({
                        'xc': xc, 'yc': yc, 'r': r,
                        'a1': a1_deg, 'a2': a2_deg,
                        'dir': -1 if is_cw else 1,
                        'p1': (round(pts[0][0], 4), round(pts[0][1], 4)),
                        'p2': (round(pts[-1][0], 4), round(pts[-1][1], 4)),
                    })
            except Exception:
                pass
    except Exception:
        pass
    return main_lines, dashed_lines, main_arcs


def classify_circle(coords, tol=0.002, min_points=20):
    pts = coords[:-1] if len(coords) >= 2 and coords[0] == coords[-1] else coords
    if len(pts) < min_points:
        return None
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    radii = [math.hypot(p[0] - cx, p[1] - cy) for p in pts]
    r_avg = sum(radii) / len(radii) if radii else 0.0
    if r_avg < 1e-6:
        return None
    if max(abs(r - r_avg) for r in radii) / r_avg < tol:
        return (round(cx, 5), round(cy, 5), round(r_avg, 5))
    return None


def _fit_circle_3pts(p1, p2, p3):
    x1, y1 = p1
    x2, y2 = p2
    x3, y3 = p3
    d = 2.0 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-7:
        return None
    ux = ((x1 * x1 + y1 * y1) * (y2 - y3) + (x2 * x2 + y2 * y2) * (y3 - y1) + (x3 * x3 + y3 * y3) * (y1 - y2)) / d
    uy = ((x1 * x1 + y1 * y1) * (x3 - x2) + (x2 * x2 + y2 * y2) * (x1 - x3) + (x3 * x3 + y3 * y3) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    return (ux, uy, r)


def poly_to_segments_or_circle(poly, source_arcs=None):
    coords = list(poly.exterior.coords)
    c = classify_circle(coords)
    if c is not None:
        return [], [c], []

    pts = coords[:-1] if len(coords) >= 2 and coords[0] == coords[-1] else coords
    n = len(pts)
    if n < 3:
        return [], [], []

    # Сначала собираем список отрезков контура
    raw_segs = []
    for i in range(n):
        p1 = (round(pts[i][0], 5), round(pts[i][1], 5))
        p2 = (round(pts[(i + 1) % n][0], 5), round(pts[(i + 1) % n][1], 5))
        if p1 != p2:
            raw_segs.append((p1, p2))

    if not source_arcs:
        return raw_segs, [], []

    # Заменяем цепочки отрезков, которые лежат на реальной дуге чертежа, самой дугой
    used_seg = [False] * len(raw_segs)
    matched_arcs = []

    for arc in source_arcs:
        xc, yc, r = arc['xc'], arc['yc'], arc['r']
        ax1, ay1 = arc['p1']
        ax2, ay2 = arc['p2']
        # Находим все отрезки контура, обе вершины которых лежат на окружности этой дуги
        on_arc = []
        for idx, (sp1, sp2) in enumerate(raw_segs):
            if used_seg[idx]:
                continue
            d1 = abs(math.hypot(sp1[0] - xc, sp1[1] - yc) - r)
            d2 = abs(math.hypot(sp2[0] - xc, sp2[1] - yc) - r)
            if d1 < 0.02 and d2 < 0.02:
                # Проверяем, что отрезок находится в пределах габаритов дуги
                mx, my = (sp1[0] + sp2[0]) * 0.5, (sp1[1] + sp2[1]) * 0.5
                ang_m = math.radians(math.degrees(math.atan2(my - yc, mx - xc)))
                # Сравниваем направление от начала к концу дуги
                on_arc.append(idx)

        # Проверяем, что концы дуги (p1, p2) присутствуют среди вершин этих отрезков
        if len(on_arc) >= 4:
            verts = [raw_segs[idx][0] for idx in on_arc] + [raw_segs[idx][1] for idx in on_arc]
            has_p1 = any(math.hypot(vx - ax1, vy - ay1) < 0.05 for vx, vy in verts)
            has_p2 = any(math.hypot(vx - ax2, vy - ay2) < 0.05 for vx, vy in verts)
            if has_p1 and has_p2:
                for idx in on_arc:
                    used_seg[idx] = True
                matched_arcs.append(arc)

    final_segs = [s for idx, s in enumerate(raw_segs) if not used_seg[idx]]
    return final_segs, [], matched_arcs




def find_blind_depth(view_key, hole_bounds, views_data, tol=0.8):
    h_minx, h_miny, h_maxx, h_maxy = hole_bounds
    matched_depths = []

    if view_key == "TOP":
        for x1, y1, x2, y2 in views_data["FRONT"]["dashed"]:
            s_minx, s_maxx = min(x1, x2), max(x1, x2)
            if s_minx >= h_minx - tol and s_maxx <= h_maxx + tol:
                matched_depths.extend((y1, y2))
        for x1, y1, x2, y2 in views_data["LEFT"]["dashed"]:
            s_minx, s_maxx = min(x1, x2), max(x1, x2)
            if s_minx >= h_miny - tol and s_maxx <= h_maxy + tol:
                matched_depths.extend((y1, y2))
    elif view_key == "FRONT":
        for x1, y1, x2, y2 in views_data["TOP"]["dashed"]:
            s_minx, s_maxx = min(x1, x2), max(x1, x2)
            if s_minx >= h_minx - tol and s_maxx <= h_maxx + tol:
                matched_depths.extend((y1, y2))
        for x1, y1, x2, y2 in views_data["LEFT"]["dashed"]:
            s_miny, s_maxy = min(y1, y2), max(y1, y2)
            if s_miny >= h_miny - tol and s_maxy <= h_maxy + tol:
                matched_depths.extend((x1, x2))
    elif view_key == "LEFT":
        for x1, y1, x2, y2 in views_data["FRONT"]["dashed"]:
            s_miny, s_maxy = min(y1, y2), max(y1, y2)
            if s_miny >= h_miny - tol and s_maxy <= h_maxy + tol:
                matched_depths.extend((x1, x2))
        for x1, y1, x2, y2 in views_data["TOP"]["dashed"]:
            s_miny, s_maxy = min(y1, y2), max(y1, y2)
            if s_miny >= h_minx - tol and s_maxy <= h_maxx + tol:
                matched_depths.extend((x1, x2))

    if len(matched_depths) >= 2:
        d_min, d_max = min(matched_depths), max(matched_depths)
        if d_max - d_min > 0.1:
            return (d_min, d_max)
    return None


def analyze_view_polys(lines, circles):
    shapely_lines = [LineString([(x1, y1), (x2, y2)]) for x1, y1, x2, y2 in lines if abs(x1 - x2) > 0.01 or abs(y1 - y2) > 0.01]
    for xc, yc, r in circles:
        if r > 0.01:
            pts = [(xc + r * math.cos(2 * math.pi * i / 64), yc + r * math.sin(2 * math.pi * i / 64)) for i in range(64)]
            pts.append(pts[0])
            shapely_lines.append(LineString(pts))

    if not shapely_lines:
        return {'material_polys': [], 'inner_polys': []}

    merged = unary_union(shapely_lines)
    snapped = snap(merged, merged, 0.005)
    polys = list(polygonize(unary_union(snapped)))

    if not polys:
        return {'material_polys': [], 'inner_polys': []}

    max_a = max(p.area for p in polys)
    polys = [p for p in polys if p.area > max_a * 0.005]
    union_all = unary_union(polys)
    total_area = union_all.area

    material_polys, inner_polys = [], []
    for i, p in enumerate(polys):
        is_inside = any(i != j and Polygon(q.exterior).buffer(1e-3).contains(p) for j, q in enumerate(polys))
        is_circ = classify_circle(list(p.exterior.coords)) is not None
        if is_inside or (is_circ and p.area < total_area * 0.45):
            if not any(existing.equals_exact(p, tolerance=1e-2) for existing in inner_polys):
                inner_polys.append(p)
        else:
            material_polys.append(p)

    return {'material_polys': material_polys, 'inner_polys': inner_polys}

def resolve_all_views(raw_analyzed, views_data, log_cb=print):
    has_step = {}
    for k in ("FRONT", "TOP", "LEFT"):
        mps = raw_analyzed[k]['material_polys']
        if not mps:
            has_step[k] = False
            continue
        u = unary_union(mps)
        minx, miny, maxx, maxy = u.bounds
        bbox_area = (maxx - minx) * (maxy - miny)
        has_step[k] = (u.area < bbox_area * 0.98) and (len(mps) >= 2)

    result = {}
    for k in ("FRONT", "TOP", "LEFT"):
        other_keys = [ok for ok in ("FRONT", "TOP", "LEFT") if ok != k]
        others_have_protrusion = any(has_step[ok] for ok in other_keys)
        src_arcs = views_data[k].get('arcs', [])

        mat_list = list(raw_analyzed[k]['material_polys'])
        hole_items = []

        for ip in raw_analyzed[k]['inner_polys']:
            is_circle = classify_circle(list(ip.exterior.coords)) is not None
            if not is_circle and others_have_protrusion:
                mat_list.append(ip)
                continue

            depth_range = find_blind_depth(k, ip.bounds, views_data)
            s, c, a = poly_to_segments_or_circle(ip, source_arcs=src_arcs)
            hole_items.append({'segments': s, 'circles': c, 'arcs': a, 'depth_range': depth_range})
            if depth_range:
                log_cb(f"  [ГЛУХОЕ ОТВЕРСТИЕ] Вид {k}: глубина {depth_range[0]:.2f} .. {depth_range[1]:.2f} мм")

        outer_segs, outer_circs, outer_arcs = [], [], []
        if mat_list:
            u = unary_union(mat_list)
            geoms = [u] if u.geom_type == "Polygon" else (list(u.geoms) if u.geom_type == "MultiPolygon" else [])
            for g in geoms:
                s, c, a = poly_to_segments_or_circle(g, source_arcs=src_arcs)
                outer_segs.extend(s)
                outer_circs.extend(c)
                outer_arcs.extend(a)

        result[k] = {
            'outer': {'segments': outer_segs, 'circles': outer_circs, 'arcs': outer_arcs},
            'hole_items': hole_items,
        }
    return result

def classify_views_eskd(views_list):
    if len(views_list) < 3:
        return None
    by_x = sorted(views_list, key=lambda v: v['cx'])
    left_col = sorted(by_x[:2], key=lambda v: v['cy'], reverse=True)
    return {'FRONT': left_col[0], 'TOP': left_col[1], 'LEFT': by_x[2]}


def extract_views_from_doc(doc2d, kompas_api7, kompas_object, d5, kompas6_constants):
    doc2d_api = kompas_api7.IKompasDocument2D(doc2d)
    try:
        doc2d_api.ExitEdit()
    except Exception:
        pass

    views = doc2d_api.ViewsAndLayersManager.Views
    raw_views = []
    all_view_names = []

    for i in range(views.Count):
        try:
            v = views.ViewByNumber(i)
            name = str(v.Name).strip()
            all_view_names.append(name)
            if "СИСТЕМНЫЙ" in name.upper() or "SYSTEM" in name.upper():
                continue

            container = kompas_api7.IDrawingContainer(v)
            lines, circles, dashed = [], [], []

            try:
                segs = container.LineSegments
                for j in range(segs.Count):
                    seg = segs.LineSegment(j)
                    item = (float(seg.X1), float(seg.Y1), float(seg.X2), float(seg.Y2))
                    if is_main_line(seg):
                        lines.append(item)
                    elif is_dashed_line(seg):
                        dashed.append(item)
            except Exception:
                pass

            try:
                circs = container.Circles
                for j in range(circs.Count):
                    c = circs.Circle(j)
                    if is_main_line(c):
                        circles.append((float(c.Xc), float(c.Yc), float(c.Radius)))
                    elif is_dashed_line(c):
                        r = float(c.Radius)
                        pts = [(float(c.Xc) + r * math.cos(2 * math.pi * k / 24),
                                float(c.Yc) + r * math.sin(2 * math.pi * k / 24)) for k in range(25)]
                        for k in range(24):
                            dashed.append((*pts[k], *pts[k + 1]))
            except Exception:
                pass

            r_main, r_dash = get_rect_lines(container, kompas_object, d5, kompas6_constants)
            a_main, a_dash, a_arcs = get_arc_lines(container, steps=96)
            lines.extend(r_main)
            lines.extend(a_main)
            dashed.extend(r_dash)
            dashed.extend(a_dash)

            if not lines and not circles:
                continue

            xs = [x for l in lines for x in (l[0], l[2])] + [x for c in circles for x in (c[0] - c[2], c[0] + c[2])]
            ys = [y for l in lines for y in (l[1], l[3])] + [y for c in circles for y in (c[1] - c[2], c[1] + c[2])]
            w, h = max(xs) - min(xs), max(ys) - min(ys)

            raw_views.append({
                'lines': lines, 'circles': circles, 'dashed': dashed, 'arcs': a_arcs,
                'cx': float(v.X), 'cy': float(v.Y),
                'w': w, 'h': h, 'name': name
            })
        except Exception:
            pass

    return raw_views, all_view_names

def open_or_find_cdw(application, cdw_path=None):
    if cdw_path:
        norm_target = os.path.normcase(os.path.abspath(cdw_path))
        for i in range(application.Documents.Count):
            doc = application.Documents.Item(i)
            if os.path.normcase(os.path.abspath(str(doc.PathName))) == norm_target:
                doc.Active = True
                return doc
        return application.Documents.Open(os.path.abspath(cdw_path), True, False)

    for i in range(application.Documents.Count):
        doc = application.Documents.Item(i)
        if str(doc.Name).lower().endswith(".cdw"):
            doc.Active = True
            return doc
    return None


    pythoncom.CoInitialize()
    try:
        (kompas_api5, kompas_api7, kompas6_constants,
         kompas6_constants_3d, kompas_object, application) = init_kompas()

        doc2d = open_or_find_cdw(application, cdw_path)
        if not doc2d:
            return {'ok': False, 'error': 'Чертёж .cdw не выбран и не открыт в КОМПАС-3D.', 'views': []}

        d5 = kompas_object.ActiveDocument2D()
        raw_views, all_names = extract_views_from_doc(doc2d, kompas_api7, kompas_object, d5, kompas6_constants)
        classified = classify_views_eskd(raw_views)

        views_info = []
        if classified:
            for role, label in [("FRONT", "Главный вид (FRONT)"), ("TOP", "Вид сверху (TOP)"), ("LEFT", "Вид слева (LEFT)")]:
                v = classified[role]
                views_info.append({
                    'role': role, 'label': label, 'name': v['name'],
                    'w': round(v['w'], 1), 'h': round(v['h'], 1),
                    'lines_count': len(v['lines']) + len(v['circles']),
                    'dashed_count': len(v['dashed'])
                })
        else:
            for v in raw_views:
                views_info.append({
                    'role': 'UNKNOWN', 'label': 'Неопознанный вид', 'name': v['name'],
                    'w': round(v['w'], 1), 'h': round(v['h'], 1),
                    'lines_count': len(v['lines']) + len(v['circles']),
                    'dashed_count': len(v['dashed'])
                })

        ok = (classified is not None and len(raw_views) == 3)
        err = None
        if len(raw_views) < 3:
            err = f"Найдено видов с геометрией: {len(raw_views)} (нужно ровно 3)."
        elif len(raw_views) > 3:
            err = f"Найдено лишних видов: {len(raw_views)} (нужно ровно 3 проекции без выносных/изометрии)."

        return {
            'ok': ok,
            'error': err,
            'doc_path': str(doc2d.PathName),
            'raw_count': len(raw_views),
            'all_names': all_names,
            'views': views_info
        }
    except Exception as e:
        return {'ok': False, 'error': str(e), 'views': []}
    finally:
        pythoncom.CoUninitialize()
def build_3d_from_cdw(cdw_path, output_path, log_cb=print, step_cb=None):
    pythoncom.CoInitialize()
    try:
        log_cb("Подключение к КОМПАС-3D...")
        (kompas_api5, kompas_api7, kompas6_constants,
         kompas6_constants_3d, kompas_object, application) = init_kompas()

        doc2d = open_or_find_cdw(application, cdw_path)
        if not doc2d:
            raise RuntimeError("Не удалось открыть чертёж .cdw!")

        log_cb(f"Чтение видов из чертежа: {doc2d.Name}")
        d5 = kompas_object.ActiveDocument2D()
        raw_views, _ = extract_views_from_doc(doc2d, kompas_api7, kompas_object, d5, kompas6_constants)
        views_data = classify_views_eskd(raw_views)
        if not views_data:
            raise RuntimeError("На чертеже меньше 3 ортогональных видов!")

        for k, data in views_data.items():
            xs = [x for l in data['lines'] for x in (l[0], l[2])] + [x for c in data['circles'] for x in (c[0] - c[2], c[0] + c[2])]
            ys = [y for l in data['lines'] for y in (l[1], l[3])] + [y for c in data['circles'] for y in (c[1] - c[2], c[1] + c[2])]
            cx, cy = (max(xs) + min(xs)) / 2.0, (max(ys) + min(ys)) / 2.0
            data['lines'] = [(l[0] - cx, l[1] - cy, l[2] - cx, l[3] - cy) for l in data['lines']]
            data['circles'] = [(c[0] - cx, c[1] - cy, c[2]) for c in data['circles']]
            data['dashed'] = [(l[0] - cx, l[1] - cy, l[2] - cx, l[3] - cy) for l in data['dashed']]
            for arc in data.get('arcs', []):
                arc['xc'] -= cx
                arc['yc'] -= cy
                arc['p1'] = (round(arc['p1'][0] - cx, 4), round(arc['p1'][1] - cy, 4))
                arc['p2'] = (round(arc['p2'][0] - cx, 4), round(arc['p2'][1] - cy, 4))

        depth = max([d['w'] for d in views_data.values()] + [d['h'] for d in views_data.values()]) * 2.0
        log_cb("Анализ контуров и поиск скрытых полостей...")
        raw_analyzed = {k: analyze_view_polys(views_data[k]['lines'], views_data[k]['circles']) for k in ("FRONT", "TOP", "LEFT")}
        cleaned_views = resolve_all_views(raw_analyzed, views_data, log_cb=log_cb)

        log_cb("Создание нового 3D-документа детали...")
        doc3d_7 = application.Documents.Add(kompas6_constants.ksDocumentPart, True)
        doc3d_api5 = kompas_object.ActiveDocument3D()
        part5 = doc3d_api5.GetPart(kompas6_constants_3d.pTop_Part)

        def set_iso_and_fit():
            try:
                frame = doc3d_7.DocumentFrames.Item(0)
                vp_mgr = kompas_api7.IViewProjectionManager(frame)
                if vp_mgr.Count > 0:
                    vp = vp_mgr.ViewProjection(0)
                    vp.Current = True
            except Exception:
                pass
            try:
                doc3d_api5.ZoomPrevNextOrAll(0)
                doc3d_api5.Zoom(0.72)
            except Exception:
                pass

        def notify_step(msg):
            doc3d_api5.RebuildDocument()
            set_iso_and_fit()
            if step_cb:
                step_cb(msg)
                time.sleep(0.15)

        notify_step("Создан файл 3D-детали")

        def build_sketch_on_plane(plane_const, geom_dict, flip_y=False, depth_range=None):
            target_plane = part5.GetDefaultEntity(plane_const)
            if depth_range is not None:
                d_min, d_max = depth_range
                d_low = d_min - 0.5 if d_min < 0 and d_max <= 0 else d_min
                d_high = d_max + 0.5 if d_max > 0 else d_max
                ext_len = d_high - d_low

                offset_plane = part5.NewEntity(kompas6_constants_3d.o3d_planeOffset)
                op_def = offset_plane.GetDefinition()
                op_def.SetPlane(target_plane)
                op_def.direction = (d_low >= 0)
                op_def.offset = abs(d_low)
                offset_plane.Create()
                target_plane = offset_plane
                two_sides = False
                dir_type = 0
            else:
                ext_len = depth
                two_sides = True
                dir_type = 2

            sketch = part5.NewEntity(kompas6_constants_3d.o3d_sketch)
            sketch_def = sketch.GetDefinition()
            sketch_def.SetPlane(target_plane)
            sketch.Create()

            sketch_def.BeginEdit()
            d2 = kompas_object.ActiveDocument2D()
            sy = -1.0 if flip_y else 1.0
            for p1, p2 in geom_dict['segments']:
                d2.ksLineSeg(p1[0], p1[1] * sy, p2[0], p2[1] * sy, 1)
            for cx, cy, r in geom_dict['circles']:
                d2.ksCircle(cx, cy * sy, r, 1)
            for arc in geom_dict.get('arcs', []):
                if flip_y:
                    d2.ksArcByAngle(arc['xc'], -arc['yc'], arc['r'], -arc['a1'], -arc['a2'], -arc['dir'], 1)
                else:
                    d2.ksArcByAngle(arc['xc'], arc['yc'], arc['r'], arc['a1'], arc['a2'], arc['dir'], 1)
            sketch_def.EndEdit()
            sketch.Update()
            return sketch, ext_len, two_sides, dir_type

        def create_solid(plane_const, geom_dict, flip_y=False):
            if not geom_dict['segments'] and not geom_dict['circles'] and not geom_dict.get('arcs'):
                return None
            sketch, ext_len, two_sides, dir_type = build_sketch_on_plane(plane_const, geom_dict, flip_y=flip_y)
            extrusion = part5.NewEntity(kompas6_constants_3d.o3d_bossExtrusion)
            ext_def = extrusion.GetDefinition()
            ext_def.SetSketch(sketch)
            ext_def.directionType = dir_type
            ext_def.SetSideParam(True, 0, ext_len, 0, False)
            if two_sides:
                ext_def.SetSideParam(False, 0, ext_len, 0, False)
            try:
                iExt = win32com.client.CastTo(kompas_object.TransferInterface(extrusion, 2, 0), "IExtrusion1")
                iExt.OperationResult = 1
            except Exception:
                pass
            return extrusion if extrusion.Create() else None

        def cut_hole(plane_const, geom_dict, flip_y=False, depth_range=None):
            if not geom_dict['segments'] and not geom_dict['circles'] and not geom_dict.get('arcs'):
                return False
            sketch, ext_len, two_sides, dir_type = build_sketch_on_plane(
                plane_const, geom_dict, flip_y=flip_y, depth_range=depth_range
            )
            cut_ext = part5.NewEntity(kompas6_constants_3d.o3d_cutExtrusion)
            cut_def = cut_ext.GetDefinition()
            cut_def.SetSketch(sketch)
            cut_def.directionType = dir_type
            cut_def.SetSideParam(True, 0, ext_len, 0, False)
            if two_sides:
                cut_def.SetSideParam(False, 0, ext_len, 0, False)
            return bool(cut_ext.Create())

        def intersect_pair(b1, b2):
            bool_op = part5.NewEntity(kompas6_constants_3d.o3d_aggregate)
            bool_def = bool_op.GetDefinition()
            bool_def.BooleanType = 1
            coll = bool_def.BodyCollection()
            coll.Add(b1)
            coll.Add(b2)
            bool_op.Create()

        log_cb("Выдавливание призмы главного вида (FRONT)...")
        ext_front = create_solid(kompas6_constants_3d.o3d_planeXOY, cleaned_views["FRONT"]['outer'], flip_y=False)
        notify_step("Построена призма FRONT")

        log_cb("Выдавливание призмы вида сверху (TOP)...")
        ext_top = create_solid(kompas6_constants_3d.o3d_planeXOZ, cleaned_views["TOP"]['outer'], flip_y=False)
        notify_step("Построена призма TOP")

        log_cb("Выдавливание призмы вида слева (LEFT)...")
        ext_left = create_solid(kompas6_constants_3d.o3d_planeYOZ, cleaned_views["LEFT"]['outer'], flip_y=True)
        notify_step("Построена призма LEFT")

        if not (ext_front and ext_top and ext_left):
            raise RuntimeError("Не удалось построить базовые призмы проекций.")

        log_cb("Пересечение трёх ортогональных призм...")
        bodies = part5.BodyCollection()
        if bodies.GetCount() >= 2:
            intersect_pair(bodies.GetByIndex(0), bodies.GetByIndex(1))
        bodies_after = part5.BodyCollection()
        if bodies_after.GetCount() >= 2:
            intersect_pair(bodies_after.GetByIndex(0), bodies_after.GetByIndex(1))
        notify_step("Выполнено пересечение проекций")

        planes = {
            "FRONT": (kompas6_constants_3d.o3d_planeXOY, False),
            "TOP":   (kompas6_constants_3d.o3d_planeXOZ, False),
            "LEFT":  (kompas6_constants_3d.o3d_planeYOZ, True),
        }
        for k, (plane_const, flip_y) in planes.items():
            for idx_h, item in enumerate(cleaned_views[k]['hole_items'], 1):
                log_cb(f"Вырезание отверстия #{idx_h} на виде {k}...")
                if cut_hole(plane_const, item, flip_y=flip_y, depth_range=item['depth_range']):
                    notify_step(f"Вырезано отверстие ({k})")

        out_abs = os.path.abspath(output_path)
        doc3d_api5.RebuildDocument()
        set_iso_and_fit()
        doc3d_api5.SaveAs(out_abs)
        notify_step("Построение завершено")
        log_cb(f"ГОТОВО! Деталь сохранена: {out_abs}")
        return out_abs
    finally:
        pythoncom.CoUninitialize()
def inspect_cdw(cdw_path=None, preview_dpi=500):
    import tempfile
    pythoncom.CoInitialize()
    tmp_path = None
    try:
        (kompas_api5, kompas_api7, kompas6_constants,
         kompas6_constants_3d, kompas_object, application) = init_kompas()

        doc2d = open_or_find_cdw(application, cdw_path)
        if not doc2d:
            return {'ok': False, 'error': 'Чертёж .cdw не выбран и не открыт в КОМПАС-3D.', 'views': [], 'png_bytes': b""}

        d5 = kompas_object.ActiveDocument2D()
        raw_views, all_names = extract_views_from_doc(doc2d, kompas_api7, kompas_object, d5, kompas6_constants)
        classified = classify_views_eskd(raw_views)

        png_bytes = b""
        try:
            fd, tmp_path = tempfile.mkstemp(suffix=".png")
            os.close(fd)
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

            r_param = d5.RasterFormatParam()
            r_param.Init()
            r_param.format = 4
            r_param.colorBPP = 24
            r_param.colorType = 3
            r_param.extResolution = min(preview_dpi, 350) if max(classified['FRONT']['w'], classified['TOP']['h']) > 180 else preview_dpi
            r_param.extResolution = preview_dpi
            r_param.extScale = 1.0
            r_param.onlyThinLine = False
            r_param.multiPageOutput = False

            ok_save = d5.SaveAsToRasterFormat(tmp_path, r_param)
            if not ok_save or not os.path.exists(tmp_path):
                tmp_bmp = tmp_path + ".bmp"
                r_param.format = 1
                if d5.SaveAsToRasterFormat(tmp_bmp, r_param) and os.path.exists(tmp_bmp):
                    tmp_path = tmp_bmp

            if os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 0:
                with open(tmp_path, "rb") as f:
                    png_bytes = f.read()
        except Exception as ex:
            print(f"[PREVIEW_ERR] {ex}")

        views_info = []
        if classified:
            for role, label in [("FRONT", "Главный вид (FRONT)"), ("TOP", "Вид сверху (TOP)"), ("LEFT", "Вид слева (LEFT)")]:
                v = classified[role]
                views_info.append({
                    'role': role, 'label': label, 'name': v['name'],
                    'w': round(v['w'], 1), 'h': round(v['h'], 1),
                    'lines_count': len(v['lines']) + len(v['circles']),
                    'dashed_count': len(v['dashed'])
                })
        else:
            for v in raw_views:
                views_info.append({
                    'role': 'UNKNOWN', 'label': 'Неопознанный вид', 'name': v['name'],
                    'w': round(v['w'], 1), 'h': round(v['h'], 1),
                    'lines_count': len(v['lines']) + len(v['circles']),
                    'dashed_count': len(v['dashed'])
                })

        ok = (classified is not None and len(raw_views) == 3)
        err = None
        if len(raw_views) < 3:
            err = f"Найдено видов с геометрией: {len(raw_views)} (нужно ровно 3)."
        elif len(raw_views) > 3:
            err = f"Найдено лишних видов: {len(raw_views)} (нужно ровно 3 проекции без выносных/изометрии)."

        return {
            'ok': ok,
            'error': err,
            'doc_path': str(doc2d.PathName),
            'raw_count': len(raw_views),
            'all_names': all_names,
            'views': views_info,
            'png_bytes': png_bytes,
        }
    except Exception as e:
        return {'ok': False, 'error': str(e), 'views': [], 'png_bytes': b""}
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
        pythoncom.CoUninitialize()
