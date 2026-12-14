from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Query, UploadFile
from fastapi.responses import PlainTextResponse

from sub_qperator.app.models import AppSettings
from sub_qperator.app.routes.deps import ERRORS, Svc
from sub_qperator.app.schemas import (
    ConnectorOut,
    ConnectorTest,
    PreviewIn,
    PreviewOut,
    ProfileOut,
    TableInfo,
    TableRows,
    TableUpload,
    TemplateIn,
    TemplateOut,
)
from sub_qperator.types import ConnectorDef, OutputDef, Profile

router = APIRouter(prefix="/api", tags=["setup"], responses=ERRORS)


@router.get("/profile")
def get_profile(svc: Svc) -> ProfileOut:
    return svc.setup.profile()


@router.put("/profile")
def put_profile(profile: Profile, svc: Svc) -> ProfileOut:
    return svc.setup.put_profile(profile)


@router.get("/profile.yaml", response_class=PlainTextResponse)
def profile_yaml(svc: Svc) -> PlainTextResponse:
    return PlainTextResponse(svc.setup.profile_yaml(), media_type="application/yaml")


@router.get("/tables")
def tables(svc: Svc) -> list[TableInfo]:
    return svc.tables.all()


@router.post("/tables")
def upload_table(name: Annotated[str, Form()], file: UploadFile, svc: Svc) -> TableUpload:
    return svc.tables.upload(name, file.filename or "", file.file.read())


@router.post("/tables/{name}/sync")
def sync_table(name: str, svc: Svc) -> TableUpload:
    return svc.tables.sync(name)


@router.get("/tables/{name}/rows")
def table_rows(name: str, svc: Svc, q: str | None = None,
               limit: Annotated[int, Query(ge=1, le=1000)] = 50) -> TableRows:
    return svc.tables.rows(name, q, limit)


@router.get("/connectors")
def connectors(svc: Svc) -> list[ConnectorOut]:
    return svc.connections.all()


@router.put("/connectors")
def put_connectors(connectors: list[ConnectorDef], svc: Svc) -> list[ConnectorOut]:
    return svc.connections.put(connectors)


@router.post("/connectors/{name}/test")
def test_connector(name: str, svc: Svc) -> ConnectorTest:
    return svc.connections.test(name)


@router.get("/outputs")
def outputs(svc: Svc) -> list[OutputDef]:
    return svc.setup.outputs()


@router.put("/outputs")
def put_outputs(outputs: list[OutputDef], svc: Svc) -> list[OutputDef]:
    return svc.setup.put_outputs(outputs)


@router.post("/outputs/preview")
def preview(body: PreviewIn, svc: Svc) -> PreviewOut:
    return svc.queue.preview(body.output, body.order_id, body.template)


@router.get("/templates")
def templates(svc: Svc) -> list[str]:
    return svc.setup.templates()


@router.get("/templates/{name}")
def template(name: str, svc: Svc) -> TemplateOut:
    return svc.setup.template(name)


@router.put("/templates/{name}")
def put_template(name: str, body: TemplateIn, svc: Svc) -> TemplateOut:
    return svc.setup.put_template(name, body.text)


@router.get("/settings")
def settings(svc: Svc) -> AppSettings:
    return svc.setup.settings()


@router.put("/settings")
def put_settings(settings: AppSettings, svc: Svc) -> AppSettings:
    return svc.setup.put_settings(settings)
