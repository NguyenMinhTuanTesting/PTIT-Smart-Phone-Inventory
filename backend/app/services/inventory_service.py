from datetime import date
from typing import Dict, List

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.errors import AppError, NotFound
from ..models import (
    InventoryItem, ItemStatus, POStatus, Product, ProductVariant, PurchaseDetail, PurchaseOrder,
    SalesDetail, SalesOrder,
)
from ..schemas.inventory import InboundRequest, OutboundRequest


def get_variant(db: Session, variant_id: int) -> ProductVariant:
    variant = db.get(ProductVariant, variant_id)
    if variant is None:
        raise NotFound("Không tìm thấy SKU")
    return variant


def stock_by_variant(db: Session) -> Dict[int, int]:
    rows = (
        db.query(InventoryItem.variant_id, func.count(InventoryItem.id))
        .filter(InventoryItem.status == ItemStatus.IN_STOCK)
        .group_by(InventoryItem.variant_id)
    )
    return {variant_id: count for variant_id, count in rows}


def on_order_by_variant(db: Session) -> Dict[int, int]:
    """Số máy đã đặt nhà cung cấp nhưng chưa về, tính trên các PO còn mở."""
    rows = (
        db.query(
            PurchaseDetail.variant_id,
            func.sum(PurchaseDetail.quantity - PurchaseDetail.received_quantity),
        )
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseDetail.order_id)
        .filter(PurchaseOrder.status.in_(POStatus.OPEN))
        .group_by(PurchaseDetail.variant_id)
    )
    return {variant_id: int(quantity) for variant_id, quantity in rows}


def get_stock(db: Session, variant_id: int) -> dict:
    variant = get_variant(db, variant_id)
    count = (
        db.query(func.count(InventoryItem.id))
        .filter(InventoryItem.variant_id == variant_id, InventoryItem.status == ItemStatus.IN_STOCK)
        .scalar()
    )
    return {"variant_id": variant_id, "sku": variant.sku, "in_stock_quantity": count}


def list_stock(db: Session) -> List[dict]:
    stock, on_order = stock_by_variant(db), on_order_by_variant(db)
    rows = (
        db.query(ProductVariant, Product.name)
        .join(Product, Product.id == ProductVariant.product_id).order_by(ProductVariant.id)
    )
    return [
        {
            "variant_id": v.id, "sku": v.sku, "product_name": name,
            "in_stock_quantity": stock.get(v.id, 0), "on_order_quantity": on_order.get(v.id, 0),
        }
        for v, name in rows
    ]


def add_items(db: Session, variant_id: int, imeis: List[str], purchase_order_id: int) -> None:
    """Thêm các IMEI vào kho. Trùng một IMEI thì cả lô bị từ chối."""
    existing = [r[0] for r in db.query(InventoryItem.imei).filter(InventoryItem.imei.in_(imeis)).limit(5)]
    if existing:
        raise AppError(f"IMEI đã tồn tại trong hệ thống: {', '.join(existing)}. Cả lô không được ghi nhận.")
    db.add_all(
        InventoryItem(
            variant_id=variant_id, imei=imei, status=ItemStatus.IN_STOCK,
            purchase_order_id=purchase_order_id,
        )
        for imei in imeis
    )
    try:
        db.flush()
    except IntegrityError:
        # Người khác vừa nhập cùng IMEI ngay sau bước kiểm tra ở trên
        raise AppError("Có IMEI vừa được nhập bởi người khác. Cả lô không được ghi nhận.")


def handle_inbound(db: Session, req: InboundRequest) -> PurchaseOrder:
    """Nhập kho trực tiếp, không qua PO: tự sinh phiếu nhập đã hoàn tất."""
    get_variant(db, req.variant_id)
    quantity = len(req.imeis)
    po = PurchaseOrder(
        order_date=date.today(), supplier=req.supplier,
        total_amount=req.price * quantity, status=POStatus.COMPLETED,
    )
    po.details.append(
        PurchaseDetail(
            variant_id=req.variant_id, quantity=quantity, received_quantity=quantity, price=req.price
        )
    )
    db.add(po)
    db.flush()
    add_items(db, req.variant_id, req.imeis, po.id)
    return po


def handle_outbound(db: Session, req: OutboundRequest) -> tuple[SalesOrder, List[str]]:
    variant = get_variant(db, req.variant_id)
    items = (
        db.query(InventoryItem.id, InventoryItem.imei)
        .filter(
            InventoryItem.variant_id == req.variant_id, InventoryItem.status == ItemStatus.IN_STOCK
        )
        .order_by(InventoryItem.id).limit(req.quantity).with_for_update().all()
    )
    if len(items) < req.quantity:
        raise AppError(f"Không đủ hàng: chỉ còn {len(items)} máy trong kho")

    order = SalesOrder(
        order_date=date.today(), customer_info=req.customer_info,
        total_amount=round(variant.base_price * req.quantity * (1 - req.discount)),
    )
    order.details.append(
        SalesDetail(
            variant_id=variant.id, quantity=req.quantity, price=variant.base_price, discount=req.discount
        )
    )
    db.add(order)
    db.flush()

    # Điều kiện status ở đây là lớp bảo vệ thứ hai cho CSDL không hỗ trợ FOR UPDATE (SQLite)
    changed = db.execute(
        update(InventoryItem)
        .where(InventoryItem.id.in_([i.id for i in items]), InventoryItem.status == ItemStatus.IN_STOCK)
        .values(status=ItemStatus.SOLD, sales_order_id=order.id)
        .execution_options(synchronize_session=False)
    ).rowcount
    if changed != req.quantity:
        raise AppError("Một số máy vừa được bán bởi người khác, vui lòng thử lại", 409)
    return order, [i.imei for i in items]


def search_items(
    db: Session, imei: str | None, variant_id: int | None, status: ItemStatus | None, skip: int, limit: int
) -> List[dict]:
    query = (
        db.query(InventoryItem, ProductVariant.sku, Product.name)
        .join(ProductVariant, ProductVariant.id == InventoryItem.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
    )
    if imei:
        query = query.filter(InventoryItem.imei.startswith(imei, autoescape=True))
    if variant_id:
        query = query.filter(InventoryItem.variant_id == variant_id)
    if status:
        query = query.filter(InventoryItem.status == status)
    return [
        {
            "imei": item.imei, "sku": sku, "product_name": name, "status": item.status,
            "sales_order_id": item.sales_order_id, "purchase_order_id": item.purchase_order_id,
            "defect_note": item.defect_note,
        }
        for item, sku, name in query.order_by(InventoryItem.id.desc()).offset(skip).limit(limit)
    ]


def mark_defective(db: Session, imei: str, note: str) -> None:
    item = db.query(InventoryItem).filter(InventoryItem.imei == imei).with_for_update().first()
    if item is None:
        raise NotFound("Không tìm thấy IMEI")
    changed = db.execute(
        update(InventoryItem)
        .where(InventoryItem.id == item.id, InventoryItem.status == ItemStatus.IN_STOCK)
        .values(status=ItemStatus.DEFECTIVE, defect_note=note)
        .execution_options(synchronize_session=False)
    ).rowcount
    if changed != 1:
        raise AppError("Chỉ đánh dấu lỗi được máy đang còn trong kho")
