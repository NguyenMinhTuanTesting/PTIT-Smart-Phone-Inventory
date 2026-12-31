from datetime import date, timedelta
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from ..core.errors import AppError, Conflict, NotFound
from ..models import (
    Brand, ForecastLog, InventoryItem, Product, ProductVariant, PurchaseDetail, SalesDetail,
)
from ..schemas.product import BrandIn, ProductIn, VariantCreate, VariantIn


def get_products(db: Session, skip: int = 0, limit: int = 100) -> List[Product]:
    return (
        db.query(Product).options(selectinload(Product.variants))
        .order_by(Product.id).offset(skip).limit(limit).all()
    )


def get_product_by_id(db: Session, product_id: int) -> Optional[Product]:
    return db.query(Product).filter(Product.id == product_id).first()


def get_or_404(db: Session, model, obj_id: int, label: str):
    obj = db.get(model, obj_id)
    if obj is None:
        raise NotFound(f"Không tìm thấy {label}")
    return obj


def _save(db: Session, obj, data: dict):
    for key, value in data.items():
        setattr(obj, key, value)
    db.add(obj)
    db.flush()
    return obj


def _check_unique(db: Session, column, value: str, label: str, exclude_id: int | None = None):
    model = column.class_
    query = db.query(model.id).filter(func.lower(column) == value.lower())
    if exclude_id is not None:
        query = query.filter(model.id != exclude_id)
    if query.first():
        raise Conflict(f"{label} '{value}' đã tồn tại")


def save_brand(db: Session, data: BrandIn, brand_id: int | None = None) -> Brand:
    brand = get_or_404(db, Brand, brand_id, "hãng") if brand_id else Brand()
    _check_unique(db, Brand.name, data.name, "Hãng", brand_id)
    return _save(db, brand, data.model_dump())


def delete_brand(db: Session, brand_id: int):
    brand = get_or_404(db, Brand, brand_id, "hãng")
    if db.query(Product.id).filter(Product.brand_id == brand_id).first():
        raise Conflict("Không thể xóa hãng đang có sản phẩm")
    db.delete(brand)


def save_product(db: Session, data: ProductIn, product_id: int | None = None) -> Product:
    product = get_or_404(db, Product, product_id, "sản phẩm") if product_id else Product()
    get_or_404(db, Brand, data.brand_id, "hãng")
    if not date(2000, 1, 1) <= data.release_date <= date.today() + timedelta(days=730):
        raise AppError("Ngày ra mắt phải từ năm 2000 và không quá 2 năm tới")
    same_name = db.query(Product.id).filter(
        Product.brand_id == data.brand_id, func.lower(Product.name) == data.name.lower(), Product.id != (product_id or 0)
    )
    if same_name.first():
        raise Conflict(f"Hãng này đã có sản phẩm '{data.name}'")
    return _save(db, product, data.model_dump())


def delete_product(db: Session, product_id: int):
    product = get_or_404(db, Product, product_id, "sản phẩm")
    if product.variants:
        raise Conflict("Không thể xóa sản phẩm đang có SKU")
    db.delete(product)


def create_variant(db: Session, data: VariantCreate) -> ProductVariant:
    get_or_404(db, Product, data.product_id, "sản phẩm")
    _check_unique(db, ProductVariant.sku, data.sku, "SKU")
    return _save(db, ProductVariant(), data.model_dump())


def update_variant(db: Session, variant_id: int, data: VariantIn) -> ProductVariant:
    variant = get_or_404(db, ProductVariant, variant_id, "SKU")
    _check_unique(db, ProductVariant.sku, data.sku, "SKU", variant_id)
    return _save(db, variant, data.model_dump())


def delete_variant(db: Session, variant_id: int):
    variant = get_or_404(db, ProductVariant, variant_id, "SKU")
    for model in (InventoryItem, SalesDetail, PurchaseDetail):
        if db.query(model.id).filter(model.variant_id == variant_id).first():
            raise Conflict("Không thể xóa SKU đã phát sinh giao dịch hoặc tồn kho")
    db.query(ForecastLog).filter(ForecastLog.variant_id == variant_id).delete()
    db.delete(variant)
