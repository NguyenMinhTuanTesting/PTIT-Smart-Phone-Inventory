from datetime import date, timedelta
from typing import Dict, List

from sqlalchemy import func, update
from sqlalchemy.orm import Session, selectinload

from ..core.config import settings
from ..core.errors import AppError, NotFound
from ..models import (
    Brand, InventoryItem, ItemStatus, POStatus, Product, ProductVariant, PurchaseDetail,
    PurchaseOrder, SalesDetail, SalesOrder,
)
from ..schemas.orders import POLineIn, ReceiveRequest
from .inventory_service import add_items


def create_po(db: Session, items: List[POLineIn], supplier: str) -> PurchaseOrder:
    quantities: Dict[int, int] = {}
    for item in items:
        quantities[item.variant_id] = quantities.get(item.variant_id, 0) + item.quantity
    variants = {
        v.id: v for v in db.query(ProductVariant).filter(ProductVariant.id.in_(quantities))
    }
    missing = sorted(set(quantities) - set(variants))
    if missing:
        raise NotFound(f"Không tìm thấy SKU có mã: {', '.join(map(str, missing))}")

    po = PurchaseOrder(order_date=date.today(), supplier=supplier, status=POStatus.PENDING, total_amount=0)
    for variant_id, quantity in quantities.items():
        price = round(variants[variant_id].base_price * settings.PURCHASE_PRICE_RATIO)
        po.details.append(PurchaseDetail(variant_id=variant_id, quantity=quantity, price=price, received_quantity=0))
        po.total_amount += price * quantity
    db.add(po)
    db.flush()
    return po


def list_pos(db: Session, status: str | None, skip: int, limit: int) -> List[PurchaseOrder]:
    query = db.query(PurchaseOrder).options(
        selectinload(PurchaseOrder.details).selectinload(PurchaseDetail.variant)
    )
    if status:
        query = query.filter(PurchaseOrder.status == status)
    return query.order_by(PurchaseOrder.id.desc()).offset(skip).limit(limit).all()


def lock_po(db: Session, po_id: int) -> PurchaseOrder:
    po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).populate_existing().with_for_update().first()
    if po is None:
        raise NotFound("Không tìm thấy đơn đặt hàng")
    return po


def approve_po(db: Session, po_id: int) -> PurchaseOrder:
    po = lock_po(db, po_id)
    if po.status != POStatus.PENDING:
        raise AppError("Chỉ duyệt được đơn đang chờ duyệt")
    po.status = POStatus.APPROVED
    return po


def cancel_po(db: Session, po_id: int) -> PurchaseOrder:
    """Hủy phần hàng chưa về. Máy đã nhận (nếu có) vẫn nằm trong kho."""
    po = lock_po(db, po_id)
    if po.status not in POStatus.OPEN:
        raise AppError("Đơn đã hoàn tất hoặc đã hủy")
    po.status = POStatus.CANCELLED
    return po


def lock_receivable(db: Session, po_id: int) -> tuple[PurchaseOrder, List[PurchaseDetail]]:
    """Đọc đơn và các dòng ở trạng thái mới nhất (không dùng bản chụp cũ của giao dịch)."""
    po = lock_po(db, po_id)
    if po.status not in POStatus.RECEIVABLE:
        raise AppError("Chỉ nhận hàng cho đơn đã được duyệt và chưa nhận đủ")
    lines = (
        db.query(PurchaseDetail).filter(PurchaseDetail.order_id == po_id)
        .order_by(PurchaseDetail.id).populate_existing().with_for_update().all()
    )
    return po, lines


def receive_po(db: Session, po_id: int, req: ReceiveRequest) -> PurchaseOrder:
    po, lines = lock_receivable(db, po_id)
    line = next((d for d in lines if d.variant_id == req.variant_id), None)
    if line is None:
        raise AppError("SKU này không có trong đơn đặt hàng")
    remaining = line.quantity - line.received_quantity
    if len(req.imeis) > remaining:
        raise AppError(f"Đơn chỉ còn chờ {remaining} máy của SKU này, không thể nhận {len(req.imeis)} máy")
    # Cộng có điều kiện: lớp bảo vệ thứ hai cho CSDL không hỗ trợ FOR UPDATE (SQLite)
    changed = db.execute(
        update(PurchaseDetail)
        .where(
            PurchaseDetail.id == line.id,
            PurchaseDetail.received_quantity + len(req.imeis) <= PurchaseDetail.quantity,
        )
        .values(received_quantity=PurchaseDetail.received_quantity + len(req.imeis))
        .execution_options(synchronize_session=False)
    ).rowcount
    if changed != 1:
        raise AppError("Đơn vừa được người khác nhận hàng, vui lòng mở lại đơn để xem số còn chờ", 409)
    po, lines = lock_receivable(db, po_id)
    add_items(db, req.variant_id, req.imeis, po.id)
    done = all(d.received_quantity >= d.quantity for d in lines)
    po.status = POStatus.COMPLETED if done else POStatus.PARTIAL
    return po


def po_to_dict(po: PurchaseOrder) -> dict:
    return {
        "id": po.id, "order_date": po.order_date, "supplier": po.supplier,
        "status": po.status, "total_amount": po.total_amount,
        "lines": [
            {
                "variant_id": d.variant_id, "sku": d.variant.sku, "quantity": d.quantity,
                "received_quantity": d.received_quantity, "price": d.price,
            }
            for d in po.details
        ],
    }


def list_sales(
    db: Session, date_from: date | None, date_to: date | None, variant_id: int | None, skip: int, limit: int
) -> dict:
    if date_from and date_to and date_from > date_to:
        raise AppError("Ngày bắt đầu phải trước hoặc bằng ngày kết thúc")
    query = (
        db.query(SalesOrder, SalesDetail, ProductVariant.sku)
        .join(SalesDetail, SalesDetail.order_id == SalesOrder.id)
        .join(ProductVariant, ProductVariant.id == SalesDetail.variant_id)
    )
    if date_from:
        query = query.filter(SalesOrder.order_date >= date_from)
    if date_to:
        query = query.filter(SalesOrder.order_date <= date_to)
    if variant_id:
        query = query.filter(SalesDetail.variant_id == variant_id)
    rows = query.order_by(SalesOrder.order_date.desc(), SalesOrder.id.desc()).offset(skip).limit(limit)
    return {
        "total": query.count(),
        "items": [
            {
                "order_id": o.id, "order_date": o.order_date, "customer_info": o.customer_info,
                "sku": sku, "quantity": d.quantity, "price": d.price, "discount": d.discount,
                "total_amount": round(d.price * d.quantity * (1 - d.discount)),
            }
            for o, d, sku in rows
        ],
    }


def overview(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    in_stock = InventoryItem.status == ItemStatus.IN_STOCK
    stock_with_variant = db.query(InventoryItem).join(
        ProductVariant, ProductVariant.id == InventoryItem.variant_id
    ).filter(in_stock)
    by_brand = (
        stock_with_variant.join(Product, Product.id == ProductVariant.product_id)
        .join(Brand, Brand.id == Product.brand_id)
        .with_entities(Brand.name, func.count(InventoryItem.id)).group_by(Brand.name).order_by(Brand.name)
    )
    sales = db.query(SalesOrder.order_date, func.sum(SalesDetail.quantity)).join(
        SalesDetail, SalesDetail.order_id == SalesOrder.id
    )
    sold = dict(
        sales.filter(
            SalesOrder.order_date >= min(today.replace(day=1), today - timedelta(days=29)),
            SalesOrder.order_date <= today,
        ).group_by(SalesOrder.order_date).all()
    )
    days = [today - timedelta(days=i) for i in range(29, -1, -1)]
    return {
        "total_skus": db.query(func.count(ProductVariant.id)).scalar(),
        "inventory_value": stock_with_variant.with_entities(func.sum(ProductVariant.base_price)).scalar() or 0,
        "sold_this_month": sum(int(q) for d, q in sold.items() if d >= today.replace(day=1)),
        "stock_by_brand": [{"brand": b, "stock": n} for b, n in by_brand],
        "daily_sales": [{"day": d, "quantity": int(sold.get(d, 0))} for d in days],
    }
