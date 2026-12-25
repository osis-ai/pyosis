"""从 :class:`pyosis.model.schema.Model` 算构造量。

只做测量，不含任何阈值、判定、扣分或报告文字；``snapshot()`` 给出界面和 AI
直接显示的 ``[{group, name, value, unit}]``。

    >>> from pyosis import read_model, quantities, snapshot
    >>> model = read_model("bridge.out")
    >>> q = quantities(model)
    >>> q["span_lengths"]
    [35.0, 62.0, 35.0]
    >>> snapshot(model)[0]
    {'group': '总体布置', 'name': '跨径组合', 'value': '35+62+35', 'unit': 'm'}
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from .schema import Model

_PIER_LEG_TOL = 10.0
_END_INSET_TOL = 1.0
_STEEL_DENSITY = 7850.0
_STRAND_AREA_MM2 = {
    9.5: 54.8,
    12.7: 98.7,
    12.9: 100.0,
    15.2: 140.0,
    15.7: 150.0,
    17.8: 191.0,
    21.6: 285.0,
}


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _num_or0(v: Any) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def _int(v: Any, default: int | None = None) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _num_in(s: Any) -> int | None:
    digits = "".join(ch for ch in str(s or "") if ch.isdigit())
    return int(digits) if digits else None


def _girder_chainage(
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
    girder_sec_nos: set[int],
) -> tuple[dict[int, float], float]:
    """沿主梁单元链累计弧长，返回 (节点号 → 桩号, 主梁弧长)。"""
    adj: dict[int, list[tuple[int, float]]] = {}
    for b in beams:
        if girder_sec_nos and (
            b["nSec1"] not in girder_sec_nos or b["nSec2"] not in girder_sec_nos
        ):
            continue
        n1, n2 = nodes.get(b["node1"]), nodes.get(b["node2"])
        if not n1 or not n2:
            continue
        length = math.dist(n1, n2)
        if length <= 1e-12:
            continue
        adj.setdefault(b["node1"], []).append((b["node2"], length))
        adj.setdefault(b["node2"], []).append((b["node1"], length))
    if not adj:
        return {}, 0.0
    ends = [n for n, nb in adj.items() if len(nb) == 1]
    start = min(ends) if ends else min(adj)
    chainage = {start: 0.0}
    stack = [start]
    while stack:
        cur = stack.pop()
        for nxt, length in adj[cur]:
            if nxt not in chainage:
                chainage[nxt] = chainage[cur] + length
                stack.append(nxt)
    return chainage, max(chainage.values())


def _plan_radius(
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
    girder_sections: list[dict[str, Any]],
) -> float | None:
    """弯桥平曲线半径：沿主梁每隔约 5 m 取三点算外接圆半径，取中位数。"""
    chainage, _ = _girder_chainage(
        nodes, beams, {s["no"] for s in girder_sections if s.get("no") is not None}
    )
    picked: list[tuple[float, float]] = []
    last = None
    for n, s in sorted(chainage.items(), key=lambda kv: kv[1]):
        if last is None or s - last >= 5.0:
            picked.append(nodes[n][:2])
            last = s
    radii: list[float] = []
    for a, b, c in zip(picked, picked[1:], picked[2:]):
        area2 = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        if area2 > 1e-9:
            ab = math.dist(a, b)
            bc = math.dist(b, c)
            ca = math.dist(c, a)
            radii.append(ab * bc * ca / (2 * area2))
    return sorted(radii)[len(radii) // 2] if radii else None


def main_sections(model: Model) -> list[dict[str, Any]]:
    return [
        s
        for s in model.sections.values()
        if s.get("h") is not None and (s.get("type") or "").upper() != "RECT"
        and (s.get("name") or "") != "桥墩"
    ]


def _beams(model: Model) -> list[dict[str, Any]]:
    out = []
    for e in model.elements:
        if e.get("type") != "BEAM3D":
            continue
        out.append(
            {
                "no": e["no"],
                "node1": e["node1"],
                "node2": e["node2"],
                "nSec1": e["sec1"],
                "nSec2": e["sec2"],
                "mat": e["mat"],
            }
        )
    return out


def _elem_mat(model: Model) -> dict[int, int]:
    return {
        e["no"]: e["mat"]
        for e in model.elements
        if e.get("type") == "BEAM3D" and isinstance(e.get("mat"), int)
    }


# ──────────────────────────────────────────────
# 桩号、跨径、梁高剖面
# ──────────────────────────────────────────────


def _merge_xs(xs: list[float], tol: float = 0.5) -> list[float]:
    if not xs:
        return []
    ordered = sorted(xs)
    merged = [ordered[0]]
    for x in ordered[1:]:
        if x - merged[-1] > tol:
            merged.append(x)
    return merged


def _span_lengths_from_xs(xs: list[float], min_span: float = 1.0) -> list[float]:
    merged = _merge_xs(xs)
    return [round(b - a, 3) for a, b in zip(merged, merged[1:]) if b - a > min_span]


def _cluster_centers(xs: list[float], tol: float) -> list[float]:
    if not xs:
        return []
    clusters: list[list[float]] = [[]]
    for x in sorted(xs):
        if clusters[-1] and x - clusters[-1][-1] > tol:
            clusters.append([])
        clusters[-1].append(x)
    return [round(sum(c) / len(c), 3) for c in clusters if c]


def _design_spans_from_geometry(
    axis_xs: list[float], support_xs: list[float]
) -> tuple[list[float], float | None]:
    if not axis_xs:
        return [], None
    x0, x1 = min(axis_xs), max(axis_xs)
    if 0.0 < x0 < _END_INSET_TOL:
        origin, end = 0.0, x1 + x0
    else:
        origin, end = x0, x1
    if end - origin <= 1.0:
        return [], None
    interior = [
        x for x in support_xs if x - x0 > _END_INSET_TOL and x1 - x > _END_INSET_TOL
    ]
    stations = [origin, *_cluster_centers(interior, _PIER_LEG_TOL), end]
    spans = [round(b - a, 3) for a, b in zip(stations, stations[1:]) if b - a > 1.0]
    return spans, round(end - origin, 3)


def _main_span_from_nodes(
    design_spans: list[float],
    total_length: float | None,
    *,
    main_span_from_piers: float | None = None,
) -> float | None:
    if main_span_from_piers is not None and float(main_span_from_piers) > 1.0:
        return round(float(main_span_from_piers), 3)
    if design_spans:
        return max(design_spans)
    if total_length is not None and float(total_length) > 1.0:
        return round(float(total_length), 3)
    return None


def _build_height_profile(
    sections: list[dict[str, Any]],
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
) -> list[tuple[float, float]]:
    sec_by_no = {s["no"]: s for s in sections if s.get("no") is not None}
    by_x: dict[float, list[float]] = {}
    for b in beams:
        n1, n2 = nodes.get(b["node1"]), nodes.get(b["node2"])
        if n1 is None or n2 is None:
            continue
        for node_xyz, sec_no in ((n1, b["nSec1"]), (n2, b["nSec2"])):
            sec = sec_by_no.get(sec_no)
            if sec is None or sec.get("h") is None:
                continue
            by_x.setdefault(round(float(node_xyz[0]), 4), []).append(float(sec["h"]))
    return sorted(((x, sum(hs) / len(hs)) for x, hs in by_x.items()), key=lambda p: p[0])


def _build_thickness_profile(
    sections: list[dict[str, Any]],
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
) -> list[tuple[float, float]]:
    sec_by_no = {s["no"]: s for s in sections if s.get("no") is not None}
    by_x: dict[float, list[float]] = {}
    for b in beams:
        n1, n2 = nodes.get(b["node1"]), nodes.get(b["node2"])
        if n1 is None or n2 is None:
            continue
        for node_xyz, sec_no in ((n1, b["nSec1"]), (n2, b["nSec2"])):
            sec = sec_by_no.get(sec_no)
            if sec is None or sec.get("tb") is None:
                continue
            by_x.setdefault(round(float(node_xyz[0]), 4), []).append(float(sec["tb"]))
    return sorted(((x, sum(ts) / len(ts)) for x, ts in by_x.items()), key=lambda p: p[0])


def _girder_total_length(
    girder_sections: list[dict[str, Any]],
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
) -> float:
    girder_nos = {s["no"] for s in girder_sections if s.get("no") is not None}
    total = 0.0
    for b in beams:
        if b["nSec1"] not in girder_nos or b["nSec2"] not in girder_nos:
            continue
        n1, n2 = nodes.get(b["node1"]), nodes.get(b["node2"])
        if not n1 or not n2:
            continue
        length = math.dist(n1, n2)
        if length > 1e-12:
            total += length
    return total


def _beam_element_lengths(
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
) -> tuple[dict[int, float], float]:
    lengths: dict[int, float] = {}
    total = 0.0
    for b in beams:
        n1, n2 = nodes.get(b["node1"]), nodes.get(b["node2"])
        if not n1 or not n2:
            continue
        length = math.dist(n1, n2)
        if length <= 1e-12:
            continue
        lengths[int(b["no"])] = length
        total += length
    return lengths, total


def _group_length(
    group_name: str | None,
    groups: dict[str, list[int]],
    elem_lengths: dict[int, float],
) -> float | None:
    if not group_name:
        return None
    ens = groups.get(group_name)
    if not ens:
        return None
    return sum(elem_lengths.get(e, 0.0) for e in ens)


# ──────────────────────────────────────────────
# 截面几何
# ──────────────────────────────────────────────


def _tgirder_flange_width(sec: dict[str, Any]) -> float | None:
    bs, bm = sec.get("bs"), sec.get("bm")
    bc = float(sec.get("bc") or 0.0)
    pos = (sec.get("girder_pos") or "Middle").lower()
    if pos in ("left", "right"):
        if bs is None or bm is None:
            return None
        return float(bs) + float(bm) + 2.0 * bc
    if bm is not None:
        return 2.0 * float(bm) + 2.0 * bc
    if bs is not None:
        return 2.0 * float(bs)
    return None


def _tgirder_section_area(sec: dict[str, Any]) -> float | None:
    h, tw = sec.get("h"), sec.get("tw")
    tt1, tt2 = sec.get("tt1"), sec.get("tt2")
    if None in (h, tw, tt1, tt2):
        return None
    bf = _tgirder_flange_width(sec)
    if bf is None or bf <= 0:
        return None
    h, tw, tt1, tt2 = float(h), float(tw), float(tt1), float(tt2)
    bh = float(sec["bh"]) if sec.get("bh") is not None else tw
    hh = float(sec["hh"]) if sec.get("hh") is not None else 0.0
    x = float(sec["x"]) if sec.get("x") is not None else 0.0
    yh = float(sec["yh"]) if sec.get("yh") is not None else 0.0
    hh = max(0.0, min(hh, max(0.0, h - tt2)))
    if x > 0.0 and tt2 > tt1:
        a_flange = bf * tt1 + x * (tt2 - tt1)
    else:
        a_flange = bf * tt1 + max(0.0, bf - tw) * max(0.0, tt2 - tt1) / 2.0
    h_web = max(0.0, h - tt2 - hh)
    a_web = tw * h_web
    if bh <= tw + 0.02 + 1e-9:
        a_hoof = bh * hh
    else:
        yh_eff = min(max(yh, 0.0), hh)
        if yh_eff > 1e-12 and hh > yh_eff + 1e-12:
            a_hoof = bh * (hh - yh_eff) + 0.5 * (bh + tw) * yh_eff
        elif hh > 1e-12:
            a_hoof = 0.5 * (bh + tw) * hh
        else:
            a_hoof = 0.0
    return a_flange + a_web + a_hoof


def _box_section_area(sec: dict[str, Any]) -> float | None:
    vals = (
        sec.get("h"),
        sec.get("tt"),
        sec.get("tb"),
        sec.get("bt_l"),
        sec.get("bt_r"),
        sec.get("bb_l"),
        sec.get("bb_r"),
    )
    if any(v is None for v in vals):
        return None
    h, tt, tb, bt_l, bt_r, bb_l, bb_r = (float(v) for v in vals)
    tw1 = sec.get("tw")
    tw2 = sec.get("tw2") if sec.get("tw2") is not None else tw1
    if tw1 is None or tw2 is None:
        return None
    bc_l = float(sec.get("bc_l") or 0.0)
    bc_r = float(sec.get("bc_r") or 0.0)
    tc_vals = [float(v) for v in (sec.get("tc_l"), sec.get("tc_r")) if v is not None]
    tc = sum(tc_vals) / len(tc_vals) if tc_vals else tt
    a_top = max(0.0, bt_l + bt_r - bc_l - bc_r) * tt + (bc_l + bc_r) * (tt + tc) / 2.0
    a_bot = (bb_l + bb_r) * tb
    a_web = (float(tw1) + float(tw2)) * max(0.0, h - tt - tb)
    a_ch = sum(0.5 * w * hh for w, hh in sec.get("box_chamfers") or [])
    return a_top + a_bot + a_web + a_ch


def _smallbox_section_area(sec: dict[str, Any]) -> float | None:
    h, tt, tb, tw, bm = (
        sec.get("h"),
        sec.get("tt"),
        sec.get("tb"),
        sec.get("tw"),
        sec.get("bm"),
    )
    if None in (h, tt, tb, tw, bm):
        return None
    h, tt, tb, tw, bm = float(h), float(tt), float(tb), float(tw), float(bm)
    bc = float(sec.get("bc") or 0.0)
    box_w = 2.0 * bm
    return (box_w + 2 * bc) * tt + box_w * tb + 2.0 * tw * max(0.0, h - tt - tb)


def _hollow_void_ratio(sec: dict[str, Any] | None) -> float | None:
    if not sec:
        return None
    h, bs, tw = sec.get("h"), sec.get("bs"), sec.get("tw")
    tt, tb = sec.get("tt"), sec.get("tb")
    if None in (h, bs, tw, tt, tb) or h <= 0 or bs <= 0:
        return None
    inner_w = float(bs) - 2.0 * float(tw)
    inner_h = float(h) - float(tt) - float(tb)
    if inner_w <= 0 or inner_h <= 0:
        return 0.0
    return (inner_w * inner_h) / (float(bs) * float(h))


def _hollowslab_section_area(sec: dict[str, Any]) -> float | None:
    h, bs = sec.get("h"), sec.get("bs")
    if h is None or bs is None:
        return None
    void = _hollow_void_ratio(sec)
    if void is None:
        return None
    return float(bs) * float(h) * (1.0 - float(void))


def _girder_section_area(sec: dict[str, Any], sec_type: str) -> float | None:
    if sec_type == "CUSTOM":  # 面积由轮廓算出
        return sec.get("area")
    if sec_type == "TGIRDER":
        return _tgirder_section_area(sec)
    if sec_type in ("CONVENTIONALBOX", "CONVENTIONAL"):
        return _box_section_area(sec)
    if sec_type == "SMALLBOX":
        return _smallbox_section_area(sec)
    if sec_type == "HOLLOWSLAB":
        return _hollowslab_section_area(sec)
    return None


def section_area(sec: dict[str, Any], sec_type: str | None = None) -> float | None:
    """估算截面面积（m²）；未知截面类型返回 None。

    支持 TGIRDER / CONVENTIONALBOX / CONVENTIONAL / SMALLBOX / HOLLOWSLAB。
    截面本身带 ``area`` 时优先用 ``area``。
    """
    if sec.get("area") is not None:
        return float(sec["area"])
    return _girder_section_area(sec, (sec_type or sec.get("type") or "").upper())


def _avg_girder_section_area(
    sections: list[dict[str, Any]],
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
    sec_type: str = "TGIRDER",
) -> float | None:
    want = sec_type.upper()
    by_no: dict[int, dict[str, Any]] = {}
    fallback: list[float] = []
    for s in sections:
        if (s.get("type") or "").upper() != want:
            continue
        area = _girder_section_area(s, want)
        if area is None:
            continue
        fallback.append(area)
        if isinstance(s.get("no"), int):
            by_no[s["no"]] = s
    total_al = 0.0
    total_l = 0.0
    for b in beams:
        s1, s2 = by_no.get(b["nSec1"]), by_no.get(b["nSec2"])
        if not s1 or not s2:
            continue
        a1, a2 = _girder_section_area(s1, want), _girder_section_area(s2, want)
        if a1 is None or a2 is None:
            continue
        n1, n2 = nodes.get(b["node1"]), nodes.get(b["node2"])
        if not n1 or not n2:
            continue
        length = math.dist(n1, n2)
        if length <= 1e-12:
            continue
        total_al += 0.5 * (a1 + a2) * length
        total_l += length
    if total_l > 1e-12:
        return total_al / total_l
    return sum(fallback) / len(fallback) if fallback else None


def _beam_width_from_section(sec: dict[str, Any] | None) -> float | None:
    if not sec:
        return None
    st = (sec.get("type") or "").upper()
    if st == "HOLLOWSLAB":
        bs = sec.get("bs")
        return float(bs) if bs is not None else None
    bm = sec.get("bm")
    if bm is None:
        return None
    return 2.0 * float(bm) + 2.0 * float(sec.get("bc") or 0.0)


def is_diaphragm(sec: dict[str, Any]) -> bool:
    return any(k in (sec.get("name") or "") for k in ("横梁", "横隔", "实心"))


def _label(no: int, sec: dict[str, Any]) -> str:
    return sec.get("name") or f"截面{no}"


def web_count(sec: dict[str, Any]) -> int:
    t = (sec.get("type") or "").upper()
    if t.startswith("CONVENTIONAL") or t == "CUSTOM":
        return (sec.get("n_cell") or 1) + 1
    return 1 if t == "TGIRDER" else 2


def web_total_width(sec: dict[str, Any]) -> float | None:
    w = sec.get("tw")
    if w is None:
        return None
    n = web_count(sec)
    return 2 * w + (n - 2) * (sec.get("tw2") or w) if n >= 2 else w


def plate_clear_span(sec: dict[str, Any]) -> float | None:
    if sec.get("cells"):
        return max(sec["cells"])
    bb = (sec.get("bb_l") or 0) + (sec.get("bb_r") or 0)
    w = sec.get("tw")
    n = sec.get("n_cell") or 1
    return (bb - (n + 1) * w) / n if bb and w else None


def web_clear_height(sec: dict[str, Any]) -> float | None:
    h = sec.get("h")
    if h is None:
        return None
    if (sec.get("type") or "").upper() == "TGIRDER":
        return h - (sec.get("tt2") or 0) - (sec.get("hh") or 0)
    return h - (sec.get("tt") or 0) - (sec.get("tb") or 0)


def _pick_girder_pair(
    sections: list[dict[str, Any]], sec_type: str
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    want = sec_type.upper()
    t_secs = [s for s in sections if (s.get("type") or "").upper() == want]
    if not t_secs:
        return None, None

    def role(name: str | None) -> str:
        nm = name or ""
        if any(k in nm for k in ("标准", "跨中")):
            return "mid"
        if any(k in nm for k in ("墩顶", "加厚", "支点", "端部")):
            return "support"
        return "other"

    mids = [s for s in t_secs if role(s.get("name")) == "mid"]
    supports = [s for s in t_secs if role(s.get("name")) == "support"]
    mid = mids[0] if mids else None
    if mid is None:
        with_tw = [s for s in t_secs if s.get("tw") is not None]
        mid = min(with_tw, key=lambda s: s["tw"]) if with_tw else t_secs[0]
    support = None
    if supports:
        support = next(
            (s for s in supports if "墩顶" in (s.get("name") or "")), supports[0]
        )
    else:
        mid_tw = mid.get("tw")
        with_tw = [s for s in t_secs if s.get("tw") is not None and s is not mid]
        if mid_tw is not None and with_tw:
            cand = max(with_tw, key=lambda s: s["tw"])
            if cand["tw"] > mid_tw + 1e-9:
                support = cand
    return mid, support


# ──────────────────────────────────────────────
# 刚构墩位
# ──────────────────────────────────────────────


def _is_pier_section(sec: dict[str, Any]) -> bool:
    return (sec.get("type") or "").upper() == "RECT" or (sec.get("name") or "") == "桥墩"


def _pier_element_nos(
    groups: dict[str, list[int]],
    beams: list[dict[str, Any]],
    sections: list[dict[str, Any]],
) -> tuple[set[int], str | None]:
    group_nos: set[int] = set()
    for name, elems in groups.items():
        if "桥墩" in name:
            group_nos |= set(elems)
    if group_nos:
        return group_nos, "element_group"
    pier_sec_nos = {s["no"] for s in sections if s.get("no") is not None and _is_pier_section(s)}
    if not pier_sec_nos:
        return set(), None
    rect_nos = {
        b["no"] for b in beams if b["nSec1"] in pier_sec_nos or b["nSec2"] in pier_sec_nos
    }
    return (rect_nos, "rect_section") if rect_nos else (set(), None)


def _coords_from_element_nos(
    elem_nos: set[int],
    beams: list[dict[str, Any]],
    nodes: dict[int, tuple[float, float, float]],
) -> list[tuple[float, float, float]]:
    beam_by_no = {b["no"]: b for b in beams}
    out: list[tuple[float, float, float]] = []
    seen: set[int] = set()
    for eno in elem_nos:
        b = beam_by_no.get(eno)
        if b is None:
            continue
        for nid in (b["node1"], b["node2"]):
            if nid in seen:
                continue
            coord = nodes.get(nid)
            if coord is None:
                continue
            seen.add(nid)
            out.append(coord)
    return out


def _geometry_from_pier_and_beam_nodes(
    pier_nodes: list[tuple[float, float, float]],
    beam_nodes: list[tuple[float, float, float]],
) -> dict[str, Any] | None:
    if not pier_nodes or len(beam_nodes) < 2:
        return None
    pier_xs = sorted({x for x, _, _ in pier_nodes})
    clusters: list[list[float]] = []
    for x in pier_xs:
        if not clusters or x - clusters[-1][0] > 25.0:
            clusters.append([x])
        else:
            clusters[-1].append(x)
    centers: list[float] = []
    for cluster in clusters:
        cx = sum(cluster) / len(cluster)
        col_nodes = [(x, y, z) for x, y, z in pier_nodes if abs(x - cx) <= 25.0]
        if col_nodes and max(z for _, _, z in col_nodes) - min(z for _, _, z in col_nodes) > 5.0:
            centers.append(cx)
    if not centers:
        return None
    centers.sort()
    heights = []
    for cx in centers:
        col_nodes = [(x, y, z) for x, y, z in pier_nodes if abs(x - cx) <= 25.0]
        if col_nodes:
            heights.append(max(z for _, _, z in col_nodes) - min(z for _, _, z in col_nodes))
    if len(centers) < 2:
        return {"side_spans": None, "main_span": None, "pier_heights": heights}
    beam_xs = sorted({x for x, _, _ in beam_nodes})
    return {
        "side_spans": (centers[0] - beam_xs[0], beam_xs[-1] - centers[-1]),
        "main_span": max(b - a for a, b in zip(centers, centers[1:])),
        "pier_heights": heights,
    }


def _rigid_frame_geometry(
    model: Model,
    beam_nodes: list[tuple[float, float, float]],
    nodes: dict[int, tuple[float, float, float]],
    sections: list[dict[str, Any]],
    beams: list[dict[str, Any]],
) -> dict[str, Any]:
    empty = {"side_spans": None, "main_span": None, "pier_heights": None, "pier_source": None}
    if not nodes:
        return empty
    pier_nodes: list[tuple[float, float, float]] = []
    pier_source: str | None = None
    pier_enos, src = _pier_element_nos(model.element_groups, beams, sections)
    if pier_enos:
        pier_nodes = _coords_from_element_nos(pier_enos, beams, nodes)
        if pier_nodes:
            pier_source = src
    if not pier_nodes:
        axis = set(beam_nodes)
        pier_nodes = [xyz for xyz in nodes.values() if xyz not in axis and (xyz[2] < -0.5 or abs(xyz[1]) > 0.5)]
        if pier_nodes:
            pier_source = "coord_heuristic"
    geo = _geometry_from_pier_and_beam_nodes(pier_nodes, beam_nodes)
    if geo is None:
        return empty
    geo["pier_source"] = pier_source
    return geo


# ──────────────────────────────────────────────
# 竖向预应力
# ──────────────────────────────────────────────


_VERTICAL_NAME_RE = re.compile(
    r"竖向|vertical|(?:^|[^a-z0-9])(?:sv|wv|vps)(?:[^a-z0-9]|$)", re.IGNORECASE
)


def _looks_like_vertical_name(name: str) -> bool:
    if not name:
        return False
    lowered = name.lower()
    if "vercurve" in lowered or "horcurve" in lowered:
        if "竖向" not in name and "vertical" not in lowered:
            return False
    return _VERTICAL_NAME_RE.search(name) is not None


def _web_vertical_sections(model: Model) -> set[int]:
    return {no for no, rb in model.rebar.items() if rb.get("webv")}


def _has_vertical_near_supports(
    *,
    L: float,
    support_xs: list[float],
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
    web_secs: set[int],
) -> bool:
    if L <= 0 or not support_xs or not web_secs or not beams:
        return False
    half = L / 3.0
    for b in beams:
        if b["nSec1"] not in web_secs and b["nSec2"] not in web_secs:
            continue
        n1, n2 = nodes.get(b["node1"]), nodes.get(b["node2"])
        if n1 is None or n2 is None:
            continue
        x1, x2 = float(n1[0]), float(n2[0])
        if any(abs(x - xs) <= half + 1e-9 for x in (x1, x2, 0.5 * (x1 + x2)) for xs in support_xs):
            return True
    return False


def _has_vertical_tendon(
    model: Model,
    L: float | None,
    support_xs: list[float],
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
) -> bool:
    for p in model.pst:
        if _looks_like_vertical_name(str(p.get("lc") or "")) or _looks_like_vertical_name(
            str(p.get("shape") or "")
        ):
            return True
    web_secs = _web_vertical_sections(model)
    if not web_secs:
        return False
    if L is None or L <= 0 or not support_xs:
        return True
    return _has_vertical_near_supports(
        L=float(L), support_xs=support_xs, nodes=nodes, beams=beams, web_secs=web_secs
    )


# ──────────────────────────────────────────────
# 零号块 / 钢束用量
# ──────────────────────────────────────────────


_ZERO_BLOCK_GROUP_RE = re.compile(r"^(?:0号块|零号块)")


def _zero_block_lengths(
    element_groups: dict[str, list[int]],
    nodes: dict[int, tuple[float, float, float]],
    beams: list[dict[str, Any]],
) -> list[float]:
    elem_ids: set[int] = set()
    for gname, ens in element_groups.items():
        if _ZERO_BLOCK_GROUP_RE.match(gname):
            elem_ids |= set(ens)
    ends = {
        int(b["no"]): (int(b["node1"]), int(b["node2"]))
        for b in beams
        if int(b["no"]) in elem_ids
    }
    if not ends:
        return []
    parent = {e: e for e in ends}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    node_owner: dict[int, int] = {}
    for eno, (n1, n2) in ends.items():
        for n in (n1, n2):
            if n in node_owner:
                ra, rb = find(eno), find(node_owner[n])
                if ra != rb:
                    parent[ra] = rb
            else:
                node_owner[n] = eno
    clusters: dict[int, list[int]] = {}
    for eno in ends:
        clusters.setdefault(find(eno), []).append(eno)
    lens: list[float] = []
    for members in clusters.values():
        pts = [nodes[n] for e in members for n in ends[e] if n in nodes]
        if len(pts) < 2:
            continue
        extent = max(
            (math.dist(p, q) for i, p in enumerate(pts) for q in pts[i + 1 :]),
            default=0.0,
        )
        if extent > 1e-9:
            lens.append(round(extent, 3))
    return sorted(lens)


def _strand_area_m2(diameter_mm: float) -> float:
    for key, area in _STRAND_AREA_MM2.items():
        if abs(diameter_mm - key) < 0.05:
            return area * 1e-6
    return math.pi * (diameter_mm * 1e-3 / 2.0) ** 2


def _tendon_length(shape: dict[str, Any], curves: dict[str, dict[str, Any]]) -> float | None:
    """钢束长度：按控制点折线算（圆弧段略长，差值可忽略）；ARC2D 由平弯、竖弯两条线合成。"""
    lines = [curves.get(name) for name in shape.get("curves") or []]
    # 样条的坐标带切向量，不能按控制点切分
    if not lines or any(not c or not str(c.get("type")).startswith("ARC") or len(c["pts"]) < 2 for c in lines):
        return None
    paths = [[p[:-1] for p in c["pts"]] for c in lines]
    lengths = [sum(math.dist(a, b) for a, b in zip(p, p[1:])) for p in paths]
    return lengths[0] + sum(n - abs(p[-1][0] - p[0][0]) for n, p in zip(lengths[1:], paths[1:]))


def _pst_steel_kg_per_m(
    model: Model,
    elem_lengths: dict[int, float],
    element_groups: dict[str, list[int]],
    girder_length: float | None,
) -> float | None:
    use_len = girder_length is not None and girder_length > 1e-12
    total_kg = 0.0
    total_linear = 0.0
    found = False
    seen: set[str] = set()
    for p in model.pst:
        name = p.get("shape")
        if not name or name in seen:
            continue
        seen.add(name)
        shape = model.tendon_shapes.get(name)
        if not shape:
            continue
        prop = model.tendon_props.get(shape.get("prop"))
        if not prop or prop.get("area_m2") is None:
            continue
        linear = float(shape.get("n_num") or 1) * prop["area_m2"] * _STEEL_DENSITY
        found = True
        if use_len:
            l_t = _tendon_length(shape, model.curves)
            if l_t is None:
                l_t = _group_length(shape.get("group") or shape.get("element_group"), element_groups, elem_lengths)
            total_kg += linear * (l_t if l_t is not None else float(girder_length))
        else:
            total_linear += linear
    if not found:
        return None
    return total_kg / float(girder_length) if use_len else total_linear


# ──────────────────────────────────────────────
# 梁高曲线指数
# ──────────────────────────────────────────────


def _candidate_n_values() -> list[float]:
    vals = []
    n = 1.40
    while n <= 2.50 + 1e-9:
        vals.append(round(n, 2))
        n += 0.05
    return vals


def _plateau_tol(h_root: float, h_mid: float) -> float:
    return max(0.001, 0.0005 * abs(h_root - h_mid))


def _root_station(pts: list[tuple[float, float]], h_max: float, tol: float) -> float:
    xs = sorted(x for x, h in pts if abs(h - h_max) <= tol)
    if not xs:
        return next(x for x, h in pts if h == h_max)
    dxs = [pts[i + 1][0] - pts[i][0] for i in range(len(pts) - 1)]
    dxs = [d for d in dxs if d > 1e-9]
    gap = 1.5 * (sorted(dxs)[len(dxs) // 2] if dxs else 1.0)
    clusters: list[list[float]] = [[xs[0]]]
    for x in xs[1:]:
        if x - clusters[-1][-1] <= gap + 1e-9:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    best = max(clusters, key=len)
    return 0.5 * (best[0] + best[-1])


def _fit_height_exponent(
    profile: list[tuple[float, float]], L: float | None
) -> tuple[float | None, dict[str, Any]]:
    detail: dict[str, Any] = {}
    if L is None or L <= 0:
        return None, {"issue": "L 缺失"}
    if len(profile) < 5:
        return None, {"issue": f"数据点不足({len(profile)} < 5)"}
    by_x: dict[float, list[float]] = {}
    for x, h in profile:
        by_x.setdefault(round(x, 3), []).append(h)
    pts = sorted(((x, sum(hs) / len(hs)) for x, hs in by_x.items()), key=lambda p: p[0])
    if len(pts) < 5:
        return None, {"issue": "去重后数据点不足"}
    h_max, h_min = max(h for _, h in pts), min(h for _, h in pts)
    if h_max <= h_min + 0.01:
        return None, {"issue": "非变截面(h_max ≈ h_min)"}
    eps = _plateau_tol(h_max, h_min)
    x_root = _root_station(pts, h_max, eps)
    half_l = L / 2.0
    left = [(x, h) for x, h in pts if x <= x_root]
    right = [(x, h) for x, h in pts if x >= x_root]
    if len(right) >= len(left):
        half_pts = [(x - x_root, h) for x, h in right]
    else:
        half_pts = [(x_root - x, h) for x, h in left]
    half_pts = [(s, h) for s, h in half_pts if 0 <= s <= half_l + 1.0]
    half_pts.sort(key=lambda p: p[0])
    if len(half_pts) < 5:
        return None, {"issue": "半跨数据点不足"}
    x_h = 0.0
    for s, h in half_pts:
        if abs(h - h_max) <= eps:
            x_h = s
        else:
            break
    runs: list[tuple[float, float]] = []
    run_start = run_end = None
    for s, h in half_pts:
        if abs(h - h_min) <= eps:
            if run_start is None:
                run_start = s
            run_end = s
        elif run_start is not None:
            runs.append((run_start, run_end))
            run_start = None
    if run_start is not None:
        runs.append((run_start, run_end))
    best_run = max(runs, key=lambda r: r[1] - r[0]) if runs else None
    curve_end_s = best_run[0] if best_run else half_pts[-1][0]
    if curve_end_s <= x_h + 0.5:
        return None, {"issue": f"变化段长度非正(X_H={x_h}, end={curve_end_s})"}
    var_points = [(s, h) for s, h in half_pts if x_h < s < curve_end_s]
    if len(var_points) < 3:
        return None, {"issue": f"变化段内点不足({len(var_points)} < 3)"}
    root_hs = [h for s, h in half_pts if s <= x_h + 1e-9]
    if best_run is not None:
        mid_hs = [h for s, h in half_pts if best_run[0] - 1e-9 <= s <= best_run[1] + 1e-9]
    else:
        mid_hs = [h for s, h in half_pts if s >= curve_end_s - 1e-9]
    h_root = sum(root_hs) / len(root_hs) if root_hs else h_max
    h_mid = sum(mid_hs) / len(mid_hs) if mid_hs else h_min
    span = curve_end_s - x_h
    best_n = None
    best_rmse = best_mae = float("inf")
    for n in _candidate_n_values():
        sq = abs_err = 0.0
        ok = 0
        for s, h in var_points:
            u = (curve_end_s - s) / span
            if not (0.0 < u < 1.0):
                continue
            d = h - (h_mid + (h_root - h_mid) * (u**n))
            sq += d * d
            abs_err += abs(d)
            ok += 1
        if ok < 3:
            continue
        rmse = math.sqrt(sq / ok)
        mae = abs_err / ok
        if rmse < best_rmse - 1e-12 or (
            abs(rmse - best_rmse) <= 1e-12 and best_n is not None and n < best_n
        ):
            best_rmse, best_mae, best_n = rmse, mae, n
    if best_n is None:
        return None, {"issue": "曲线匹配无有效候选"}
    detail.update(
        {
            "method": "curve_match",
            "h_root": round(h_root, 4),
            "h_mid": round(h_mid, 4),
            "X_H": round(x_h, 4),
            "curve_end_x": round(curve_end_s, 4),
            "n_H": round(best_n, 4),
            "rmse_m": round(best_rmse, 5),
            "mae_m": round(best_mae, 5),
            "var_points": len(var_points),
            "x_root": round(x_root, 4),
            "plateau_tol_m": round(eps, 5),
        }
    )
    return best_n, detail


# ──────────────────────────────────────────────
# 钢束线形
# ──────────────────────────────────────────────


def _deflection(
    p0: tuple[float, ...], p1: tuple[float, ...], p2: tuple[float, ...]
) -> float:
    u = [b - a for a, b in zip(p0, p1)]
    w = [b - a for a, b in zip(p1, p2)]
    nu, nw = math.hypot(*u), math.hypot(*w)
    if nu < 1e-9 or nw < 1e-9:
        return 0.0
    cos = max(-1.0, min(1.0, sum(x * y for x, y in zip(u, w)) / (nu * nw)))
    return math.acos(cos)


_KINK = math.radians(0.5)
_BEND = math.radians(2.0)


def curve_geometry(curve: dict[str, Any]) -> dict[str, Any] | None:
    """一条钢束线形：最小曲率半径、两端锚下直线段、是否全直。"""
    raw = curve.get("pts") or []
    if len(raw) < 2:
        return None
    pts = [tuple(p[:-1]) for p in raw]
    radii = [p[-1] for p in raw]
    angles = [0.0] + [
        _deflection(pts[i - 1], pts[i], pts[i + 1]) for i in range(1, len(pts) - 1)
    ] + [0.0]
    bends = [i for i in range(1, len(pts) - 1) if angles[i] > _KINK]
    if not bends:
        return {"straight": True}

    def tangent(i: int) -> float:
        return radii[i] * math.tan(angles[i] / 2.0) if angles[i] > _KINK else 0.0

    def run(order: list[int]) -> float:
        length = 0.0
        for a, b in zip(order, order[1:]):
            length += math.dist(pts[a], pts[b])
            if angles[b] > _KINK:
                return length - tangent(b)
        return length

    idx = list(range(len(pts)))
    return {
        "straight": False,
        "min_radius": min((radii[i] for i in bends if angles[i] > _BEND), default=None),
        "anchor_straight": (run(idx), run(idx[::-1])),
    }


def shape_geometry(
    shape: dict[str, Any], curves: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    """钢束形状 → 线形几何；ARC2D 的平弯/竖弯取都直的那段（较短者）。"""
    geos = [
        g
        for g in (curve_geometry(curves[n]) for n in shape.get("curves", []) if n in curves)
        if g
    ]
    if not geos:
        return None
    bent = [g for g in geos if not g["straight"]]
    if not bent:
        return {"straight": True}
    return {
        "straight": False,
        "min_radius": min(
            (g["min_radius"] for g in bent if g["min_radius"] is not None), default=None
        ),
        "anchor_straight": (
            min(g["anchor_straight"][0] for g in bent),
            min(g["anchor_straight"][1] for g in bent),
        ),
    }


def tension_ages(stages: dict[int, dict[str, Any]], pst_lcs: set[str]) -> list[float]:
    """每个张拉阶段的梁体龄期。"""
    order = sorted(stages)
    ages: list[float] = []
    last: tuple[int, float] | None = None
    for pos, no in enumerate(order):
        st = stages[no]
        act_ages = [
            e["age"] for e in st["elements"] if e.get("activated") and e.get("age")
        ]
        if act_ages:
            last = (pos, min(act_ages))
        names = {c["name"] for c in st["loadcases"] if c.get("activated")}
        if names & pst_lcs and last is not None:
            a_pos, age = last
            elapsed = sum(
                (stages[order[k]].get("duration") or 0.0) for k in range(a_pos, pos)
            )
            ages.append(age + elapsed)
    return ages


# ──────────────────────────────────────────────
# 建模参数测量
# ──────────────────────────────────────────────


def _rank(rows: list[list[float]]) -> int:
    rows, r = [list(x) for x in rows], 0
    for col in range(6):
        piv = max(range(r, len(rows)), key=lambda i: abs(rows[i][col]), default=None)
        if piv is None or abs(rows[piv][col]) < 1e-6:
            continue
        rows[r], rows[piv] = rows[piv], rows[r]
        for i in range(len(rows)):
            if i != r:
                f = rows[i][col] / rows[r][col]
                rows[i] = [a - f * b for a, b in zip(rows[i], rows[r])]
        r += 1
    return r


def _active_boundaries(model: Model) -> set[int]:
    active = set(model.boundaries)
    if any(st.get("boundaries") for st in model.stages.values()):
        active = set()
        for st in model.stages.values():
            for item in st.get("boundaries") or []:
                ids = set(model.boundary_groups.get(item["group"], []))
                active = active | ids if item["activated"] else active - ids
    return active


def support_constraints(model: Model) -> dict[str, Any]:
    """成桥阶段生效支座的约束矩阵秩与各节点约束自由度。"""
    fixed: dict[int, set[int]] = {}
    for no in _active_boundaries(model):
        b = model.boundaries.get(no) or {}
        dofs = b.get("dofs")
        if not dofs:
            continue
        for n in b.get("nodes") or []:
            fixed.setdefault(n, set()).update(i for i, f in enumerate(dofs) if f)
    rows = []
    for n, dofs in fixed.items():
        node = model.nodes.get(n)
        if node is None:
            continue
        x, y, z = node
        trans = ([1, 0, 0, 0, z, -y], [0, 1, 0, -z, 0, x], [0, 0, 1, y, -x, 0])
        rows += [trans[i] if i < 3 else [float(k == i) for k in range(6)] for i in dofs]
    return {
        "rank": _rank(rows) if rows else 0,
        "support_nodes": sorted(fixed),
        "fixed_dofs": {n: sorted(d) for n, d in sorted(fixed.items())},
    }


def _entity(item: dict[str, Any]) -> int | None:
    """荷载作用的单元 / 节点编号（没有编号的荷载返回 None）。"""
    entity = item["raw"].get("entity")
    if isinstance(entity, bool):
        return None
    if isinstance(entity, int):
        return entity
    if isinstance(entity, float) and entity.is_integer():
        return int(entity)
    return None


def _line_kn(raw: dict[str, Any]) -> float:
    """线荷载竖向集度（kN/m）：I、J 两端 dFZI / dFZJ 取平均；DISTRB 取各控制点 Fz 平均。"""
    points = raw.get("points")
    if points:  # 每点 9 个：3 个偏移、Fx Fy Fz、Mx My Mz
        return abs(sum(_num_or0(v) for v in points[5::9]) / len(points[5::9])) / 1000
    fzi = abs(_num_or0(raw.get("fz_i")))
    fzj = abs(_num_or0(raw.get("fz_j", raw.get("fz_i"))))
    return (fzi + fzj) / 2 / 1000


def line_load_cases(loads: list[dict[str, Any]], *keys: str) -> dict[str, float]:
    for key in keys:
        cases: dict[str, float] = {}
        for item in loads:
            if item["type"] not in ("LINE", "BLINE", "DISTRB") or not isinstance(item["lc"], str) or key not in item["lc"]:
                continue
            cases[item["lc"]] = max(cases.get(item["lc"], 0.0), _line_kn(item["raw"]))
        if cases:
            return cases
    return {}


_NOT_SELF_WEIGHT = ("二期", "铺装", "护栏", "栏杆", "防撞", "管线", "人群", "挂篮", "湿重", "吊架", "风")


def _line_self_weight(model: Model, elem_lengths: dict[int, float]) -> dict[str, float] | None:
    """用线荷载代替 GRAVITY 施加的主梁自重：折算重度（kN/m³）和覆盖的梁长比例。"""
    weight: dict[int, float] = {}
    for item in model.loads:
        lc = str(item["lc"])
        kind = str((model.load_cases.get(item["lc"]) or {}).get("type") or "").upper()
        if item["type"] not in ("LINE", "BLINE", "DISTRB") or kind != "CS" or any(k in lc for k in _NOT_SELF_WEIGHT):
            continue
        no = _entity(item)
        weight[no] = weight.get(no, 0.0) + _line_kn(item["raw"])
    total_len = covered = volume = force = 0.0
    for e, _, length in girder_segments(model):
        areas = [section_area(model.sections[s]) for s in (e["sec1"], e["sec2"]) if s in model.sections]
        if not areas or None in areas:
            return None
        total_len += length
        if weight.get(e["no"]):
            covered += length
            volume += sum(areas) / len(areas) * length
            force += weight[e["no"]] * length
    return {"unit_weight_kn_m3": force / volume, "coverage": covered / total_len} if volume else None


def _gradient_profiles(loads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """竖向梯度温度：每条 GTEMP 的 T1（顶面）与 0.1 m 处 T2。"""
    out = []
    for item in loads:
        if item["type"] != "GTEMP":
            continue
        raw = item["raw"]
        count = _int(raw.get("num"))
        values = raw.get("param") or []
        if not count:
            continue
        segs = [values[5 * i : 5 * i + 5] for i in range(count)]
        if not segs or not all(
            len(s) == 5 and all(_num(x) is not None for x in s) for s in segs
        ):
            continue
        pts = sorted(
            {(round(float(s[1]), 3), s[2]) for s in segs}
            | {(round(float(s[3]), 3), s[4]) for s in segs},
            key=lambda p: p[0],
            reverse=True,
        )
        top, t1 = pts[0]
        t2 = next((t for z, t in pts if abs(top - z - 0.1) < 1e-3), None)
        out.append(
            {
                "lc": item["lc"],
                "T1": t1,
                "T2": t2,
                "sign": 1 if t1 > 0 else -0.5,
                # T、ST 从梁顶量，向下为负；写成正值，温度就加到了梁顶以上
                "above_top": str(raw.get("g_temp_type")).upper() in ("T", "ST") and top > 1e-6,
                "top_z": top,
                "bottom_z": pts[-1][0],
                "bottom_t": pts[-1][1],
            }
        )
    return out


def _stirrup_rows(
    model: Model,
    beams: list[dict[str, Any]],
    gsecs: dict[int, dict[str, Any]],
    support_xs: list[float],
    materials: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    """箍筋布置测量：支座区、间距、面积、反算直径。"""
    rows, seen = [], set()
    for b in beams:
        no = b["nSec1"]
        sec = gsecs.get(no)
        if sec is None:
            continue
        near = bool(support_xs) and min(abs(_beam_mid_x(b, model.nodes) - v) for v in support_xs) <= sec.get("h", 0)
        for st in (model.rebar.get(no) or {}).get("stirrup", []):
            if (no, near) in seen or not st.get("interval") or not st.get("area"):
                continue
            seen.add((no, near))
            n_web = web_count(sec)
            diameter = 2 * math.sqrt(st["area"] / (2 * n_web) / math.pi) * 1000
            rows.append(
                {
                    "section": no,
                    "name": _label(no, sec),
                    "support_zone": near,
                    "interval": st["interval"],
                    "area": st["area"],
                    "n_webs": n_web,
                    "diameter_mm": round(diameter, 3),
                    "material": st.get("mat"),
                    "grade": (materials.get(st.get("mat")) or {}).get("grade", ""),
                }
            )
    return rows


def girder_segments(model: Model) -> list[tuple[dict[str, Any], float, float]]:
    """按模型顺序返回主梁单元、其中点 X 坐标及空间长度（m）。"""
    sections = {s["no"] for s in main_sections(model)}
    segments = []
    for e in model.elements:
        if e["type"] != "BEAM3D" or e["sec1"] not in sections:
            continue
        a, b = model.nodes.get(e["node1"]), model.nodes.get(e["node2"])
        if a and b:
            segments.append((e, (a[0] + b[0]) / 2, math.dist(a, b)))
    return segments


def _beam_mid_x(b: dict[str, Any], nodes: dict[int, tuple[float, float, float]]) -> float:
    n1, n2 = nodes.get(b["node1"]), nodes.get(b["node2"])
    return 0.5 * (n1[0] + n2[0]) if n1 and n2 else 0.0


# ──────────────────────────────────────────────
# 主入口
# ──────────────────────────────────────────────


def quantities(model: Model, *, fallback_span: float | None = None) -> dict[str, Any]:
    """算出一个模型的全部构造量。

    Args:
        model: :func:`pyosis.read_model` 返回的 :class:`Model`。
        fallback_span: 仅当无法从几何识别主跨时使用的跨径（m）。

    Returns:
        dict。键名与 OSIS 构造评分的旧提取结果兼容（``L``、``H_root``、
        ``T_mid``、``support_xs``、``span_lengths``、``section_area_avg``、
        ``pst_steel_kg_per_m`` 等），另有一些直接可读的测量项：

        - ``deck_width`` / ``cantilever_width`` / ``plate_clear_span`` / ``web_clear_h``
        - ``n_webs`` / ``tw_total`` / ``support_tw`` / ``support_top``
        - ``root_section`` / ``mid_section`` / ``end_diaphragm``
        - ``tw_taper_runs`` / ``support_constraints`` / ``element_length``
        - ``stirrups`` / ``tendon_geometry`` / ``anchor_deformation``
        - ``relaxation_factors`` / ``two_end_tension_ratio``
        - ``self_weight_factor`` / ``pavement_load_kn_m2`` / ``guardrail_line_kn_m``
        - ``gradient_temperature`` / ``trans_reduction``
        - ``stage_durations`` / ``activation_ages`` / ``tension_ages``

    Examples:
        >>> from pyosis import quantities, read_model
        >>> q = quantities(read_model("bridge.out"))
        >>> q["span_lengths"], q["H_mid"]
        ([35.0, 62.0, 35.0], 2.6)
    """
    nodes = dict(model.nodes)
    beams = _beams(model)
    all_sections = list(model.sections.values())
    girder_sections = main_sections(model)

    h_values = [s["h"] for s in girder_sections if s["h"] is not None]
    tb_values = [s["tb"] for s in girder_sections if s["tb"] is not None]
    h_mid = min(h_values) if h_values else None
    h_root = max(h_values) if h_values else None
    t_mid = t_root = t_dia_root = None
    t_top_mid = t_top_root = tw_mid = tw_support = None
    if h_mid is not None:
        t_mid = next((s["tb"] for s in girder_sections if s["h"] == h_mid and s["tb"] is not None), None)
        t_top_mid = next((s["tt"] for s in girder_sections if s["h"] == h_mid and s["tt"] is not None), None)
        tw_mid = next((s["tw"] for s in girder_sections if s["h"] == h_mid and s["tw"] is not None), None)
    if h_root is not None:
        root_secs = [s for s in girder_sections if s["h"] == h_root]
        tb_r = [s["tb"] for s in root_secs if s["tb"] is not None]
        t_root = min(tb_r) if tb_r else None
        t_dia_root = max(tb_r) if tb_r else None
        tt_r = [s["tt"] for s in root_secs if s["tt"] is not None]
        t_top_root = max(tt_r) if tt_r else None
        web_r = [s["tw"] for s in root_secs if s["tw"] is not None]
        tw_support = max(web_r) if web_r else None
    if t_mid is None and tb_values:
        t_mid = min(tb_values)
    if t_root is None and tb_values:
        t_root = min(tb_values)
    if t_dia_root is None and tb_values:
        t_dia_root = max(tb_values)
    tt_values = [s["tt"] for s in girder_sections if s["tt"] is not None]
    if t_top_mid is None and tt_values:
        t_top_mid = min(tt_values)
    if t_top_root is None and tt_values:
        t_top_root = max(tt_values)
    tc_values = [
        v
        for s in girder_sections
        for v in (s.get("tc_l"), s.get("tc_r"))
        if v is not None
    ]
    flange_tip = round(sum(tc_values) / len(tc_values), 4) if tc_values else None

    height_profile = _build_height_profile(girder_sections, nodes, beams)
    thickness_profile = _build_thickness_profile(girder_sections, nodes, beams)
    if height_profile and thickness_profile and h_root is not None:
        h_max = max(h for _, h in height_profile)
        h_min = min(h for _, h in height_profile)
        eps = (h_max - h_min) * 0.005 if h_max > h_min else 0.01
        tb_map = {round(x, 4): tb for x, tb in thickness_profile}
        plateau_xs = {round(x, 4) for x, h in height_profile if abs(h - h_max) <= eps}
        plateau_tbs = [tb_map[x] for x in plateau_xs if x in tb_map]
        if plateau_tbs:
            t_root = min(plateau_tbs)
            t_dia_root = max(plateau_tbs)

    total_length = 0.0
    if nodes:
        xs = [x for x, _, _ in nodes.values()]
        if xs:
            total_length = max(xs) - min(xs)

    # 主梁可采用绝对高程和纵坡。按单元两端的主梁截面识别梁轴，兼容缺少关联信息的旧模型。
    gsecs = {s["no"]: s for s in girder_sections if s.get("no") is not None}
    axis_ids = {
        n for b in beams if b["nSec1"] in gsecs and b["nSec2"] in gsecs
        for n in (b["node1"], b["node2"]) if n in nodes
    }
    axis = [nodes[n] for n in axis_ids] or [xyz for xyz in nodes.values() if abs(xyz[1]) <= 0.5 and abs(xyz[2]) <= 0.5]
    rigid = _rigid_frame_geometry(model, axis, nodes, all_sections, beams)

    t_mid_sec, t_support_sec = _pick_girder_pair(girder_sections, "TGIRDER")
    box_mid_sec, box_support_sec = _pick_girder_pair(girder_sections, "SMALLBOX")
    slab_mid_sec, slab_support_sec = _pick_girder_pair(girder_sections, "HOLLOWSLAB")

    prefab_mid = t_mid_sec or box_mid_sec or slab_mid_sec
    prefab_support = t_support_sec or box_support_sec or slab_support_sec
    if prefab_mid and prefab_mid.get("tw") is not None:
        tw_mid = prefab_mid["tw"]
    if prefab_support and prefab_support.get("tw") is not None:
        tw_support = prefab_support["tw"]

    component_thickness_avg = None
    if model.component_thickness:
        vals = list(model.component_thickness.values())
        component_thickness_avg = sum(vals) / len(vals)
    beam_width = _beam_width_from_section(prefab_mid)
    void_ratio = _hollow_void_ratio(slab_mid_sec)
    stage_names = [model.stages[no].get("name") for no in sorted(model.stages)]
    girder_types = {(s.get("type") or "").upper() for s in girder_sections}
    area_type = (
        "TGIRDER" if "TGIRDER" in girder_types
        else "CONVENTIONALBOX" if girder_types & {"CONVENTIONALBOX", "CONVENTIONAL"}
        else "SMALLBOX" if "SMALLBOX" in girder_types
        else "HOLLOWSLAB" if "HOLLOWSLAB" in girder_types
        else "CUSTOM" if "CUSTOM" in girder_types
        else "TGIRDER"
    )
    section_area_avg = _avg_girder_section_area(all_sections, nodes, beams, area_type)
    if section_area_avg is not None and beam_width is not None and float(beam_width) > 1e-12:
        concrete_ratio = float(section_area_avg) / float(beam_width)
    else:
        concrete_ratio = component_thickness_avg
    if section_area_avg is None and beam_width is not None and component_thickness_avg is not None:
        section_area_avg = float(component_thickness_avg) * float(beam_width)

    elem_lengths, _ = _beam_element_lengths(nodes, beams)
    girder_length = _girder_total_length(girder_sections, nodes, beams)
    zero_block_lens = _zero_block_lengths(model.element_groups, nodes, beams)
    zero_block_len = (
        max(zero_block_lens, key=lambda x: max(9.0 - x, x - 14.0, 0.0))
        if zero_block_lens
        else None
    )
    pst_steel_kg_per_m = _pst_steel_kg_per_m(
        model, elem_lengths, model.element_groups, girder_length if girder_length > 1e-12 else None
    )
    pst_steel_ratio = (
        pst_steel_kg_per_m / section_area_avg
        if pst_steel_kg_per_m is not None
        and section_area_avg is not None
        and section_area_avg > 1e-12
        else None
    )

    curved = bool(nodes) and sum(1 for _, y, _ in nodes.values() if abs(y) > 0.5) * 2 > len(nodes)
    axis_xs = [x for x, _, _ in axis]
    bulk_limit = max(8, len(nodes) // 4)
    support_nodes = []
    for b in model.boundaries.values():
        ids = [n for n in (b.get("nodes") or []) if n in nodes]
        if ids and len(ids) <= bulk_limit:
            support_nodes.extend(ids)
    support_nodes = sorted(set(support_nodes))
    boundary_xs = _merge_xs([nodes[n][0] for n in support_nodes])
    support_xs_out = (
        _merge_xs([x for n, (x, y, z) in nodes.items() if n not in axis_ids and (abs(y) > 0.001 or abs(z) > 0.001)])
        if not curved
        else []
    )
    station_xs = support_xs_out if len(support_xs_out) >= 2 else boundary_xs
    plan_radius = None
    if curved:
        # 弯桥 x 不是桩号：按主梁弧长排桩号，支座取边界约束节点
        chainage, girder_arc = _girder_chainage(
            nodes, beams, {s["no"] for s in girder_sections if s.get("no") is not None}
        )
        station_xs = _merge_xs([chainage[n] for n in support_nodes if n in chainage])
        span_lengths = _span_lengths_from_xs(station_xs)
        design_total = round(girder_arc, 3) if girder_arc > 1.0 else None
        plan_radius = _plan_radius(nodes, beams, girder_sections)
    else:
        span_lengths, design_total = _design_spans_from_geometry(axis_xs, station_xs)
    L = _main_span_from_nodes(
        span_lengths,
        design_total if design_total is not None else total_length,
        main_span_from_piers=rigid.get("main_span"),
    )

    if L is None:
        L = fallback_span

    mid_sec = (
        min((s for s in gsecs.values() if s.get("h")), key=lambda s: s["h"])
        if gsecs
        else None
    )
    used_sec_nos = {b["nSec1"] for b in beams} | {b["nSec2"] for b in beams}
    root_candidates = [
        s
        for no, s in gsecs.items()
        if no in used_sec_nos
        and h_root is not None
        and s.get("h") is not None
        and abs(s["h"] - h_root) < 1e-3
        and s.get("tt")
        and not is_diaphragm(s)
    ]
    root_sec = min(root_candidates, key=lambda s: s["tt"]) if root_candidates else None
    support_tw = (
        root_sec.get("tw") if root_sec and root_sec.get("tw") else tw_support
    )
    support_top = root_sec["tt"] if root_sec else t_top_root

    # 腹板变宽过渡段
    runs: list[list[Any]] = []
    for b in sorted(beams, key=lambda t: _beam_mid_x(t, nodes)):
        s1, s2 = gsecs.get(b["nSec1"]), gsecs.get(b["nSec2"])
        if (
            not s1
            or not s2
            or s1.get("tw") is None
            or s2.get("tw") is None
            or is_diaphragm(s1)
            or is_diaphragm(s2)
        ):
            continue
        d = s2["tw"] - s1["tw"]
        if abs(d) <= 1e-4:
            continue
        n1, n2 = nodes.get(b["node1"]), nodes.get(b["node2"])
        if not n1 or not n2:
            continue
        length = math.dist(n1, n2)
        r = runs[-1] if runs else None
        if r and r[1] == b["node1"] and r[2] == (d > 0):
            r[1], r[3], r[4] = b["node2"], r[3] + length, r[4] + abs(d)
        else:
            runs.append([b["no"], b["node2"], d > 0, length, abs(d)])
    tw_taper_runs = [
        {
            "start_element": no,
            "length": round(length, 3),
            "delta": round(dw, 6),
            "widening": up,
        }
        for no, _, up, length, dw in runs
    ]

    # 梁端横隔板证据
    girder = [b for b in beams if b["nSec1"] in gsecs]
    beam_xs = [_beam_mid_x(b, nodes) for b in girder]
    end_diaphragm_sections, end_diaphragm_loads = [], []
    if beam_xs:
        x0, x1 = min(beam_xs), max(beam_xs)
        h_mid_val = mid_sec["h"] if mid_sec else 0.0
        for b, x in zip(girder, beam_xs):
            sec = gsecs.get(b["nSec1"])
            if sec and is_diaphragm(sec) and min(x - x0, x1 - x) <= sec.get("h", 0):
                end_diaphragm_sections.append(_label(b["nSec1"], sec))
        target_by_lc: dict[str, list[tuple[str, int]]] = {name: [] for name in model.load_cases}
        for item in model.loads:
            entity = _entity(item)
            if entity is not None:
                target_by_lc.setdefault(item["lc"], []).append((item["type"], entity))
        for lc, targets in target_by_lc.items():
            def at_end(kind: str, no: int) -> bool:
                if kind == "NFORCE":
                    return no in nodes and min(nodes[no][0] - x0, x1 - nodes[no][0]) <= h_mid_val + 1e-6
                ex = {b["no"]: x for b, x in zip(girder, beam_xs)}
                return no in ex and min(ex[no] - x0, x1 - ex[no]) <= h_mid_val + 1e-6

            if "端横" in lc or (
                ("横梁" in lc or "横隔" in lc) and any(at_end(k, no) for k, no in targets)
            ):
                end_diaphragm_loads.append(lc)
    end_diaphragm = {
        "present": bool(end_diaphragm_sections or end_diaphragm_loads),
        "sections": end_diaphragm_sections,
        "loadcases": end_diaphragm_loads,
    }

    # 钢束几何
    mats = model.materials
    tendon_geometry = {}
    for name, shape in model.tendon_shapes.items():
        geo = shape_geometry(shape, model.curves)
        if geo is not None:
            tendon_geometry[name] = geo
    anchor_deformation = {
        name: list(p["anchor"])
        for name, p in model.tendon_props.items()
        if p.get("anchor")
    }
    relaxation_factors = {
        name: p["relax"] for name, p in model.tendon_props.items() if p.get("relax") is not None
    }
    both = [
        (p["shape"], min(p["beg"], p["end"]) / max(p["beg"], p["end"]))
        for p in model.pst
        if p.get("mode") == "BOTH" and p.get("beg") and p.get("end")
    ]
    two_end_tension_ratio = min((v for _, v in both), default=None)

    grav = [
        abs(_num_or0(item["raw"].get("z_coeff")))
        for item in model.loads
        if item["type"] == "GRAVITY"
    ]
    self_weight_factor = max(grav) if grav else None

    widths = [
        s["bt_l"] + s["bt_r"]
        for s in gsecs.values()
        if s.get("bt_l") and s.get("bt_r")
    ]
    pavement = line_load_cases(model.loads, "铺装")
    if not pavement:
        pavement = line_load_cases(model.loads, "二期")
    width = max(widths) if widths else (
        (mid_sec.get("bt_l", 0) or 0) + (mid_sec.get("bt_r", 0) or 0)
        if mid_sec and mid_sec.get("bt_l") and mid_sec.get("bt_r")
        else beam_width
    )
    pavement_load = (
        sum(pavement.values()) / width if pavement and width and width > 1e-12 else None
    )
    rail = line_load_cases(model.loads, "护栏")
    guardrail_line = min(rail.values()) if rail else None

    stages = model.stages
    stage_durations = [
        {
            "no": no,
            "name": stages[no].get("name") or str(no),
            "duration": stages[no].get("duration") or 0.0,
        }
        for no in sorted(stages)
    ]
    activation_ages = [
        {"stage": no, "group": e["group"], "age": e.get("age"), "activated": e.get("activated", True)}
        for no in sorted(stages)
        for e in stages[no].get("elements") or []
    ]
    ages = tension_ages(stages, {p.get("lc") for p in model.pst})

    constraints = support_constraints(model)
    if beams:
        max_elem = max(({"no": b["no"], "length": round(elem_lengths.get(b["no"], 0.0), 3)} for b in beams), key=lambda x: x["length"])
        element_length = max_elem
    else:
        element_length = None

    stirrups = _stirrup_rows(model, beams, gsecs, station_xs or support_xs_out, mats)

    return {
        "bridge_type": None,
        "is_continuous": None,
        "is_prestressed": None,
        "L": L,
        "H_root": h_root,
        "H_mid": h_mid,
        "T_root": t_root,
        "T_dia_root": t_dia_root,
        "T_mid": t_mid,
        "T_top_mid": t_top_mid,
        "T_top_root": t_top_root,
        "tw_mid": tw_mid,
        "tw_support": tw_support,
        "flange_tip": flange_tip,
        "t_girder_mid": t_mid_sec,
        "t_girder_support": t_support_sec,
        "small_box_mid": box_mid_sec,
        "small_box_support": box_support_sec,
        "hollow_slab_mid": slab_mid_sec,
        "hollow_slab_support": slab_support_sec,
        "concrete_ratio": None if concrete_ratio is None else round(float(concrete_ratio), 4),
        "component_thickness_avg": None if component_thickness_avg is None else round(float(component_thickness_avg), 4),
        "beam_width": beam_width,
        "section_area_avg": None if section_area_avg is None else round(section_area_avg, 4),
        "pst_steel_kg_per_m": None if pst_steel_kg_per_m is None else round(pst_steel_kg_per_m, 4),
        "pst_steel_ratio": None if pst_steel_ratio is None else round(pst_steel_ratio, 3),
        "void_ratio": void_ratio,
        "stage_names": stage_names,
        "total_length": total_length,
        "has_vertical_tendon": _has_vertical_tendon(
            model, L, station_xs or support_xs_out, nodes, beams
        ),
        "has_prestress": bool(model.pst),
        "heights": sorted(h_values, reverse=True),
        "thicknesses": sorted(tb_values, reverse=True),
        "thickness_profile": [list(p) for p in thickness_profile],
        "section_count": len(all_sections),
        "girder_section_count": len(girder_sections),
        "section_types": sorted({s["type"] for s in all_sections if s["type"]}),
        "node_count": len(model.nodes),
        "element_count": len(model.elements),
        "boundary_count": len(model.boundaries),
        "stage_count": len(stages),
        "support_xs": station_xs or support_xs_out,
        "height_profile": [list(p) for p in height_profile],
        "side_spans": rigid.get("side_spans"),
        "main_span_from_nodes": rigid.get("main_span"),
        "pier_heights": rigid.get("pier_heights"),
        "pier_source": rigid.get("pier_source"),
        "span_lengths": span_lengths or None,
        "concrete_grade": _concrete_grade(model),
        "zero_block_len": zero_block_len,
        "zero_block_lens": zero_block_lens,
        "load_targets": _load_targets(model),
        "plan_radius": plan_radius,
        "height_exponent": _fit_height_exponent(height_profile, L)[0],
        "deck_width": (
            mid_sec["bt_l"] + mid_sec["bt_r"]
            if mid_sec and mid_sec.get("bt_l") and mid_sec.get("bt_r")
            else beam_width
        ),
        "cantilever_width": (
            min(v for v in (mid_sec.get("bc_l"), mid_sec.get("bc_r")) if v)
            if mid_sec and any(mid_sec.get(k) for k in ("bc_l", "bc_r"))
            else None
        ),
        "plate_clear_span": plate_clear_span(mid_sec) if mid_sec else None,
        "web_clear_h": web_clear_height(mid_sec) if mid_sec else None,
        "n_webs": web_count(mid_sec) if mid_sec else None,
        "tw_total": web_total_width(mid_sec) if mid_sec else None,
        "mid_section": _label(mid_sec["no"], mid_sec) if mid_sec else None,
        "root_section": _label(root_sec["no"], root_sec) if root_sec else None,
        "support_tw": support_tw,
        "support_top": support_top,
        "end_diaphragm": end_diaphragm,
        "tw_taper_runs": tw_taper_runs,
        "support_constraints": constraints,
        "element_length": element_length,
        "stirrups": stirrups,
        "tendon_geometry": tendon_geometry,
        "anchor_deformation": anchor_deformation,
        "relaxation_factors": relaxation_factors,
        "two_end_tension_ratio": two_end_tension_ratio,
        "self_weight_factor": self_weight_factor,
        "line_self_weight": _line_self_weight(model, elem_lengths),
        "pavement_load_kn_m2": pavement_load,
        "guardrail_line_kn_m": guardrail_line,
        "gradient_temperature": _gradient_profiles(model.loads),
        "trans_reduction": model.trans_reduction,
        "live_max_lanes": model.live_max_lanes,
        "stage_durations": stage_durations,
        "activation_ages": activation_ages,
        "tension_ages": ages,
    }


def concrete_grades(model: Model) -> dict[int, int]:
    """混凝土材料号 → 强度等级数值，例如 C55 返回 55。"""
    grades: dict[int, int] = {}
    for no, m in model.materials.items():
        if (m.get("kind") or "").upper() != "CONC":
            continue
        grade = m.get("grade") or m.get("name") or ""
        if isinstance(grade, str):
            match = re.fullmatch(r"C(\d+)", grade.strip())
            if match:
                grades[no] = int(match.group(1))
    return grades


def _concrete_grade(model: Model) -> int | None:
    """主梁混凝土等级：主梁单元(按几何认，同 girder_elements)用得最多的混凝土；认不出主梁时优先取实际用量最多的混凝土等级。"""
    from ..result.mechanics import girder_elements

    grades = concrete_grades(model)
    if not grades:
        return None
    beams = _beams(model)
    girder, _ = girder_elements([[no, *xyz] for no, xyz in model.nodes.items()], beams)
    used = Counter(b["mat"] for b in beams if b["no"] in girder and b["mat"] in grades)
    if not used:
        used = Counter(b["mat"] for b in beams if b["mat"] in grades)
    return grades[used.most_common(1)[0][0]] if used else max(grades.values())


def _load_targets(model: Model) -> dict[str, list[list[Any]]]:
    """工况名 → [[荷载类型, 作用的单元/节点号], ...]。"""
    out: dict[str, list[list[Any]]] = {name: [] for name in model.load_cases}
    for item in model.loads:
        entity = _entity(item)
        if entity is not None:
            out.setdefault(item["lc"], []).append([item["type"], entity])
    return out


# ──────────────────────────────────────────────
# 显示列表
# ──────────────────────────────────────────────

_PARAMS = (
    ("总体布置", "主跨", "L", "m", 1),
    ("总体布置", "全联总长", "total_length", "m", 1),
    ("总体布置", "零号块长度", "zero_block_len", "m", 1),
    ("总体布置", "平曲线半径", "plan_radius", "m", 1),
    ("总体布置", "施工阶段数", "stage_count", "", 1),
    ("截面尺寸", "根部梁高", "H_root", "m", 1),
    ("截面尺寸", "跨中梁高", "H_mid", "m", 1),
    ("截面尺寸", "跨中顶板厚", "T_top_mid", "mm", 1000),
    ("截面尺寸", "支点顶板厚", "T_top_root", "mm", 1000),
    ("截面尺寸", "跨中底板厚", "T_mid", "mm", 1000),
    ("截面尺寸", "根部底板厚", "T_root", "mm", 1000),
    ("截面尺寸", "跨中腹板厚", "tw_mid", "mm", 1000),
    ("截面尺寸", "支点腹板厚", "tw_support", "mm", 1000),
    ("截面尺寸", "翼缘端部厚", "flange_tip", "mm", 1000),
    ("截面尺寸", "梁宽", "beam_width", "m", 1),
    ("材料配筋", "主梁混凝土等级", "concrete_grade", "", 1),
    ("用量经济", "混凝土折算厚度", "concrete_ratio", "m³/m²", 1),
    ("用量经济", "平均截面面积", "section_area_avg", "m²", 1),
    ("用量经济", "纵向预应力钢材", "pst_steel_kg_per_m", "kg/m", 1),
    ("用量经济", "纵向预应力钢材单位混凝土用量", "pst_steel_ratio", "kg/m³", 1),
    ("用量经济", "空心率", "void_ratio", "", 1),
    ("模型规模", "节点数", "node_count", "", 1),
    ("模型规模", "单元数", "element_count", "", 1),
    ("模型规模", "边界数", "boundary_count", "", 1),
    ("模型规模", "截面数", "section_count", "", 1),
)
_SECTION_KEYS = (
    ("h", "梁高"),
    ("tt", "顶板厚"),
    ("tt1", "翼板中央厚"),
    ("tt2", "翼板根部厚"),
    ("tb", "底板厚"),
    ("tw", "腹板厚"),
    ("bh", "马蹄宽"),
    ("hh", "马蹄高"),
    ("bm", "半梁宽"),
    ("bc", "湿接缝半宽"),
    ("bs", "板宽"),
)
_SECTIONS = (
    ("t_girder_mid", "跨中"),
    ("t_girder_support", "支点"),
    ("small_box_mid", "跨中"),
    ("small_box_support", "支点"),
    ("hollow_slab_mid", "跨中"),
    ("hollow_slab_support", "支点"),
)


def _round(v: Any) -> Any:
    return round(v, 4) if isinstance(v, float) else v


def snapshot(model: Model) -> list[dict[str, Any]]:
    """面向界面/AI 的构造量列表：``[{group, name, value, unit}]``。"""
    params = quantities(model)
    rows: list[dict[str, Any]] = []
    for cat, name, key, unit, k in _PARAMS:
        v = params.get(key)
        if key == "concrete_grade" and isinstance(v, int):
            rows.append({"group": cat, "name": name, "value": f"C{v}", "unit": ""})  # 等级写成 C55，不是 55 C
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            rows.append({"group": cat, "name": name, "value": _round(v * k), "unit": unit})
    if spans := params.get("span_lengths"):
        rows.insert(
            0,
            {
                "group": "总体布置",
                "name": "跨径组合",
                "value": "+".join(f"{s:g}" for s in spans),
                "unit": "m",
            },
        )
    if piers := params.get("pier_heights"):
        rows.append(
            {
                "group": "总体布置",
                "name": "墩高",
                "value": "/".join(f"{h:g}" for h in piers),
                "unit": "m",
            }
        )
    for key, where in _SECTIONS:
        sec = params.get(key) or {}
        for field, name in _SECTION_KEYS:
            v = sec.get(field)
            if isinstance(v, (int, float)) and v:
                unit, k = ("m", 1) if field in ("h", "bm", "bc", "bs") else ("mm", 1000)
                rows.append({"group": "截面尺寸", "name": f"{where}{name}", "value": _round(v * k), "unit": unit})
    return rows
