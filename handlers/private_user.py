from aiogram import Router, F, Bot
from aiogram.filters import Command, CommandStart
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
from lexicon.lexicon_ru import LEXICON_RU
from keyboards.flow_kb import (
    get_main_menu_kb,
    get_categories_kb,
    get_product_card_kb,
    get_cart_kb,
)
from states.states import CheckoutStates, ContactManagerStates

router = Router()


ORDER_STATUS_TITLES = {
    "new": "Новый",
    "confirmed": "Подтверждён",
    "assembling": "В сборке",
    "shipped": "Отправлен",
    "completed": "Завершён",
}


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        text=LEXICON_RU["start"],
        reply_markup=get_main_menu_kb(),
    )


@router.message(Command("catalog"))
@router.message(F.text == "🥾 Каталог")
async def open_catalog(message: Message) -> None:
    await message.answer(
        text=LEXICON_RU["catalog"],
        reply_markup=get_categories_kb(),
    )


@router.message(F.text == "🔥 Акции")
async def promotions(message: Message, db) -> None:
    rows = await db.fetch(
        """
        SELECT title, body
        FROM promotions
        WHERE is_active = TRUE
        ORDER BY created_at DESC
        """
    )

    if not rows:
        await message.answer(LEXICON_RU.get("promotions_empty", "Сейчас нет активных акций."))
        return

    lines: list[str] = [LEXICON_RU["promotions"], ""]
    for row in rows:
        title = row["title"]
        body = row["body"]
        lines.append(f"🔹 {title}")
        if body:
            lines.append(body)
        lines.append("")

    text = "\n".join(lines).rstrip()
    await message.answer(text)


@router.message(F.text == "👤 Личный кабинет")
async def profile(message: Message, db) -> None:
    user_id = message.from_user.id

    rows = await db.fetch(
        """
        SELECT id, status, total_amount, created_at
        FROM orders
        WHERE user_id = $1
        ORDER BY id DESC
        LIMIT 10
        """,
        user_id,
    )

    if not rows:
        await message.answer(
            f"{LEXICON_RU['profile']}\n\n{LEXICON_RU['profile_no_orders']}"
        )
        return

    lines: list[str] = [LEXICON_RU["profile_orders_title"], ""]
    for row in rows:
        status_title = ORDER_STATUS_TITLES.get(row["status"], row["status"])
        lines.append(
            f"№{row['id']} — {row['total_amount']} ₽ — {status_title}"
        )

    lines.append("")
    lines.append("Чтобы повторить заказ, выберите его ниже.")

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"🔁 Повторить заказ №{row['id']}",
                    callback_data=f"order:repeat:{row['id']}",
                )
            ]
            for row in rows
        ]
    )

    await message.answer("\n".join(lines), reply_markup=kb)


@router.message(F.text == "📦 Доставка и оплата")
async def delivery(message: Message) -> None:
    await message.answer(LEXICON_RU["delivery"])


@router.message(F.text == "📞 Связь с менеджером")
async def contact_manager(message: Message, state: FSMContext) -> None:
    await state.set_state(ContactManagerStates.waiting_question)
    await state.update_data(contact_source="menu", product_id=None)
    await message.answer(LEXICON_RU["contact"])


def _code_to_category_slug(code: str) -> str | None:
    mapping = {
        "summer": "summer",
        "winter": "winter",
        "tactical": "tactical",
        "light": "light",
        "sale": "sale",
    }
    return mapping.get(code)


def _build_product_text(row) -> str:
    parts: list[str] = [row["name"]]

    if row.get("price") is not None:
        parts.append(f"\nЦена: {row['price']} ₽")

    if row.get("color"):
        parts.append(f"Цвет: {row['color']}")

    if row.get("upper_material"):
        parts.append(f"Материал верха: {row['upper_material']}")

    if row.get("sole_type"):
        parts.append(f"Тип подошвы: {row['sole_type']}")

    parts.append(
        f"Утепление: {'есть' if row.get('has_insulation') else 'нет'}"
    )
    parts.append(
        f"Водозащита: {'да' if row.get('is_waterproof') else 'нет'}"
    )

    if row.get("description"):
        parts.append("")
        parts.append(row["description"])

    return "\n".join(parts)


async def _send_product_card(callback: CallbackQuery, product_row, db):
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
        # Валидными считаем:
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

        file_inputs: list[str | FSInputFile] = []

        # Локальные файлы: если первый имеет суффикс "-1", добираем весь сет
        if valid_local:
            first_path = valid_local[0]
            stems = [first_path]
            stem = first_path.stem
            suffix = first_path.suffix

            if stem.endswith("-1"):
                base = stem[:-2]
                for p in sorted(first_path.parent.glob(f"{base}-*{suffix}")):
                    if p.is_file():
                        stems.append(p)

            unique_paths: list[Path] = []
            for p in stems:
                if p not in unique_paths:
                    unique_paths.append(p)

            for p in unique_paths[:10]:
                file_inputs.append(FSInputFile(p))

        # Добавляем Telegram file_id до лимита из 10 медиа
        for fid in valid_tg_ids[: 10 - len(file_inputs)]:
            file_inputs.append(fid)

        if not file_inputs:
            # Нет ни одного валидного фото — просто покажем текстовую карточку ниже.
            await callback.message.answer(
                text,
                reply_markup=get_product_card_kb(product_id),
            )
            return

        if len(file_inputs) == 1:
            ref = file_inputs[0]
            await callback.message.answer_photo(
                ref,
                caption=text,
                reply_markup=get_product_card_kb(product_id),
            )
            return

        # Несколько фото: отправляем альбом (media group) как одно сообщение
        media: list[InputMediaPhoto] = []
        for ref in file_inputs:
            media.append(InputMediaPhoto(media=ref))

        if media:
            try:
                # Отправляем альбом без описания
                await callback.message.answer_media_group(media)
            except Exception:
                # Если альбом не ушёл, упадём обратно к одному фото
                ref = file_inputs[0]
                await callback.message.answer_photo(
                    ref,
                    caption=text,
                )
                await callback.message.answer(
                    text,
                    reply_markup=get_product_card_kb(product_id),
                )
                return

            # После успешного альбома один раз шлём текст с кнопками
            await callback.message.answer(
                text,
                reply_markup=get_product_card_kb(product_id),
            )
            return

    await callback.message.answer(
        text,
        reply_markup=get_product_card_kb(product_id),
    )


@router.callback_query(F.data.startswith("cat:"))
async def show_category(callback: CallbackQuery, db):
    code = callback.data.split(":", maxsplit=1)[1]
    slug = _code_to_category_slug(code)

    if slug is None:
        await callback.answer("Категория не найдена.", show_alert=True)
        return

    category = await db.fetchrow(
        "SELECT id, name FROM product_categories WHERE slug = $1",
        slug,
    )
    if category is None:
        await callback.answer("Категория ещё не настроена.", show_alert=True)
        return

    products = await db.fetch(
        """
        SELECT
            id,
            name,
            price
        FROM products
        WHERE category_id = $1
        ORDER BY id
        LIMIT 50
        """,
        category["id"],
    )

    if not products:
        await callback.answer("В этой категории пока нет товаров.", show_alert=True)
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{row['name']}" if row["price"] is None else f"{row['name']} — {row['price']} ₽",
                    callback_data=f"prod:{row['id']}",
                )
            ]
            for row in products
        ]
    )

    await callback.message.edit_text(
        f"Категория: {category['name']}\n\nВыберите модель:",
        reply_markup=kb,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("prod:"))
async def show_product(callback: CallbackQuery, db):
    product_id = int(callback.data.split(":", maxsplit=1)[1])

    product = await db.fetchrow(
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

    if product is None:
        await callback.answer("Товар не найден.", show_alert=True)
        return

    await _send_product_card(callback, product, db)
    await callback.answer()


@router.callback_query(F.data.startswith("sizes:"))
async def show_sizes_table(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer(LEXICON_RU["sizes_table"])


@router.callback_query(F.data.startswith("question:"))
async def ask_question(callback: CallbackQuery, state: FSMContext):
    # Пользователь задаёт вопрос из карточки товара
    product_id_raw = callback.data.split(":", maxsplit=1)[1]
    try:
        product_id = int(product_id_raw)
    except ValueError:
        product_id = None

    await state.set_state(ContactManagerStates.waiting_question)
    await state.update_data(contact_source="product", product_id=product_id)

    await callback.answer("Напишите ваш вопрос в чате, менеджер свяжется с вами.")
    await callback.message.answer(
        "Напишите, пожалуйста, ваш вопрос. Менеджер свяжется с вами в ближайшее время."
    )


@router.callback_query(F.data.startswith("add_to_cart:"))
async def add_to_cart(callback: CallbackQuery, db):
    # Пока карточки товаров заглушки, но корзину уже сохраняем в БД.
    product_id = int(callback.data.split(":", maxsplit=1)[1])
    user_id = callback.from_user.id

    await db.execute(
        """
        INSERT INTO cart_items (user_id, product_id, quantity)
        VALUES ($1, $2, 1)
        ON CONFLICT (user_id, product_id)
        DO UPDATE SET quantity = cart_items.quantity + 1
        """,
        user_id,
        product_id,
    )

    await callback.answer("Товар добавлен в корзину.", show_alert=False)


@router.message(ContactManagerStates.waiting_question)
async def handle_contact_question(
    message: Message, db, state: FSMContext, bot: Bot
):
    text = (message.text or "").strip()
    if not text:
        await message.answer("Пожалуйста, напишите текст вашего вопроса.")
        return

    data = await state.get_data()
    product_id = data.get("product_id")

    user = message.from_user
    full_name = user.full_name
    username = user.username

    row = await db.fetchrow(
        """
        INSERT INTO manager_requests (
            user_id,
            username,
            full_name,
            product_id,
            question,
            status
        )
        VALUES ($1, $2, $3, $4, $5, 'active')
        RETURNING id, created_at
        """,
        user.id,
        username,
        full_name,
        product_id,
        text,
    )

    await state.clear()

    await message.answer(
        "Спасибо! Ваш вопрос передан менеджеру. Мы свяжемся с вами в ближайшее время."
    )

    if conf.ADMIN_CHAT_ID:
        try:
            admin_message_parts = [
                f"📞 Новый запрос менеджеру №{row['id']}",
                "",
                f"Пользователь: {full_name} (id={user.id})",
            ]
            if username:
                admin_message_parts.append(f"Username: @{username}")
            if product_id:
                admin_message_parts.append(f"Товар ID: {product_id}")
            admin_message_parts.append("")
            admin_message_parts.append("Вопрос:")
            admin_message_parts.append(text)

            await bot.send_message(
                int(conf.ADMIN_CHAT_ID), "\n".join(admin_message_parts)
            )
        except Exception:
            # Не ломаем пользовательский поток при ошибке уведомления админа
            pass


async def _load_cart(user_id: int, db):
    return await db.fetch(
        """
        SELECT
            ci.id AS cart_item_id,
            ci.quantity,
            ci.product_id,
            p.name,
            p.price
        FROM cart_items ci
        JOIN products p ON p.id = ci.product_id
        WHERE ci.user_id = $1
        ORDER BY ci.id
        """,
        user_id,
    )


def _format_cart_text(items) -> str:
    if not items:
        return LEXICON_RU["cart_empty"]

    lines = [LEXICON_RU["cart_title"], ""]
    total = 0

    for idx, item in enumerate(items, start=1):
        name = item["name"]
        price = item["price"]
        qty = item["quantity"]
        line_total = price * qty
        total += line_total
        lines.append(f"{idx}) {name} — {price} ₽ × {qty} = {line_total} ₽")

    lines.append("")
    lines.append(f"Итого: {total} ₽")
    return "\n".join(lines)


async def _update_cart_message(message: Message, user_id: int, db):
    items = await _load_cart(user_id, db)
    text = _format_cart_text(items)
    if items:
        await message.edit_text(text, reply_markup=get_cart_kb(items))
    else:
        await message.edit_text(text)


@router.message(Command("cart"))
@router.message(F.text == "🛒 Корзина")
async def show_cart(message: Message, db):
    user_id = message.from_user.id
    items = await _load_cart(user_id, db)

    if not items:
        await message.answer(LEXICON_RU["cart_empty"])
        return

    text = _format_cart_text(items)
    await message.answer(text, reply_markup=get_cart_kb(items))


@router.callback_query(F.data.startswith("cart:inc:"))
async def cart_inc(callback: CallbackQuery, db):
    user_id = callback.from_user.id
    cart_item_id = int(callback.data.split(":", maxsplit=2)[2])

    await db.execute(
        "UPDATE cart_items SET quantity = quantity + 1 WHERE id = $1 AND user_id = $2",
        cart_item_id,
        user_id,
    )
    await _update_cart_message(callback.message, user_id, db)
    await callback.answer()


@router.callback_query(F.data.startswith("cart:dec:"))
async def cart_dec(callback: CallbackQuery, db):
    user_id = callback.from_user.id
    cart_item_id = int(callback.data.split(":", maxsplit=2)[2])

    row = await db.fetchrow(
        "SELECT quantity FROM cart_items WHERE id = $1 AND user_id = $2",
        cart_item_id,
        user_id,
    )
    if row is None:
        await callback.answer("Позиция не найдена в корзине.", show_alert=False)
        return

    if row["quantity"] <= 1:
        await db.execute(
            "DELETE FROM cart_items WHERE id = $1 AND user_id = $2",
            cart_item_id,
            user_id,
        )
    else:
        await db.execute(
            "UPDATE cart_items SET quantity = quantity - 1 WHERE id = $1 AND user_id = $2",
            cart_item_id,
            user_id,
        )

    await _update_cart_message(callback.message, user_id, db)
    await callback.answer()


@router.callback_query(F.data.startswith("cart:del:"))
async def cart_delete(callback: CallbackQuery, db):
    user_id = callback.from_user.id
    cart_item_id = int(callback.data.split(":", maxsplit=2)[2])

    await db.execute(
        "DELETE FROM cart_items WHERE id = $1 AND user_id = $2",
        cart_item_id,
        user_id,
    )
    await _update_cart_message(callback.message, user_id, db)
    await callback.answer("Позиция удалена.", show_alert=False)


@router.callback_query(F.data == "cart:clear")
async def cart_clear(callback: CallbackQuery, db):
    user_id = callback.from_user.id
    await db.execute("DELETE FROM cart_items WHERE user_id = $1", user_id)

    await callback.message.edit_text(LEXICON_RU["cart_cleared"])
    await callback.answer()


@router.callback_query(F.data == "cart:checkout")
async def cart_checkout(callback: CallbackQuery, db, state: FSMContext):
    user_id = callback.from_user.id
    items = await _load_cart(user_id, db)

    if not items:
        await callback.answer("Корзина пуста.", show_alert=True)
        return

    cart_text = _format_cart_text(items)
    await state.update_data(cart_preview=cart_text)
    await state.set_state(CheckoutStates.full_name)

    await callback.message.edit_text(
        cart_text
        + "\n\n"
        + LEXICON_RU["checkout_intro"]
        + "\n\nШаг 1/5: отправьте, пожалуйста, ваше ФИО."
    )
    await callback.answer()


@router.message(CheckoutStates.full_name)
async def checkout_full_name(message: Message, state: FSMContext):
    await state.update_data(full_name=message.text.strip())
    await state.set_state(CheckoutStates.phone)
    await message.answer("Шаг 2/5: 📞 отправьте номер телефона.")


@router.message(CheckoutStates.phone)
async def checkout_phone(message: Message, state: FSMContext):
    await state.update_data(phone=message.text.strip())
    await state.set_state(CheckoutStates.city)
    await message.answer("Шаг 3/5: 🏙 Укажите город.")


@router.message(CheckoutStates.city)
async def checkout_city(message: Message, state: FSMContext):
    await state.update_data(city=message.text.strip())
    await state.set_state(CheckoutStates.address)
    await message.answer(
        "Шаг 4/5: 📦 Адрес доставки или отделение службы доставки."
    )


@router.message(CheckoutStates.address)
async def checkout_address(message: Message, state: FSMContext):
    await state.update_data(address=message.text.strip())
    await state.set_state(CheckoutStates.payment_method)
    await message.answer(
        "Шаг 5/5: 💳 Способ оплаты.\n\n"
        "Пока доступен один вариант: онлайн-оплата через ЮKassa (заглушка).\n"
        "Отправьте любое сообщение, чтобы подтвердить этот способ."
    )


@router.message(CheckoutStates.payment_method)
async def checkout_payment(message: Message, state: FSMContext):
    await state.update_data(payment_method="yookassa_demo")
    data = await state.get_data()

    summary = (
        "Проверьте данные заказа:\n\n"
        f"ФИО: {data.get('full_name')}\n"
        f"Телефон: {data.get('phone')}\n"
        f"Город: {data.get('city')}\n"
        f"Адрес: {data.get('address')}\n"
        f"Оплата: Онлайн (ЮKassa, заглушка)\n\n"
        "Если всё верно, отправьте «Да» для подтверждения."
    )

    await state.set_state(CheckoutStates.confirm)
    await message.answer(summary)


@router.message(CheckoutStates.confirm)
async def checkout_confirm(message: Message, db, state: FSMContext, bot: Bot):
    if message.text.lower().strip() not in ("да", "подтверждаю", "ok", "ок"):
        await message.answer(
            "Если всё верно, отправьте «Да» для подтверждения."
        )
        return

    user_id = message.from_user.id
    data = await state.get_data()

    items = await _load_cart(user_id, db)
    if not items:
        await message.answer("Корзина пуста, оформление отменено.")
        await state.clear()
        return

    total = sum(item["price"] * item["quantity"] for item in items)

    order_row = await db.fetchrow(
        """
        INSERT INTO orders (
            user_id, full_name, phone, city, address,
            payment_method, status, total_amount
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
        RETURNING id, created_at
        """,
        user_id,
        data.get("full_name"),
        data.get("phone"),
        data.get("city"),
        data.get("address"),
        data.get("payment_method", "yookassa_demo"),
        "new",
        total,
    )

    order_id = order_row["id"]

    for item in items:
        await db.execute(
            """
            INSERT INTO order_items (order_id, product_id, quantity, price)
            VALUES ($1, $2, $3, $4)
            """,
            order_id,
            item["product_id"],
            item["quantity"],
            item["price"],
        )

    await db.execute("DELETE FROM cart_items WHERE user_id = $1", user_id)
    await state.clear()

    await message.answer(
        f"✅ Заказ №{order_id} оформлен!\n\n"
        "Мы свяжемся с вами для подтверждения и уточнения деталей."
    )

    if conf.ADMIN_CHAT_ID:
        try:
            await bot.send_message(
                int(conf.ADMIN_CHAT_ID),
                f"📦 Новый заказ №{order_id}\n"
                f"Пользователь: {data.get('full_name')} (id={user_id})\n"
                f"Телефон: {data.get('phone')}\n"
                f"Город: {data.get('city')}\n"
                f"Адрес: {data.get('address')}\n"
                f"Сумма: {total} ₽\n\n"
                f"{_format_cart_text(items)}",
            )
        except Exception:
            # Игнорируем ошибки уведомления админа, чтобы не ломать поток пользователя
            pass


@router.callback_query(F.data == "cart:nop")
async def cart_nop(callback: CallbackQuery):
    # Ничего не делаем, просто закрываем "часики".
    await callback.answer()


@router.callback_query(F.data.startswith("order:repeat:"))
async def repeat_order(callback: CallbackQuery, db):
    user_id = callback.from_user.id
    order_id = int(callback.data.split(":", maxsplit=2)[2])

    order = await db.fetchrow(
        "SELECT id FROM orders WHERE id = $1 AND user_id = $2",
        order_id,
        user_id,
    )
    if order is None:
        await callback.answer("Заказ не найден.", show_alert=True)
        return

    items = await db.fetch(
        """
        SELECT product_id, quantity
        FROM order_items
        WHERE order_id = $1
        """,
        order_id,
    )

    if not items:
        await callback.answer("У этого заказа нет позиций.", show_alert=True)
        return

    await db.execute("DELETE FROM cart_items WHERE user_id = $1", user_id)

    for item in items:
        await db.execute(
            """
            INSERT INTO cart_items (user_id, product_id, quantity)
            VALUES ($1, $2, $3)
            ON CONFLICT (user_id, product_id)
            DO UPDATE SET quantity = EXCLUDED.quantity
            """,
            user_id,
            item["product_id"],
            item["quantity"],
        )

    await callback.answer("Товары из заказа добавлены в корзину.")
    await callback.message.answer("Заказ повторён. Ваша корзина:")

    # Переиспользуем хэндлер корзины
    await show_cart(callback.message, db)