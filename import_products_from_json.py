import asyncio
import json
from pathlib import Path

from database.connection import db
from database.db import create_tables


DATA_PATH = Path("data") / "products.json"


async def import_products() -> None:
    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Файл с товарами {DATA_PATH} не найден. Создайте его по образцу."
        )

    # Подключаемся к БД и убеждаемся, что таблицы созданы
    await db.create_pool()
    await create_tables()

    raw = DATA_PATH.read_text(encoding="utf-8")
    products = json.loads(raw)

    if not isinstance(products, list):
        raise ValueError("Ожидается список товаров в корне JSON.")

    # Для красивых позиций категорий
    row = await db.fetchrow("SELECT COALESCE(MAX(position) + 1, 0) AS pos FROM product_categories")
    next_position = row["pos"]

    for idx, p in enumerate(products, start=1):
        category_slug = p["category_slug"]
        category_name = p.get("category_name", category_slug)

        # Ищем или создаём категорию
        category_row = await db.fetchrow(
            "SELECT id FROM product_categories WHERE slug = $1",
            category_slug,
        )
        if category_row is None:
            category_row = await db.fetchrow(
                """
                INSERT INTO product_categories (name, slug, position)
                VALUES ($1, $2, $3)
                RETURNING id
                """,
                category_name,
                category_slug,
                next_position,
            )
            next_position += 1

        category_id = category_row["id"]

        # Гарантируем, что строки не выходят за ограничения VARCHAR в БД
        name = p["name"]
        description = p.get("description")
        color = p.get("color")
        upper_material = p.get("upper_material")
        sole_type = p.get("sole_type")

        if name is not None:
            name = str(name)[:150]
        if color is not None:
            color = str(color)[:50]
        if upper_material is not None:
            upper_material = str(upper_material)[:100]
        if sole_type is not None:
            sole_type = str(sole_type)[:100]

        # Создаём товар
        product_row = await db.fetchrow(
            """
            INSERT INTO products (
                category_id,
                name,
                description,
                price,
                color,
                upper_material,
                sole_type,
                has_insulation,
                is_waterproof,
                is_on_sale
            )
            VALUES (
                $1,
                $2,
                $3,
                $4,
                $5,
                $6,
                $7,
                $8,
                $9,
                $10
            )
            RETURNING id
            """,
            category_id,
            name,
            description,
            p["price"],
            color,
            upper_material,
            sole_type,
            p.get("has_insulation", False),
            p.get("is_waterproof", False),
            p.get("is_on_sale", False),
        )

        product_id = product_row["id"]

        # Фото: локальные пути к файлам (относительно корня проекта),
        # например: "photos/krossovki-kozhanye-chernye-1.jpg"
        photos = p.get("photos", [])
        # Сначала очищаем существующие фото товара, чтобы не было дублей
        if photos:
            await db.execute(
                "DELETE FROM product_photos WHERE product_id = $1",
                product_id,
            )

        for pos, photo in enumerate(photos):
            await db.execute(
                """
                INSERT INTO product_photos (product_id, file_id, position)
                VALUES ($1, $2, $3)
                """,
                product_id,
                photo,
                pos,
            )

        # Размеры (если нужны)
        sizes = p.get("sizes", [])
        for size in sizes:
            await db.execute(
                """
                INSERT INTO product_sizes (product_id, size, in_stock)
                VALUES ($1, $2, TRUE)
                """,
                product_id,
                int(size),
            )

        print(f"[{idx}] Товар '{p['name']}' импортирован (id={product_id})")

    await db.close_pool()


def main() -> None:
    asyncio.run(import_products())


if __name__ == "__main__":
    main()

