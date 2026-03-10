from database.connection import db
from database.models import (
    PRODUCT_CATEGORIES_TABLE,
    PRODUCTS_TABLE,
    PRODUCT_PHOTOS_TABLE,
    PRODUCT_SIZES_TABLE,
    CART_ITEMS_TABLE,
    ORDERS_TABLE,
    ORDER_ITEMS_TABLE,
    MANAGER_REQUESTS_TABLE,
    PROMOTIONS_TABLE,
)


async def create_tables() -> None:
    await db.execute(PRODUCT_CATEGORIES_TABLE)
    await db.execute(PRODUCTS_TABLE)
    await db.execute(PRODUCT_PHOTOS_TABLE)
    await db.execute(PRODUCT_SIZES_TABLE)
    await db.execute(CART_ITEMS_TABLE)
    await db.execute(ORDERS_TABLE)
    await db.execute(ORDER_ITEMS_TABLE)
    await db.execute(MANAGER_REQUESTS_TABLE)
    await db.execute(PROMOTIONS_TABLE)


async def ensure_initial_data() -> None:
    # Базовые категории каталога
    categories = [
        ("light", "Кроссовки и кеды", 1),
        ("summer", "Летняя обувь", 2),
        ("winter", "Зимняя обувь", 3),
        ("tactical", "Тактическая обувь", 4),
        ("sale", "Распродажа", 5),
    ]

    for slug, name, position in categories:
        await db.execute(
            """
            INSERT INTO product_categories (name, slug, position)
            VALUES ($1, $2, $3)
            ON CONFLICT (slug) DO NOTHING
            """,
            name,
            slug,
            position,
        )

    # Демонстрационный товар в категории "Тактические ботинки"
    product = await db.fetchrow(
        """
        SELECT id FROM products
        WHERE name = $1
        """,
        "Тактические кроссовки из натуральной кожи высокие",
    )

    if product is None:
        category_row = await db.fetchrow(
            "SELECT id FROM product_categories WHERE slug = $1",
            "tactical",
        )
        if category_row is None:
            return

        category_id = category_row["id"]

        product = await db.fetchrow(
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
            "Тактические кроссовки из натуральной кожи высокие",
            (
                "Тактические кроссовки из натуральной кожи высокие.\n"
                "Сезон: круглый год.\n"
                "Материал стельки: кевлар.\n"
                "Материал подкладки: GORETEX.\n"
                "Материал подошвы: ТЭП.\n"
                "Тип пронации: нейтральная.\n"
                "Тип покрытия: асфальт, пересечённая местность, универсальный.\n"
                "Застёжка: шнуровка.\n"
                "Метод крепления подошвы: клеевой, прошивной.\n"
                "Страна производства: Россия."
            ),
            12900,  # примерная цена, можно поменять в БД
            "хаки / болотный / мох",
            "натуральная кожа, Gore-Tex, Оксфорд",
            "ТЭП",
            False,  # без утепления
            True,  # водозащита за счёт Gore-Tex
            False,
        )

        product_id = product["id"]

        # Размеры 39–46 в наличии
        for size in range(39, 47):
            await db.execute(
                """
                INSERT INTO product_sizes (product_id, size, in_stock)
                VALUES ($1, $2, TRUE)
                """,
                product_id,
                size,
            )
