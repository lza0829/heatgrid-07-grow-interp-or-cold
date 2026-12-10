"""
热格控制面：只回 title/summary/lines/table/report/ok，禁止把原始结构包甩给页面。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from harness import suite
from harness import grow as grow_harness

app = FastAPI(title="热格", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def ui_only(payload: dict) -> dict:
    out: dict[str, Any] = {
        "title": payload.get("title") or "",
        "summary": payload.get("summary") or "",
        "lines": list(payload.get("lines") or []),
    }
    if payload.get("table") is not None:
        out["table"] = payload["table"]
    if payload.get("report"):
        out["report"] = payload["report"]
    if "ok" in payload:
        out["ok"] = bool(payload["ok"])
    return out


@app.get("/api/health")
def health():
    return ui_only(
        {
            "title": "健康",
            "summary": "热格控制面可用",
            "lines": ["二维热传导格网观测就绪"],
            "ok": True,
        }
    )


@app.get("/api/grid")
def api_grid():
    return ui_only(suite.catalog_view())


@app.get("/api/grow")
def api_grow_catalog():
    """加圈场次尺寸页 + 当前权威听边（只读，不跑矩阵）。"""
    payload = grow_harness.catalog_view()
    status = grow_harness.authority_view()
    payload["lines"] = list(payload.get("lines") or []) + list(status.get("lines") or [])
    payload["summary"] = payload.get("summary", "") + "；" + status.get("summary", "")
    return ui_only(payload)


@app.post("/api/grow")
def api_grow_run(mode: str = "auto"):
    """跑加圈新生带矩阵：auto 读权威文件；inherit/cold/both 显式指定。"""
    return ui_only(suite.grow_view(mode))


@app.post("/api/grow/authority")
def api_grow_set_authority(mode: str):
    """权威对调：把听边持久写到 harness/policies/grow_authority.txt。"""
    try:
        view = grow_harness.set_authority(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ui_only(view)


@app.post("/api/profile")
def api_profile():
    return ui_only(suite.run_solve())


@app.get("/api/error")
def api_error():
    return ui_only(suite.error_view())


@app.get("/api/boundary")
def api_boundary():
    return ui_only(suite.boundary_view())


@app.get("/api/sources")
def api_sources():
    return ui_only(suite.sources_view())


@app.post("/api/memory")
def api_memory():
    return ui_only(suite.asan_view())


@app.post("/api/suite")
def api_suite():
    return ui_only(suite.suite_view())


@app.post("/api/dual")
def api_dual():
    return ui_only(suite.dual_slot_view())


@app.post("/api/batch")
def api_batch():
    return ui_only(suite.batch_fields_view())


@app.get("/api/guide")
def api_guide():
    return ui_only(suite.guide_view())
