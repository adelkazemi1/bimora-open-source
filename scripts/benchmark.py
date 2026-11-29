"""Reproducible performance benchmark for BIMORA Open Source.

Generates synthetic, fictional IFC4 models of increasing size (walls with property sets, quantities, materials and
classifications on several storeys; optionally box geometry), then measures the main operations. Nothing is
downloaded and no third-party model is used, so the benchmark can be run and shared freely.

    python scripts/benchmark.py                      # sizes 1000 5000 10000, results printed as JSON
    python scripts/benchmark.py --sizes 500 --json results.json

Every operation runs in a fresh worker process so that its peak memory (resident set size) is measured on its
own. Times are wall-clock seconds of one run; repeat runs vary by a few percent.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import multiprocessing as mp
import os
import platform
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


def peak_rss_mb() -> float | None:
    """Peak resident set size of this process in MiB (Windows, Linux, macOS)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        c = Counters()
        c.cb = ctypes.sizeof(c)
        kernel32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        if psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return round(c.PeakWorkingSetSize / 2**20, 1)
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / 2**20 if sys.platform == "darwin" else peak / 1024, 1)


def make_model(path: Path, elements: int, geometry: bool) -> None:
    """Fictional office floors: ``elements`` walls spread over storeys of 500 walls."""
    import ifcopenshell.api.aggregate
    import ifcopenshell.api.classification
    import ifcopenshell.api.context
    import ifcopenshell.api.geometry
    import ifcopenshell.api.material
    import ifcopenshell.api.project
    import ifcopenshell.api.pset
    import ifcopenshell.api.root
    import ifcopenshell.api.spatial
    import ifcopenshell.api.unit

    f = ifcopenshell.api.project.create_file(version="IFC4")
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="Benchmark (synthetic)")
    ifcopenshell.api.unit.assign_unit(f)
    ctx = ifcopenshell.api.context.add_context(f, context_type="Model")
    body = ifcopenshell.api.context.add_context(
        f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx
    )
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="Site")
    building = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name="Building")
    ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
    ifcopenshell.api.aggregate.assign_object(f, products=[building], relating_object=site)
    system = ifcopenshell.api.classification.add_classification(f, classification="Synthetic classification")
    concrete = ifcopenshell.api.material.add_material(f, name="Concrete", category="concrete")
    per_storey = 500
    storeys = []
    for i in range((elements + per_storey - 1) // per_storey):
        s = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=f"Level {i:02d}")
        s.Elevation = i * 3500.0
        storeys.append(s)
    ifcopenshell.api.aggregate.assign_object(f, products=storeys, relating_object=building)
    walls = []
    for n in range(elements):
        w = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name=f"Wall {n:06d}")
        pset = ifcopenshell.api.pset.add_pset(f, product=w, name="Pset_WallCommon")
        ifcopenshell.api.pset.edit_pset(
            f,
            pset=pset,
            properties={"IsExternal": n % 4 == 0, "LoadBearing": n % 3 == 0, "FireRating": "EI 60"},
        )
        qto = ifcopenshell.api.pset.add_qto(f, product=w, name="Qto_WallBaseQuantities")
        ifcopenshell.api.pset.edit_qto(f, qto=qto, properties={"Length": 4.0, "NetSideArea": 12.0})
        if geometry:
            rep = ifcopenshell.api.geometry.add_wall_representation(
                f, context=body, length=4.0, height=3.0, thickness=0.2
            )
            ifcopenshell.api.geometry.assign_representation(f, product=w, representation=rep)
        walls.append(w)
        if len(walls) == per_storey or n == elements - 1:
            ifcopenshell.api.spatial.assign_container(
                f, products=walls, relating_structure=storeys[n // per_storey]
            )
            ifcopenshell.api.material.assign_material(
                f, products=walls, type="IfcMaterial", material=concrete
            )
            ifcopenshell.api.classification.add_reference(
                f, products=walls, identification="EF-25", name="Walls", classification=system
            )
            walls = []
    f.write(str(path))


def _operation(name: str, paths: list[str], queue: Any) -> None:
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.validate  # imported before timing: import cost is not part of the operations

    from bimora import read_model
    from bimora.interoperability.compare import compare_models
    from bimora.quality.completeness import completeness
    from bimora.quality.federation import federate, load_models
    from bimora.reporting import render
    from bimora.reporting.report import build_report
    from bimora.validation.engine import validate

    path = paths[0]
    del ifcopenshell
    prepared = None
    if name in ("validate", "completeness", "compare", "report-html"):
        prepared = read_model(path)
    start = time.perf_counter()
    if name == "load":
        read_model(path)
    elif name == "load-no-reference-scan":
        read_model(path, check_references=False)
    elif name == "load-with-schema-check":
        read_model(path, schema_check=True)
    elif name == "validate":
        validate(prepared, "general")
    elif name == "completeness":
        completeness(prepared, "architecture")
    elif name == "compare":
        compare_models(prepared, read_model(path))
    elif name == "federate-serial":
        federate(load_models(paths, jobs=1))
    elif name == "federate-parallel":
        federate(load_models(paths, jobs=len(paths)))
    elif name == "geometry":
        from bimora.geometry.diagnostics import geometry_check

        geometry_check(path)
    elif name == "report-html":
        render.to_html(build_report(prepared, validate(prepared, "general")))
    elapsed = time.perf_counter() - start
    queue.put({"operation": name, "seconds": round(elapsed, 3), "peak_rss_mb": peak_rss_mb()})


def measure(name: str, paths: list[Path]) -> dict[str, Any]:
    ctx = mp.get_context("spawn")
    queue = ctx.Queue()
    proc = ctx.Process(target=_operation, args=(name, [str(p) for p in paths], queue))
    proc.start()
    result: dict[str, Any] = queue.get()
    proc.join()
    return result


def hardware() -> dict[str, Any]:
    info: dict[str, Any] = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or None,
        "logical_cpus": os.cpu_count(),
        "python": platform.python_version(),
    }
    import ifcopenshell

    info["ifcopenshell"] = ifcopenshell.version
    if sys.platform == "win32":
        import ctypes

        class Mem(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        m = Mem()
        m.dwLength = ctypes.sizeof(m)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        info["ram_gib"] = round(m.ullTotalPhys / 2**30, 1)
    elif hasattr(os, "sysconf"):
        with contextlib.suppress(ValueError, OSError):
            info["ram_gib"] = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    return info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sizes", type=int, nargs="+", default=[1000, 5000, 10000])
    ap.add_argument("--geometry-size", type=int, default=2000, help="walls in the model with geometry")
    ap.add_argument("--json", type=Path, help="also write the results to this file")
    args = ap.parse_args(argv)
    from bimora import __version__

    results: dict[str, Any] = {"bimora": __version__, "hardware": hardware(), "runs": []}
    with tempfile.TemporaryDirectory() as tmp:
        for size in args.sizes:
            p = Path(tmp) / f"bench-{size}.ifc"
            t = time.perf_counter()
            make_model(p, size, geometry=False)
            run: dict[str, Any] = {
                "elements": size,
                "file_mb": round(p.stat().st_size / 2**20, 2),
                "generation_s": round(time.perf_counter() - t, 1),
                "operations": [],
            }
            copies = []
            for i in range(3):
                c = Path(tmp) / f"bench-{size}-{i}.ifc"
                c.write_bytes(p.read_bytes())
                copies.append(c)
            for op in (
                "load",
                "load-no-reference-scan",
                "load-with-schema-check",
                "validate",
                "completeness",
                "compare",
                "report-html",
            ):
                run["operations"].append(measure(op, [p]))
            run["operations"].append(measure("federate-serial", copies) | {"models": 3})
            run["operations"].append(measure("federate-parallel", copies) | {"models": 3})
            results["runs"].append(run)
            print(json.dumps(run), file=sys.stderr)
        g = Path(tmp) / "bench-geometry.ifc"
        make_model(g, args.geometry_size, geometry=True)
        results["geometry"] = measure("geometry", [g]) | {
            "elements": args.geometry_size,
            "file_mb": round(g.stat().st_size / 2**20, 2),
        }
    text = json.dumps(results, indent=2)
    print(text)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
