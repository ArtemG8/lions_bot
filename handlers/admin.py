from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
    InputMediaPhoto,
)
from pathlib import Path

from config.config import conf
from states.states import AdminProductStates, AdminPromoStates
from handlers.private_user import _build_product_text

router = Router()


def _is_admin(user_id: int) -> bool:
    if not conf.ADMIN_CHAT_ID:
        return False
    try:
        return int(conf.ADMIN_CHAT_ID) == user_id
    except ValueError:
        return False


def _build_admin_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📦 Каталог товаров", callback_data="admin:products"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📞 Запросы менеджеру", callback_data="admin:requests"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔥 Акции", callback_data="admin:promos"
                )
            ],
        ]
    )


async def _send_admin_main_menu(message: Message) -> None:
    kb = _build_admin_main_kb()
    await message.answer("Админ-панель. Выберите раздел:", reply_markup=kb)


@router.message(Command("admin"))
async def admin_entry(message: Message):
    if not _is_admin(message.from_user.id):
        await message.answer("Недостаточно прав для доступа в админ-панель.")
        return

    await _send_admin_main_menu(message)


@router.callback_query(F.data == "admin:menu")
async def admin_menu_from_callback(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    kb = _build_admin_main_kb()
    await callback.message.edit_text(
        "Админ-панель. Выберите раздел:", reply_markup=kb
    )
    await callback.answer()


@router.callback_query(F.data == "admin:promos")
async def admin_promos_menu(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Добавить акцию", callback_data="admin:promo:add"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📋 Список акций", callback_data="admin:promo:list:1"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅ Назад", callback_data="admin:menu"
                )
            ],
        ]
    )

    await callback.message.edit_text(
        "Раздел акций. Выберите действие:",
        reply_markup=kb,
    )
    await callback.answer()


@router.callback_query(F.data == "admin:promo:add")
async def admin_promo_add_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    await state.set_state(AdminPromoStates.add_title)
    await callback.message.answer("Добавление акции.\n\nВведите заголовок акции одним сообщением.")
    await callback.answer()


@router.message(AdminPromoStates.add_title)
async def admin_promo_add_title(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await message.answer("Нет прав.")
        await state.clear()
        return

    title = message.text.strip()
    if not title:
        await message.answer("Заголовок не может быть пустым. Введите заголовок ещё раз.")
        return

    if len(title) > 200:
        title = title[:200]

    await state.update_data(title=title)
    await state.set_state(AdminPromoStates.add_body)
    await message.answer(
        "Теперь введите текст акции одним сообщением.\n"
        "Можно указать условия, сроки действия и т.п."
    )


@router.message(AdminPromoStates.add_body)
async def admin_promo_add_body(message: Message, db, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await message.answer("Нет прав.")
        await state.clear()
        return

    body = message.text.strip() if message.text else ""
    data = await state.get_data()
    title = data.get("title")

    if not title:
        await message.answer("Не удалось определить заголовок акции. Начните заново через /admin.")
        await state.clear()
        return

    row = await db.fetchrow(
        """
        INSERT INTO promotions (title, body, is_active)
        VALUES ($1, $2, TRUE)
        RETURNING id
        """,
        title,
        body,
    )

    await state.clear()
    await message.answer(f"Акция «{title}» (ID {row['id']}) добавлена и включена.")


def _build_promo_title(row) -> str:
    status_icon = "✅" if row["is_active"] else "⏸"
    title = row["title"]
    return f"{status_icon} {row['id']}: {title}"


@router.callback_query(F.data.startswith("admin:promo:list:"))
async def admin_promo_list(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    # Формат: admin:promo:list:<page>
    parts = callback.data.split(":", maxsplit=3)
    page_str = parts[3] if len(parts) > 3 else "1"
    try:
        page = int(page_str)
    except ValueError:
        page = 1
    if page < 1:
        page = 1

    page_size = 10

    total_row = await db.fetchrow(
        "SELECT COUNT(*) AS cnt FROM promotions"
    )
    total_items = total_row["cnt"] if total_row else 0
    total_pages = max((total_items + page_size - 1) // page_size, 1)

    if page > total_pages:
        page = total_pages

    rows = await db.fetch(
        """
        SELECT id, title, is_active, created_at
        FROM promotions
        ORDER BY created_at DESC
        LIMIT $1 OFFSET $2
        """,
        page_size,
        (page - 1) * page_size,
    )

    if not rows:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⬅ К разделу акций", callback_data="admin:promos"
                    )
                ]
            ]
        )
        await callback.message.edit_text("Акций пока нет.", reply_markup=kb)
        await callback.answer()
        return

    buttons: list[list[InlineKeyboardButton]] = []

    buttons.append(
        [
            InlineKeyboardButton(
                text=f"Стр. {page}/{total_pages}", callback_data="admin:nop"
            )
        ]
    )

    for row in rows:
        title = _build_promo_title(row)
        buttons.append(
            [
                InlineKeyboardButton(
                    text=title,
                    callback_data=f"admin:promo:view:{row['id']}:{page}",
                )
            ]
        )

    nav_row: list[InlineKeyboardButton] = []
    if page > 1:
        nav_row.append(
            InlineKeyboardButton(
                text="⬅ Назад",
                callback_data=f"admin:promo:list:{page-1}",
            )
        )
    if page < total_pages:
        nav_row.append(
            InlineKeyboardButton(
                text="Вперёд ➡",
                callback_data=f"admin:promo:list:{page+1}",
            )
        )
    if nav_row:
        buttons.append(nav_row)

    buttons.append(
        [
            InlineKeyboardButton(
                text="⬅ К разделу акций", callback_data="admin:promos"
            )
        ]
    )

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)

    await callback.message.edit_text("Список акций:", reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:promo:view:"))
async def admin_promo_view(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    # Формат: admin:promo:view:<id>:<page>
    parts = callback.data.split(":", maxsplit=4)
    promo_id = int(parts[3])
    page = parts[4] if len(parts) > 4 else "1"

    row = await db.fetchrow(
        """
        SELECT id, title, body, is_active, created_at
        FROM promotions
        WHERE id = $1
        """,
        promo_id,
    )

    if row is None:
        await callback.answer("Акция не найдена.", show_alert=True)
        return

    status_text = "Активна" if row["is_active"] else "Неактивна"
    lines: list[str] = [
        f"Акция №{row['id']}",
        "",
        f"Заголовок: {row['title']}",
        f"Статус: {status_text}",
        f"Создана: {row['created_at']}",
        "",
        "Текст:",
        row["body"] or "",
    ]
    text = "\n".join(lines)

    buttons: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=(
                    "⏸ Выключить акцию"
                    if row["is_active"]
                    else "✅ Включить акцию"
                ),
                callback_data=f"admin:promo:toggle:{promo_id}:{page}",
            )
        ],
        [
            InlineKeyboardButton(
                text="🗑 Удалить акцию",
                callback_data=f"admin:promo:delete:{promo_id}:{page}",
            )
        ],
        [
            InlineKeyboardButton(
                text="⬅ К списку",
                callback_data=f"admin:promo:list:{page}",
            )
        ],
    ]

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)

    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:promo:toggle:"))
async def admin_promo_toggle(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    # Формат: admin:promo:toggle:<id>:<page>
    parts = callback.data.split(":", maxsplit=4)
    promo_id = int(parts[3])
    page = parts[4] if len(parts) > 4 else "1"

    row = await db.fetchrow(
        """
        UPDATE promotions
        SET is_active = NOT is_active
        WHERE id = $1
        RETURNING is_active
        """,
        promo_id,
    )

    if row is None:
        await callback.answer("Акция не найдена.", show_alert=True)
        return

    status_text = "Акция включена." if row["is_active"] else "Акция выключена."

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅ К списку",
                    callback_data=f"admin:promo:list:{page}",
                )
            ]
        ]
    )

    await callback.message.edit_text(status_text, reply_markup=kb)
    await callback.answer(status_text, show_alert=False)


@router.callback_query(F.data.startswith("admin:promo:delete:"))
async def admin_promo_delete(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    # Формат: admin:promo:delete:<id>:<page>
    parts = callback.data.split(":", maxsplit=4)
    promo_id = int(parts[3])
    page = parts[4] if len(parts) > 4 else "1"

    await db.execute(
        "DELETE FROM promotions WHERE id = $1",
        promo_id,
    )

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅ К списку",
                    callback_data=f"admin:promo:list:{page}",
                )
            ]
        ]
    )

    await callback.message.edit_text(f"Акция №{promo_id} удалена.", reply_markup=kb)
    await callback.answer("Акция удалена.", show_alert=False)
@router.callback_query(F.data == "admin:requests")
async def admin_requests_entry(callback: CallbackQuery):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📂 Актуальные",
                    callback_data="admin:req:list:active:1",
                )
            ],
            [
                InlineKeyboardButton(
                    text="✅ Завершённые",
                    callback_data="admin:req:list:completed:1",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅ Назад", callback_data="admin:menu"
                )
            ],
        ]
    )

    await callback.message.edit_text(
        "Раздел запросов менеджеру. Выберите список:",
        reply_markup=kb,
    )
    await callback.answer()


def _build_request_title(row) -> str:
    base = f"№{row['id']}"
    user_part = row.get("full_name") or ""
    if not user_part and row.get("username"):
        user_part = f"@{row['username']}"
    question = (row.get("question") or "").strip().replace("\n", " ")
    if len(question) > 40:
        question = question[:37] + "..."
    parts = [base]
    if user_part:
        parts.append(user_part)
    if question:
        parts.append(f"— {question}")
    return " ".join(parts)


def _build_request_details(row) -> str:
    lines: list[str] = [
        f"Запрос №{row['id']}",
        "",
        f"Статус: {'Актуальный' if row['status'] == 'active' else 'Завершён'}",
        f"Создан: {row['created_at']}",
    ]
    if row.get("closed_at"):
        lines.append(f"Завершён: {row['closed_at']}")
    lines.append("")

    user_line = f"id={row['user_id']}"
    if row.get("full_name"):
        user_line = f"{row['full_name']} ({user_line})"
    if row.get("username"):
        user_line += f", @{row['username']}"
    lines.append(f"Пользователь: {user_line}")

    if row.get("product_id"):
        lines.append(f"Товар ID: {row['product_id']}")

    lines.append("")
    lines.append("Вопрос:")
    lines.append(row.get("question") or "")

    return "\n".join(lines)


@router.callback_query(F.data.startswith("admin:req:list:"))
async def admin_requests_list(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    # Формат: admin:req:list:<status>:<page>
    parts = callback.data.split(":", maxsplit=4)
    status = parts[3] if len(parts) > 3 else "active"
    page_str = parts[4] if len(parts) > 4 else "1"
    try:
        page = int(page_str)
    except ValueError:
        page = 1
    if page < 1:
        page = 1

    page_size = 10

    total_row = await db.fetchrow(
        """
        SELECT COUNT(*) AS cnt
        FROM manager_requests
        WHERE status = $1
        """,
        status,
    )
    total_items = total_row["cnt"] if total_row else 0
    total_pages = max((total_items + page_size - 1) // page_size, 1)

    if page > total_pages:
        page = total_pages

    rows = await db.fetch(
        """
        SELECT
            id,
            user_id,
            username,
            full_name,
            product_id,
            question,
            status,
            created_at,
            closed_at
        FROM manager_requests
        WHERE status = $1
        ORDER BY created_at DESC
        LIMIT $2 OFFSET $3
        """,
        status,
        page_size,
        (page - 1) * page_size,
    )

    if not rows:
        title = "Актуальных запросов нет." if status == "active" else "Завершённых запросов нет."
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="⬅ К разделам", callback_data="admin:requests"
                    )
                ]
            ]
        )
        await callback.message.edit_text(title, reply_markup=kb)
        await callback.answer()
        return

    buttons: list[list[InlineKeyboardButton]] = []

    # Текущая страница
    buttons.append(
        [
            InlineKeyboardButton(
                text=f"Стр. {page}/{total_pages}", callback_data="admin:nop"
            )
        ]
    )

    for row in rows:
        title = _build_request_title(row)
        buttons.append(
            [
                InlineKeyboardButton(
                    text=title,
                    callback_data=f"admin:req:view:{row['id']}:{status}:{page}",
                )
            ]
        )

    nav_row: list[InlineKeyboardButton] = []
    if page > 1:
        nav_row.append(
            InlineKeyboardButton(
                text="⬅ Назад",
                callback_data=f"admin:req:list:{status}:{page-1}",
            )
        )
    if page < total_pages:
        nav_row.append(
            InlineKeyboardButton(
                text="Вперёд ➡",
                callback_data=f"admin:req:list:{status}:{page+1}",
            )
        )
    if nav_row:
        buttons.append(nav_row)

    buttons.append(
        [
            InlineKeyboardButton(
                text="⬅ К разделам", callback_data="admin:requests"
            )
        ]
    )

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)

    header = (
        "📂 Актуальные запросы менеджеру:"
        if status == "active"
        else "✅ Завершённые запросы менеджеру:"
    )

    await callback.message.edit_text(header, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:req:view:"))
async def admin_request_view(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    # Формат: admin:req:view:<id>:<status>:<page>
    parts = callback.data.split(":", maxsplit=5)
    request_id = int(parts[3])
    status = parts[4] if len(parts) > 4 else "active"
    page = parts[5] if len(parts) > 5 else "1"

    row = await db.fetchrow(
        """
        SELECT
            id,
            user_id,
            username,
            full_name,
            product_id,
            question,
            status,
            created_at,
            closed_at
        FROM manager_requests
        WHERE id = $1
        """,
        request_id,
    )

    if row is None:
        await callback.answer("Запрос не найден.", show_alert=True)
        return

    text = _build_request_details(row)

    buttons: list[list[InlineKeyboardButton]] = []
    if row["status"] == "active":
        buttons.append(
            [
                InlineKeyboardButton(
                    text="✅ Отметить завершённым",
                    callback_data=f"admin:req:close:{request_id}:{page}",
                )
            ]
        )
    buttons.append(
        [
            InlineKeyboardButton(
                text="⬅ К списку",
                callback_data=f"admin:req:list:{status}:{page}",
            )
        ]
    )

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)

    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:req:close:"))
async def admin_request_close(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    # Формат: admin:req:close:<id>:<page>
    parts = callback.data.split(":", maxsplit=4)
    request_id = int(parts[3])
    page = parts[4] if len(parts) > 4 else "1"

    await db.execute(
        """
        UPDATE manager_requests
        SET status = 'completed', closed_at = CURRENT_TIMESTAMP
        WHERE id = $1
        """,
        request_id,
    )

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬅ К актуальным",
                    callback_data=f"admin:req:list:active:{page}",
                )
            ]
        ]
    )

    await callback.message.edit_text(
        f"Запрос №{request_id} отмечен как завершённый.", reply_markup=kb
    )
    await callback.answer("Запрос закрыт.", show_alert=False)


@router.callback_query(F.data == "admin:products")
async def admin_products(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    buttons: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text="👟 Кроссовки и кеды", callback_data="admin:cat:light"
            )
        ],
        [
            InlineKeyboardButton(
                text="☀ Летняя обувь", callback_data="admin:cat:summer"
            )
        ],
        [
            InlineKeyboardButton(
                text="❄ Зимняя обувь", callback_data="admin:cat:winter"
            )
        ],
        [
            InlineKeyboardButton(
                text="🎯 Тактическая обувь", callback_data="admin:cat:tactical"
            )
        ],
        [
            InlineKeyboardButton(
                text="Распродажа", callback_data="admin:cat:sale"
            )
        ],
        [
            InlineKeyboardButton(
                text="➕ Добавить товар",
                callback_data="admin:add_product",
            )
        ],
        [
            InlineKeyboardButton(
                text="⬅ Назад в админку",
                callback_data="admin:menu",
            )
        ],
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=buttons)

    await callback.message.edit_text("Админ-каталог. Выберите категорию:", reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:cat:"))
async def admin_category_products(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    parts = callback.data.split(":", maxsplit=3)
    slug = parts[2]
    page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 1
    if page < 1:
        page = 1

    category = await db.fetchrow(
        "SELECT id, name FROM product_categories WHERE slug = $1",
        slug,
    )
    if category is None:
        await callback.answer("Категория не найдена.", show_alert=True)
        return

    page_size = 10

    total_row = await db.fetchrow(
        """
        SELECT COUNT(DISTINCT name) AS cnt
        FROM products
        WHERE category_id = $1
        """,
        category["id"],
    )
    total_items = total_row["cnt"]
    total_pages = max((total_items + page_size - 1) // page_size, 1)

    if page > total_pages:
        page = total_pages

    rows = await db.fetch(
        """
        SELECT
            MIN(id) AS id,
            name,
            MIN(price) AS price
        FROM products
        WHERE category_id = $1
        GROUP BY name
        ORDER BY MIN(id)
        LIMIT $2 OFFSET $3
        """,
        category["id"],
        page_size,
        (page - 1) * page_size,
    )

    if not rows:
        await callback.message.edit_text(
            f"Категория: {category['name']}\n\nВ этой категории пока нет товаров.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="⬅ К категориям", callback_data="admin:products"
                        )
                    ]
                ]
            ),
        )
        await callback.answer()
        return

    buttons: list[list[InlineKeyboardButton]] = []

    # Кнопка с номером страницы (ничего не делает)
    buttons.append(
        [
            InlineKeyboardButton(
                text=f"Стр. {page}/{total_pages}", callback_data="admin:nop"
            )
        ]
    )

    for row in rows:
        title = (
            f"{row['id']}: {row['name']}"
            if row["price"] is None
            else f"{row['id']}: {row['name']} — {row['price']} ₽"
        )
        buttons.append(
            [
                InlineKeyboardButton(
                    text=title,
                    callback_data=f"admin:product:{row['id']}",
                )
            ]
        )

    # Навигация по страницам
    nav_row: list[InlineKeyboardButton] = []
    if page > 1:
        nav_row.append(
            InlineKeyboardButton(
                text="⬅ Назад",
                callback_data=f"admin:cat:{slug}:{page-1}",
            )
        )
    if page < total_pages:
        nav_row.append(
            InlineKeyboardButton(
                text="Вперёд ➡",
                callback_data=f"admin:cat:{slug}:{page+1}",
            )
        )
    if nav_row:
        buttons.append(nav_row)

    buttons.append(
        [
            InlineKeyboardButton(
                text="⬅ К категориям", callback_data="admin:products"
            )
        ]
    )

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)

    await callback.message.edit_text(
        f"Категория: {category['name']}\n\nВыберите товар для редактирования:",
        reply_markup=kb,
    )
    await callback.answer()


@router.callback_query(F.data == "admin:nop")
async def admin_nop(callback: CallbackQuery):
    # Пустой обработчик для технических кнопок в админке
    await callback.answer()


async def _load_product(product_id: int, db):
    return await db.fetchrow(
        """
        SELECT
            id,
            name,
            description,
            price,
            color,
            upper_material,
            sole_type,
            has_insulation,
            is_waterproof
        FROM products
        WHERE id = $1
        """,
        product_id,
    )


def _build_admin_product_text(row) -> str:
    lines: list[str] = [
        f"ID: {row['id']}",
        f"Название: {row['name']}",
        f"Цена: {row['price']} ₽" if row["price"] is not None else "Цена: не указана",
    ]

    if row.get("color"):
        lines.append(f"Цвет: {row['color']}")
    if row.get("upper_material"):
        lines.append(f"Материал верха: {row['upper_material']}")
    if row.get("sole_type"):
        lines.append(f"Тип подошвы: {row['sole_type']}")

    lines.append(
        f"Утепление: {'есть' if row.get('has_insulation') else 'нет'}"
    )
    lines.append(
        f"Водозащита: {'да' if row.get('is_waterproof') else 'нет'}"
    )

    if row.get("description"):
        lines.append("")
        lines.append("Описание:")
        lines.append(row["description"])

    return "\n".join(lines)


def _product_actions_kb(product_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✏ Изменить описание",
                    callback_data=f"admin:edit_desc:{product_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="💰 Изменить цену",
                    callback_data=f"admin:edit_price:{product_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🖼 Изменить фото",
                    callback_data=f"admin:add_photo:{product_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="🗑 Удалить товар",
                    callback_data=f"admin:delete:{product_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅ Назад к списку",
                    callback_data="admin:products",
                )
            ],
        ]
    )


async def _send_product_card_admin(message: Message, product_row, db):
    product_id = product_row["id"]
    text = _build_product_text(product_row)

    photos = await db.fetch(
        """
        SELECT file_id
        FROM product_photos
        WHERE product_id = $1
        ORDER BY position
        """,
        product_id,
    )

    if photos:
        # В админке считаем валидными только:
        # - реально существующие локальные файлы
        # - Telegram file_id (строки без "/" и "\" и не URL).
        valid_local: list[Path] = []
        valid_tg_ids: list[str] = []

        for row in photos:
            ref = row["file_id"]
            p = Path(ref)
            if p.is_file():
                valid_local.append(p)
            else:
                if (
                    "/" not in ref
                    and "\\" not in ref
                    and not ref.startswith("http://")
                    and not ref.startswith("https://")
                ):
                    valid_tg_ids.append(ref)

        # Ограничиваем количество медиа, чтобы не упираться в лимиты Telegram
        # (особенно если кто-то загрузит очень много фото).
        file_inputs: list[str | FSInputFile] = []

        for p in valid_local[:10]:
            file_inputs.append(FSInputFile(p))

        for fid in valid_tg_ids[: 10 - len(file_inputs)]:
            file_inputs.append(fid)

        if not file_inputs:
            # Нет ни одного валидного фото — просто покажем текстовую карточку ниже.
            await message.answer(
                text,
                reply_markup=_product_actions_kb(product_id),
            )
            return

        if len(file_inputs) == 1:
            ref = file_inputs[0]
            await message.answer_photo(
                ref,
                caption=text,
                reply_markup=_product_actions_kb(product_id),
            )
            return

        media: list[InputMediaPhoto] = []
        for ref in file_inputs:
            media.append(InputMediaPhoto(media=ref))

        if media:
            try:
                await message.answer_media_group(media)
            except Exception:
                ref = file_inputs[0]
                await message.answer_photo(
                    ref,
                    caption=text,
                )
                await message.answer(
                    text,
                    reply_markup=_product_actions_kb(product_id),
                )
                return

            await message.answer(
                text,
                reply_markup=_product_actions_kb(product_id),
            )
            return

    await message.answer(
        text,
        reply_markup=_product_actions_kb(product_id),
    )


@router.callback_query(F.data.startswith("admin:product:"))
async def admin_product(callback: CallbackQuery, db, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    product_id = int(callback.data.split(":", maxsplit=2)[2])
    row = await _load_product(product_id, db)

    if row is None:
        await callback.answer("Товар не найден.", show_alert=True)
        return

    await state.clear()
    await state.update_data(product_id=product_id)

    # Показываем админскую карточку товара с фото
    await _send_product_card_admin(callback.message, row, db)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:edit_desc:"))
async def admin_edit_desc_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    product_id = int(callback.data.split(":", maxsplit=2)[2])
    await state.set_state(AdminProductStates.edit_description)
    await state.update_data(product_id=product_id)

    await callback.message.answer(
        f"Введите новое описание для товара ID {product_id} одним сообщением."
    )
    await callback.answer()


@router.message(AdminProductStates.edit_description)
async def admin_edit_desc_finish(message: Message, db, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await message.answer("Нет прав.")
        await state.clear()
        return

    data = await state.get_data()
    product_id = data.get("product_id")

    if not product_id:
        await message.answer("Не удалось определить товар.")
        await state.clear()
        return

    description = message.text.strip()

    await db.execute(
        "UPDATE products SET description = $1 WHERE id = $2",
        description,
        product_id,
    )

    row = await _load_product(product_id, db)

    await state.clear()
    await message.answer("Карточка обновлена и теперь выглядит так:")
    await _send_product_card_admin(message, row, db)


@router.callback_query(F.data.startswith("admin:edit_price:"))
async def admin_edit_price_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    product_id = int(callback.data.split(":", maxsplit=2)[2])
    await state.set_state(AdminProductStates.edit_price)
    await state.update_data(product_id=product_id)

    await callback.message.answer(
        f"Введите новую цену (целое число в рублях) для товара ID {product_id}."
    )
    await callback.answer()


@router.message(AdminProductStates.edit_price)
async def admin_edit_price_finish(message: Message, db, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await message.answer("Нет прав.")
        await state.clear()
        return

    data = await state.get_data()
    product_id = data.get("product_id")

    if not product_id:
        await message.answer("Не удалось определить товар.")
        await state.clear()
        return

    text = message.text.strip().replace(" ", "")
    if not text.isdigit():
        await message.answer("Цена должна быть целым числом. Попробуйте ещё раз или /admin для выхода.")
        return

    price = int(text)

    await db.execute(
        "UPDATE products SET price = $1 WHERE id = $2",
        price,
        product_id,
    )

    row = await _load_product(product_id, db)

    await state.clear()
    await message.answer("Карточка обновлена и теперь выглядит так:")
    await _send_product_card_admin(message, row, db)


@router.callback_query(F.data.startswith("admin:add_photo:"))
async def admin_add_photo_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    product_id = int(callback.data.split(":", maxsplit=2)[2])
    await state.set_state(AdminProductStates.add_photo)
    await state.update_data(product_id=product_id, new_photos=[])

    await callback.message.answer(
        f"Отправьте одно или несколько фото товара (как фото, не как файл) для товара ID {product_id} подряд.\n"
        f"Когда закончите, отправьте текст «готово»."
    )
    await callback.answer()


@router.message(AdminProductStates.add_photo)
async def admin_add_photo_finish(message: Message, db, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await message.answer("Нет прав.")
        await state.clear()
        return

    data = await state.get_data()
    product_id = data.get("product_id")

    if not product_id:
        await message.answer("Не удалось определить товар.")
        await state.clear()
        return

    # Завершение ввода фото
    if message.text and message.text.lower().strip() == "готово":
        new_photos: list[str] = data.get("new_photos", [])
        if not new_photos:
            await message.answer(
                "Вы ещё не отправили ни одного фото. Отправьте хотя бы одно фото или /admin для выхода."
            )
            return

        await db.execute(
            "DELETE FROM product_photos WHERE product_id = $1",
            product_id,
        )

        for pos, file_id in enumerate(new_photos):
            await db.execute(
                """
                INSERT INTO product_photos (product_id, file_id, position)
                VALUES ($1, $2, $3)
                """,
                product_id,
                file_id,
                pos,
            )

        row = await _load_product(product_id, db)

        await state.clear()
        await message.answer("Карточка обновлена и теперь выглядит так:")
        await _send_product_card_admin(message, row, db)
        return

    if not message.photo:
        await message.answer(
            "Нужно отправить именно фото. Либо отправьте фото, либо текст «готово» для завершения."
        )
        return

    file = message.photo[-1]
    file_id = file.file_id

    new_photos: list[str] = data.get("new_photos", [])
    new_photos.append(file_id)
    await state.update_data(new_photos=new_photos)

    await message.answer(
        "Фото добавлено. Отправьте ещё фото или текст «готово», чтобы сохранить изменения."
    )


@router.callback_query(F.data.startswith("admin:delete:"))
async def admin_delete_start(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    product_id = int(callback.data.split(":", maxsplit=2)[2])

    row = await _load_product(product_id, db)
    if row is None:
        await callback.answer("Товар не найден.", show_alert=True)
        return

    text = _build_admin_product_text(row) + "\n\nУдалить этот товар?"

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Да, удалить",
                    callback_data=f"admin:delete_confirm:{product_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="❌ Отмена",
                    callback_data=f"admin:product:{product_id}",
                )
            ],
        ]
    )

    await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:delete_confirm:"))
async def admin_delete_confirm(callback: CallbackQuery, db):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    product_id = int(callback.data.split(":", maxsplit=2)[2])

    await db.execute("DELETE FROM products WHERE id = $1", product_id)

    await callback.message.edit_text("Товар удалён.")
    await callback.answer("Товар удалён.", show_alert=False)


@router.callback_query(F.data == "admin:add_product")
async def admin_add_product_start(callback: CallbackQuery, state: FSMContext):
    if not _is_admin(callback.from_user.id):
        await callback.answer("Нет прав.", show_alert=True)
        return

    await state.set_state(AdminProductStates.add_category_slug)
    await callback.message.answer(
        "Добавление нового товара.\n"
        "Введите slug категории (light, summer, winter, tactical, sale)."
    )
    await callback.answer()


@router.message(AdminProductStates.add_category_slug)
async def admin_add_product_category(message: Message, db, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await message.answer("Нет прав.")
        await state.clear()
        return

    slug = message.text.strip()

    row = await db.fetchrow(
        "SELECT id FROM product_categories WHERE slug = $1",
        slug,
    )

    if row is None:
        # Создаём категорию в конец списка
        pos_row = await db.fetchrow(
            "SELECT COALESCE(MAX(position) + 1, 0) AS pos FROM product_categories"
        )
        next_position = pos_row["pos"]

        row = await db.fetchrow(
            """
            INSERT INTO product_categories (name, slug, position)
            VALUES ($1, $2, $3)
            RETURNING id
            """,
            slug,
            slug,
            next_position,
        )

    await state.update_data(category_id=row["id"])
    await state.set_state(AdminProductStates.add_name)
    await message.answer("Введите название товара.")


@router.message(AdminProductStates.add_name)
async def admin_add_product_name(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await message.answer("Нет прав.")
        await state.clear()
        return

    name = message.text.strip()
    if not name:
        await message.answer("Название не может быть пустым. Введите название ещё раз.")
        return

    if len(name) > 150:
        name = name[:150]

    await state.update_data(name=name)
    await state.set_state(AdminProductStates.add_price)
    await message.answer("Введите цену (целое число в рублях).")


@router.message(AdminProductStates.add_price)
async def admin_add_product_price(message: Message, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await message.answer("Нет прав.")
        await state.clear()
        return

    text = message.text.strip().replace(" ", "")
    if not text.isdigit():
        await message.answer("Цена должна быть целым числом. Попробуйте ещё раз.")
        return

    price = int(text)
    await state.update_data(price=price)
    await state.set_state(AdminProductStates.add_description)
    await message.answer(
        "Введите описание товара одним сообщением.\n"
        "Если хотите оставить описание пустым, отправьте «-»."
    )


@router.message(AdminProductStates.add_description)
async def admin_add_product_description(message: Message, db, state: FSMContext):
    if not _is_admin(message.from_user.id):
        await message.answer("Нет прав.")
        await state.clear()
        return

    description_raw = message.text.strip()
    description = None if description_raw == "-" else description_raw

    data = await state.get_data()
    category_id = data.get("category_id")
    name = data.get("name")
    price = data.get("price")

    if not category_id or not name or price is None:
        await message.answer("Не удалось собрать данные товара. Начните заново через /admin.")
        await state.clear()
        return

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
        price,
        None,
        None,
        None,
        False,
        False,
        False,
    )

    product_id = product_row["id"]

    row = await _load_product(product_id, db)

    await state.clear()
    await message.answer("Новый товар создан. Карточка выглядит так:")
    await _send_product_card_admin(message, row, db)

