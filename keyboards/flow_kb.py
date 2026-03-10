from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
)


def get_main_menu_kb() -> ReplyKeyboardMarkup:
    keyboard = [
        [
            KeyboardButton(text="🥾 Каталог"),
            KeyboardButton(text="🔥 Акции"),
        ],
        [
            KeyboardButton(text="👤 Личный кабинет"),
            KeyboardButton(text="🛒 Корзина"),
        ],
        [
            KeyboardButton(text="📦 Доставка и оплата"),
            KeyboardButton(text="📞 Связь с менеджером"),
        ],
    ]
    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
    )


def get_categories_kb() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="👟 Кроссовки и кеды", callback_data="cat:light")],
        [InlineKeyboardButton(text="☀ Летняя обувь", callback_data="cat:summer")],
        [InlineKeyboardButton(text="❄ Зимняя обувь", callback_data="cat:winter")],
        [InlineKeyboardButton(text="🎯 Тактическая обувь", callback_data="cat:tactical")],
        [InlineKeyboardButton(text="Распродажа", callback_data="cat:sale")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_product_card_kb(product_id: int) -> InlineKeyboardMarkup:
    sizes_row = [
        InlineKeyboardButton(text=str(size), callback_data=f"size:{product_id}:{size}")
        for size in range(39, 47)
    ]
    buttons = [
        sizes_row,
        [
            InlineKeyboardButton(
                text="📏 Таблица размеров", callback_data=f"sizes:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                text="❓ Задать вопрос", callback_data=f"question:{product_id}"
            )
        ],
        [
            InlineKeyboardButton(
                text="🛒 Добавить в корзину", callback_data=f"add_to_cart:{product_id}"
            )
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_cart_kb(cart_items) -> InlineKeyboardMarkup:
    """
    cart_items: iterable записей с полями cart_item_id и quantity.
    """
    buttons: list[list[InlineKeyboardButton]] = []

    for item in cart_items:
        cart_item_id = item["cart_item_id"]
        quantity = item["quantity"]

        row = [
            InlineKeyboardButton(text="➖", callback_data=f"cart:dec:{cart_item_id}"),
            InlineKeyboardButton(text=str(quantity), callback_data="cart:nop"),
            InlineKeyboardButton(text="➕", callback_data=f"cart:inc:{cart_item_id}"),
            InlineKeyboardButton(text="❌", callback_data=f"cart:del:{cart_item_id}"),
        ]
        buttons.append(row)

    if buttons:
        buttons.append(
            [
                InlineKeyboardButton(
                    text="🗑 Очистить корзину", callback_data="cart:clear"
                )
            ]
        )
        buttons.append(
            [
                InlineKeyboardButton(
                    text="✅ Оформить заказ", callback_data="cart:checkout"
                )
            ]
        )

    return InlineKeyboardMarkup(inline_keyboard=buttons or [])

