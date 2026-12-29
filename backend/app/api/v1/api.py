from fastapi import APIRouter

from .endpoints import auth, inventory, ml, orders, products, replenishment

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(products.router, prefix="/products", tags=["products"])
api_router.include_router(products.catalog, prefix="/catalog", tags=["catalog"])
api_router.include_router(inventory.router, prefix="/inventory", tags=["inventory"])
api_router.include_router(orders.router, tags=["orders"])
api_router.include_router(replenishment.router, prefix="/replenishment", tags=["replenishment"])
api_router.include_router(ml.router, prefix="/ml", tags=["ml"])
