from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response

from sub_qperator.app.models import OrderStatus
from sub_qperator.app.routes.deps import ERRORS, FILE, Svc, file_response
from sub_qperator.app.schemas import ApproveOut, FieldsOut, OrderDetail, OrderList, OrderState, RerunIn, ValuesIn

router = APIRouter(prefix="/api/orders", tags=["orders"], responses=ERRORS)


@router.get("")
def list_orders(
    svc: Svc,
    status: OrderStatus | None = None,
    q: str | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OrderList:
    return svc.queue.search(status=status, q=q, limit=limit, offset=offset)


@router.get("/{order_id}")
def get_order(order_id: int, svc: Svc) -> OrderDetail:
    return svc.queue.detail(order_id)


@router.patch("/{order_id}/draft")
def save_draft(order_id: int, body: ValuesIn, svc: Svc) -> FieldsOut:
    return svc.review.save_draft(order_id, body.values)


@router.post("/{order_id}/approve")
def approve(order_id: int, body: ValuesIn, svc: Svc) -> ApproveOut:
    return svc.review.approve(order_id, body.values)


@router.post("/{order_id}/rerun")
def rerun(order_id: int, body: RerunIn, svc: Svc) -> OrderState:
    return svc.review.rerun(order_id, body.note)


@router.post("/{order_id}/read-anyway")
def read_anyway(order_id: int, svc: Svc) -> OrderState:
    return svc.review.read_anyway(order_id)


@router.get("/{order_id}/outputs/{name}", response_class=Response, responses=FILE)
def output(order_id: int, name: str, svc: Svc) -> Response:
    return file_response(svc.queue.output(order_id, name))
