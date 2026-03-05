from database.connection import db
from database.models import (
    PRODUCT_CATEGORIES_TABLE,
    PRODUCTS_TABLE,
    PRODUCT_PHOTOS_TABLE,
    PRODUCT_SIZES_TABLE,
    CART_ITEMS_TABLE,
    ORDERS_TABLE,
    ORDER_ITEMS_TABLE,
)


async def create_tables() -> None:
    await db.execute(PRODUCT_CATEGORIES_TABLE)
    await db.execute(PRODUCTS_TABLE)
    await db.execute(PRODUCT_PHOTOS_TABLE)
    await db.execute(PRODUCT_SIZES_TABLE)
    await db.execute(CART_ITEMS_TABLE)
    await db.execute(ORDERS_TABLE)
    await db.execute(ORDER_ITEMS_TABLE)
