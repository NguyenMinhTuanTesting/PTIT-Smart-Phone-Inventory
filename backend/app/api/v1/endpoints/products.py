from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ....core.database import get_db
from ....core.errors import NotFound
from ....core.security import current_user, require
from ....models import Brand
from ....schemas.common import MAX_INT, Id
from ....schemas.product import (
    BrandIn, BrandResponse, ProductIn, ProductResponse, ProductVariantResponse, VariantCreate, VariantIn,
)
from ....services import product_service

router = APIRouter(dependencies=[Depends(current_user)])
catalog = APIRouter()
manager_only = [Depends(require())]


@router.get("/", response_model=List[ProductResponse])
def read_products(
    skip: int = Query(0, ge=0, le=MAX_INT), limit: int = Query(100, ge=1, le=1000), db: Session = Depends(get_db)
):
    return product_service.get_products(db, skip=skip, limit=limit)


@router.get("/{product_id}", response_model=ProductResponse)
def read_product(product_id: Id, db: Session = Depends(get_db)):
    product = product_service.get_product_by_id(db, product_id)
    if product is None:
        raise NotFound("Không tìm thấy sản phẩm")
    return product


def _commit(db: Session, obj):
    db.commit()
    return obj


@router.post("/", response_model=ProductResponse, status_code=201, dependencies=manager_only)
def create_product(req: ProductIn, db: Session = Depends(get_db)):
    return _commit(db, product_service.save_product(db, req))


@router.put("/{product_id}", response_model=ProductResponse, dependencies=manager_only)
def update_product(product_id: Id, req: ProductIn, db: Session = Depends(get_db)):
    return _commit(db, product_service.save_product(db, req, product_id))


@router.delete("/{product_id}", status_code=204, dependencies=manager_only)
def delete_product(product_id: Id, db: Session = Depends(get_db)):
    product_service.delete_product(db, product_id)
    db.commit()


@catalog.get("/brands", response_model=List[BrandResponse], dependencies=[Depends(current_user)])
def read_brands(db: Session = Depends(get_db)):
    return db.query(Brand).order_by(Brand.name).all()


@catalog.post("/brands", response_model=BrandResponse, status_code=201, dependencies=manager_only)
def create_brand(req: BrandIn, db: Session = Depends(get_db)):
    return _commit(db, product_service.save_brand(db, req))


@catalog.put("/brands/{brand_id}", response_model=BrandResponse, dependencies=manager_only)
def update_brand(brand_id: Id, req: BrandIn, db: Session = Depends(get_db)):
    return _commit(db, product_service.save_brand(db, req, brand_id))


@catalog.delete("/brands/{brand_id}", status_code=204, dependencies=manager_only)
def delete_brand(brand_id: Id, db: Session = Depends(get_db)):
    product_service.delete_brand(db, brand_id)
    db.commit()


@catalog.post("/variants", response_model=ProductVariantResponse, status_code=201, dependencies=manager_only)
def create_variant(req: VariantCreate, db: Session = Depends(get_db)):
    return _commit(db, product_service.create_variant(db, req))


@catalog.put("/variants/{variant_id}", response_model=ProductVariantResponse, dependencies=manager_only)
def update_variant(variant_id: Id, req: VariantIn, db: Session = Depends(get_db)):
    return _commit(db, product_service.update_variant(db, variant_id, req))


@catalog.delete("/variants/{variant_id}", status_code=204, dependencies=manager_only)
def delete_variant(variant_id: Id, db: Session = Depends(get_db)):
    product_service.delete_variant(db, variant_id)
    db.commit()
