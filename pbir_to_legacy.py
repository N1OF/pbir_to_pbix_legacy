#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Experimental PBIR to legacy PBIX converter for Power BI Report Server.

Extract the entire source PBIX as a ZIP into a directory first.
Usage: python3 pbir_to_legacy.py <extracted_pbix_folder> <new_output.pbix>

Page-level filters and visual interactions require manual review and restoration.
"""
import json
import os
import sys
import zipfile

DATA_TYPE_MAP = {
    "String": 0, "Int64": 1, "Double": 3, "Decimal": 3, "DateTime": 4,
    "Boolean": 5, "Date": 4,
}

DISPLAY_OPTION_MAP = {"FitToPage": 1, "FitToWidth": 2, "ActualSize": 0}
VISIBILITY_MAP = {"Visible": 0, "HiddenInViewMode": 1,
                  "HiddenInMobileView": 1, "AlwaysHidden": 2}
HOWCREATED_MAP = {"User": 0, "System": 1}


def load_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- fields ----

def entity_key(src):
    return (src.get("Entity"), src.get("Schema"))


def rewrite_sources(node, alias_map):
    if isinstance(node, dict):
        src = node.get("SourceRef")
        if isinstance(src, dict) and "Entity" in src:
            alias = alias_map[entity_key(src)]
            return dict(node, SourceRef={"Source": alias})
        return {k: rewrite_sources(v, alias_map) for k, v in node.items()}
    if isinstance(node, list):
        return [rewrite_sources(v, alias_map) for v in node]
    return node


def sort_entries(sort_def):
    if isinstance(sort_def, dict):
        return sort_def.get("sort") or []
    return []


def collect_entities(qs, sort_def, alias_map):
    def visit(node):
        if isinstance(node, dict):
            src = node.get("SourceRef")
            if isinstance(src, dict) and "Entity" in src:
                key = entity_key(src)
                if key not in alias_map:
                    alias_map[key] = f"e{len(alias_map)}"

            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    for role in (qs or {}).values():
        for projection in (role or {}).get("projections", []):
            visit(projection.get("field"))

    for entry in sort_entries(sort_def):
        visit(entry.get("field"))


def build_prototype_query(qs, sort_def, alias_map):
    froms = []
    for (entity, schema), alias in alias_map.items():
        f = {"Name": alias, "Entity": entity, "Type": 0}
        if schema == "extension":
            f["Schema"] = "extension"
        froms.append(f)

    selects, seen = [], set()

    def select_entry(field, name, native):
        for kind, kind_obj in field.items():
            if isinstance(kind_obj, dict) and kind in (
                "Column", "Measure", "Aggregation", "HierarchyLevel",
            ):
                entry = dict(rewrite_sources({kind: kind_obj}, alias_map))
                entry["Name"] = name
                if native:
                    entry["NativeReferenceName"] = native
                return entry
        return None

    for roleobj in (qs or {}).values():
        for p in (roleobj or {}).get("projections", []):
            field = p.get("field") or {}
            qref = p.get("queryRef")
            if not qref or qref in seen:
                continue
            seen.add(qref)
            entry = select_entry(field, qref, p.get("nativeQueryRef"))
            if entry is not None:
                selects.append(entry)

    order_by = []
    for s in sort_entries(sort_def):
        direction = s.get("direction")
        field = s.get("field") or {}
        expr = None
        for kind, kind_obj in field.items():
            if isinstance(kind_obj, dict):
                expr = rewrite_sources({kind: kind_obj}, alias_map)
                break
        if expr is not None:
            order_by.append({
                "Direction": 2 if direction == "Descending" else 1,
                "Expression": expr,
            })

    pq = {"Version": 2, "From": froms}
    if selects:
        pq["Select"] = selects
    if order_by:
        pq["OrderBy"] = order_by
    if not froms and not selects and not order_by:
        return None
    return pq


# --------------------------------------------------------------- visuals ----

def build_projections(qs):
    projections, used = {}, set()
    for role, roleobj in (qs or {}).items():
        items = []
        for p in (roleobj or {}).get("projections", []):
            qref = p.get("queryRef")
            if not qref:
                continue
            item = {"queryRef": qref}
            if p.get("active"):
                item["active"] = True
            for extra in ("displayName", "crossFilter", "format"):
                if p.get(extra):
                    item[extra] = p[extra]
            items.append(item)
        if items:
            projections[role] = items
    return projections


def build_single_visual(pvis, alias_map):
    q = pvis.get("query") or {}
    qs = q.get("queryState") or {}
    sort_def = q.get("sortDefinition")
    sv = {"visualType": pvis.get("visualType")}
    pq = build_prototype_query(qs, sort_def, alias_map)
    if pq is not None:
        sv["prototypeQuery"] = pq
    proj = build_projections(qs)
    if proj:
        sv["projections"] = proj
    if sort_entries(sort_def):
        sv["hasDefaultSort"] = bool(sort_def.get("isDefaultSort", True))
    if pvis.get("visualContainerObjects"):
        sv["vcObjects"] = pvis["visualContainerObjects"]
    sv["objects"] = pvis.get("objects") or {}
    if "drillFilterOtherVisuals" in pvis:
        sv["drillFilterOtherVisuals"] = pvis["drillFilterOtherVisuals"]
    return sv


def build_visual_config(v, alias_map):
    cfg = {
        "name": v["name"],
        "layouts": [{
            "id": 0,
            "position": {k: v["position"][k] for k in
                         ("x", "y", "z", "width", "height", "tabOrder")
                         if k in v["position"]},
        }],
    }
    if "visualGroup" in v:
        d = v["visualGroup"].get("displayName", "")
        inner = {"displayName": d}
        gm = v["visualGroup"].get("groupMode")
        if gm:
            inner["groupMode"] = 0 if gm == "ScaleMode" else 1
        grp = {"displayName": d, "visualGroup": inner}
        if v["visualGroup"].get("objects"):
            grp["objects"] = v["visualGroup"]["objects"]
        cfg["singleVisualGroup"] = grp
    else:
        cfg["singleVisual"] = build_single_visual(v["visual"], alias_map)
    if v.get("parentGroupName"):
        cfg["parentGroupName"] = v["parentGroupName"]
    sg = (v.get("visual") or {}).get("syncGroup")
    if sg:
        cfg["syncGroup"] = dict(
            name=sg.get("groupName"),
            **{k: sg[k] for k in ("fieldChanges", "filterChanges") if k in sg})
    if v.get("isHidden"):
        cfg["isHidden"] = True
    return cfg


def map_one_filter(fl):
    e = {"name": fl.get("name")}
    if fl.get("field"):
        e["expression"] = fl["field"]
    if fl.get("filter"):
        e["filter"] = fl["filter"]
    e["type"] = fl.get("type")
    hc = fl.get("howCreated")
    if hc is not None:
        e["howCreated"] = HOWCREATED_MAP.get(hc, 0) if isinstance(hc, str) else hc
    if fl.get("objects"):
        e["objects"] = fl["objects"]
    for k in ("isHiddenInViewMode", "isLockedInViewMode"):
        if k in fl:
            e[k] = fl[k]
    return e


# --------------------------------------------------------------- package ----

def build_model_extensions(rx):
    if not rx:
        return None
    return [{
        "name": rx.get("name", "extension"),
        "entities": [{
            "name": e["name"],
            "extends": e.get("extends", e["name"]),
            "measures": [{
                "name": m["name"],
                "dataType": DATA_TYPE_MAP.get(m.get("dataType"), 3),
                "expression": m["expression"],
                "errorMessage": None,
                "hidden": bool(m.get("hidden", False)),
                "formulaOverride": None,
                "formatInformation": (
                    {"formatString": m["formatString"],
                     "format": "NumberDecimal", "accuracy": 0,
                     "thousandSeparator": False, "currencyFormat": None,
                     "dateTimeCustomFormat": None}
                    if m.get("formatString") else
                    {"formatString": "G", "format": "General",
                     "thousandSeparator": False, "currencyFormat": None,
                     "dateTimeCustomFormat": None}),
                **({"displayFolder": m["displayFolder"]}
                   if m.get("displayFolder") else {}),
            } for m in e.get("measures") or []],
        } for e in rx.get("entities") or []],
    }]


def build_resource_packages(report_def):
    pkgs = []
    pkg_type = {"SharedResources": 2, "RegisteredResources": 3}
    item_type = {"BaseTheme": 202, "Image": 1}
    for rp in report_def.get("resourcePackages") or []:
        pkgs.append({"resourcePackage": {
            "name": rp["name"],
            "type": pkg_type.get(rp.get("type"), 2),
            "items": [{"name": it["name"], "path": it["path"],
                       "type": item_type.get(it.get("type"), 1)}
                      for it in rp.get("items") or []],
            "disabled": False}})
    for cv in report_def.get("publicCustomVisuals") or []:
        pkgs.append({"resourcePackage": {
            "name": cv, "type": 1,
            "items": [{"name": "%s.pbiviz.json" % cv,
                       "path": "%s.pbiviz.json" % cv, "type": 3}],
            "disabled": False}})
    return pkgs


def glob_visuals(pdir):
    base = os.path.join(pdir, "visuals")
    out = []
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            f = os.path.join(base, name, "visual.json")
            if os.path.exists(f):
                out.append(f)
    return out


def build_layout(src_root):
    definition = os.path.join(src_root, "Report", "definition")
    report_def = load_json(os.path.join(definition, "report.json"))
    pages_meta = load_json(os.path.join(definition, "pages", "pages.json"))

    model_ext = None
    ext_path = os.path.join(definition, "reportExtensions.json")
    if os.path.exists(ext_path):
        model_ext = build_model_extensions(load_json(ext_path))

    bookmarks = []
    bm_dir = os.path.join(definition, "bookmarks")
    bm_meta_path = os.path.join(bm_dir, "bookmarks.json")
    if os.path.exists(bm_meta_path):
        for bm in load_json(bm_meta_path).get("items") or []:
            bpath = os.path.join(bm_dir, "%s.bookmark.json" % bm["name"])
            if os.path.exists(bpath):
                b = load_json(bpath)
                b.pop("$schema", None)
                bookmarks.append(b)

    settings = {"useNewFilterPaneExperience": True, "queryLimitOption": 6}
    for k, v in (report_def.get("settings") or {}).items():
        settings[k] = 1 if v == "AllowSummarized" else v

    page_order = pages_meta.get("pageOrder") or []
    active_page = pages_meta.get("activePageName")

    config = {
        "version": "5.59",
        "themeCollection": {"baseTheme": {
            "name": (report_def.get("themeCollection") or {})
                     .get("baseTheme", {}).get("name", "CY24SU05"),
            "version": "5.60", "type": 2}},
        "activeSectionIndex": 0,
        "defaultDrillFilterOtherVisuals": True,
        "linguisticSchemaSyncVersion": 0,
        "settings": settings,
        "objects": report_def.get("objects") or {},
        "bookmarks": bookmarks,
    }
    if model_ext:
        config["modelExtensions"] = model_ext
    if report_def.get("publicCustomVisuals"):
        config["publicCustomVisuals"] = report_def["publicCustomVisuals"]

    sections = []
    active_idx = 0
    for idx, page_id in enumerate(page_order):
        if page_id == active_page:
            active_idx = idx
        pdir = os.path.join(definition, "pages", page_id)
        page = load_json(os.path.join(pdir, "page.json"))

        vcs = []
        for vfile in glob_visuals(pdir):
            v = load_json(vfile)
            pvis = v.get("visual") or {}
            q = pvis.get("query") or {}
            qs = q.get("queryState") if isinstance(q, dict) else None
            alias_map = {}
            collect_entities(qs, q.get("sortDefinition"), alias_map)
            vc = {
                "config": compact(build_visual_config(v, alias_map)),
                "filters": compact([map_one_filter(fl) for fl in
                                    (v.get("filterConfig") or {})
                                    .get("filters") or []]),
                "x": v["position"]["x"], "y": v["position"]["y"],
                "z": v["position"]["z"],
                "width": v["position"]["width"],
                "height": v["position"]["height"],
            }
            vcs.append(vc)

        sec_cfg = {"relationships": []}
        if page.get("objects"):
            sec_cfg["objects"] = page["objects"]
        section = {
            "config": compact(sec_cfg),
            "displayName": page.get("displayName", ""),
            "displayOption": DISPLAY_OPTION_MAP.get(
                page.get("displayOption", "FitToPage"), 1),
            "filters": "[]",
            "height": page.get("height", 720.0),
            "name": page_id,
            "ordinal": idx,
            "visualContainers": vcs,
            "width": page.get("width", 1280.0),
        }
        if page.get("visibility"):
            section["visibility"] = VISIBILITY_MAP.get(page["visibility"], 0)
        sections.append(section)

    config["activeSectionIndex"] = active_idx

    return {
        "config": compact(config),
        "layoutOptimization": 0,
        "resourcePackages": build_resource_packages(report_def),
        "sections": sections,
        "filters": compact([map_one_filter(fl)
                            for fl in (report_def.get("filterConfig") or {})
                            .get("filters") or []]),
    }


def build_pbix(src, dst, layout):
    ct_path = os.path.join(src, "[Content_Types].xml")
    with open(ct_path, encoding="utf-8-sig") as f:
        content_types = f.read()
    if "/Report/Layout" not in content_types:
        content_types = content_types.replace(
            "</Types>",
            '<Override PartName="/Report/Layout" '
            'ContentType="application/json" /></Types>')

    layout_bytes = compact(layout).encode("utf-16-le")
    package_files = [
        "Version", "Settings", "Metadata", "Connections",
        "DataModel", "DiagramLayout", "SecurityBindings",
    ]
    report_root = os.path.join(src, "Report")

    # Exclusive creation protects existing files, even if another process
    # creates the output after the initial check in main().
    output = open(dst, "xb")
    try:
        with output, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", content_types)
            for name in package_files:
                path = os.path.join(src, name)
                if os.path.isfile(path):
                    archive.write(path, name)

            archive.writestr("Report/Layout", layout_bytes)
            for root, dirs, files in os.walk(report_root):
                if root == report_root:
                    dirs[:] = [name for name in dirs if name != "definition"]
                dirs.sort()
                for name in sorted(files):
                    path = os.path.join(root, name)
                    entry = os.path.relpath(path, src).replace(os.sep, "/")
                    if entry != "Report/Layout":
                        archive.write(path, entry)
    except BaseException:
        os.remove(dst)
        raise


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    src, dst = sys.argv[1], sys.argv[2]
    if os.path.lexists(dst):
        sys.exit(f"Output already exists: {dst}. Choose a new filename.")
    if not os.path.isfile(os.path.join(src, "Report", "definition", "report.json")):
        sys.exit("Input must be the extracted PBIX folder containing Report/definition.")

    layout = build_layout(src)
    try:
        build_pbix(src, dst, layout)
    except FileExistsError:
        sys.exit(f"Output already exists: {dst}. Choose a new filename.")
    n_secs = len(layout["sections"])
    n_vcs = sum(len(s["visualContainers"]) for s in layout["sections"])
    print("OK -> %s" % dst)
    print("sections: %d | visualContainers: %d" % (n_secs, n_vcs))
    print("Review page filters and visual interactions against the original report.")


if __name__ == "__main__":
    main()
