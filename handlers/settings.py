from aiogram import Router, types, F
from aiogram.filters import Command
import db
from config import ADMIN_USER_ID
from keyboards import back_to_menu_kb, settings_menu_kb, time_settings_kb
from loader import bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import payments

router = Router()


@router.callback_query(F.data == "settings")
async def settings_menu(callback: types.CallbackQuery):
    await callback.message.edit_text("⚙️ **Настройки**\n\nВыбери раздел:", reply_markup=settings_menu_kb, parse_mode="Markdown")
    await callback.answer()


@router.callback_query(F.data == "settings_time")
async def settings_time(callback: types.CallbackQuery):
    user_data = db.get_user_state(callback.from_user.id)
    mh = 6
    eh = 18
    if user_data and "morning_hour" in user_data:
        mh = user_data["morning_hour"]
        eh = user_data["evening_hour"]
    text = f"⏰ **Время рассылки**\n\nСейчас: утро **{mh}:00 UTC** ({mh+3}:00 МСК) / вечер **{eh}:00 UTC** ({eh+3}:00 МСК)\n\nВыбери новое время:"
    await callback.message.edit_text(text, reply_markup=time_settings_kb, parse_mode="Markdown")
    await callback.answer()


@router.callback_query(F.data.startswith("time_"))
async def set_time(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    morning = int(parts[1])
    evening = int(parts[2])
    db.set_user_time(callback.from_user.id, morning, evening)
    await callback.message.edit_text(
        f"✅ Время сохранено!\n\nУтро: **{morning}:00 UTC** ({morning+3}:00 МСК)\nВечер: **{evening}:00 UTC** ({evening+3}:00 МСК)",
        reply_markup=settings_menu_kb, parse_mode="Markdown"
    )
    await callback.answer()


@router.callback_query(F.data == "subscribe")
async def subscribe_info(callback: types.CallbackQuery):
    if db.is_premium(callback.from_user.id):
        await callback.message.edit_text(
            "✅ У тебя активна Premium-подписка. Спасибо, что ты с нами!",
            reply_markup=back_to_menu_kb
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        "⚙️ **Premium-подписка**\n\n"
        "• Персональные задания каждый день\n"
        "• AI-анализ дневника\n"
        "• Утренние и вечерние сообщения\n\n"
        "Выбери тариф:",
        reply_markup=subs_plans_kb(), parse_mode="Markdown"
    )
    await callback.answer()


def subs_plans_kb():
    """Клавиатура выбора тарифа"""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"💳 Месяц — {payments.get_month_price()}₽", callback_data="buy_month")],
            [InlineKeyboardButton(text=f"💳 Год — {payments.get_year_price()}₽ (выгодно)", callback_data="buy_year")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="settings")]
        ]
    )


@router.callback_query(F.data.startswith("buy_"))
async def buy_subscription(callback: types.CallbackQuery):
    """Создаёт платёж через ЮKassa и выдаёт ссылку"""
    if db.is_premium(callback.from_user.id):
        await callback.answer("У тебя уже есть активная подписка", show_alert=True)
        return

    plan = callback.data.split("_")[-1]
    if plan == "month":
        amount = payments.get_month_price()
        days = 30
        desc = "Premium-подписка «После любви» на месяц"
    else:
        amount = payments.get_year_price()
        days = 365
        desc = "Premium-подписка «После любви» на год"

    await callback.answer("Создаю платёж...")

    payment = await payments.create_payment(amount, desc, callback.from_user.id)
    if not payment or not payment.get("confirmation_url"):
        await callback.message.edit_text(
            "❌ Не удалось создать платёж. Попробуй позже или обратись к администратору.",
            reply_markup=back_to_menu_kb
        )
        return

    pay_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💳 Перейти к оплате", url=payment["confirmation_url"])],
            [InlineKeyboardButton(text="✅ Я оплатил(а)", callback_data=f"check_payment_{payment['payment_id']}")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="subscribe")]
        ]
    )
    await callback.message.edit_text(
        f"💳 **Оплата через ЮKassa**\n\n"
        f"Сумма: **{amount}₽**\n"
        f"Тариф: {'месяц' if plan == 'month' else 'год'}\n\n"
        "Нажми «Перейти к оплате», заверши платёж, затем вернись и нажми «Я оплатил(а)».",
        reply_markup=pay_kb, parse_mode="Markdown"
    )


@router.callback_query(F.data.startswith("check_payment_"))
async def check_payment(callback: types.CallbackQuery):
    """Проверяет статус платежа в ЮKassa"""
    payment_id = callback.data.split("_", 2)[2]
    user = callback.from_user

    status = await payments.get_payment_status(payment_id)
    if status == "succeeded":
        # Определяем срок подписки по сумме (можно уточнить из БД)
        days = 30  # По умолчанию месяц
        db.activate_premium(user.id, days=days)
        await callback.message.edit_text(
            "🎉 **Оплата прошла успешно!** Premium-подписка активирована.",
            reply_markup=back_to_menu_kb, parse_mode="Markdown"
        )
        # Уведомляем админа
        await notify_admin_payment(user, days)
    else:
        await callback.answer("Оплата ещё не подтверждена. Заверши платёж и попробуй снова.", show_alert=True)
    await callback.answer()


async def notify_admin_payment(user: types.User, days: int = 30):
    """Уведомляет администратора об успешной оплате"""
    status = db.get_premium_status(user.id)
    until = status.get("premium_until", "")[:10] if status else ""
    await bot.send_message(
        chat_id=ADMIN_USER_ID,
        text=(
            f"💰 **Успешная оплата через ЮKassa!**\n\n"
            f"Пользователь: @{user.username or 'нет username'}\n"
            f"ID: {user.id}\n"
            f"Имя: {user.first_name or '—'}\n"
            f"Срок подписки: {days} дней\n"
            f"Действует до: {until}"
        )
    )


# ===== Админ: кнопка активации (устаревшая, оставлена для обратной совместимости) =====

@router.callback_query(F.data.startswith("admin_activate_"))
async def admin_activate(callback: types.CallbackQuery):
    if callback.from_user.id != ADMIN_USER_ID:
        await callback.answer("Нет доступа", show_alert=True)
        return
    user_id = int(callback.data.split("_")[-1])
    if db.activate_premium(user_id, days=365):
        await callback.message.edit_text(
            f"✅ Premium активирован для {user_id}",
            reply_markup=None
        )
        try:
            await bot.send_message(user_id, "🎉 Твоя Premium-подписка активирована администратором!")
        except Exception:
            await callback.message.answer("Юзер не найден в чатах.")
    else:
        await callback.message.edit_text(
            f"❌ Пользователь {user_id} не найден в БД. Сначала нужно пройти /start."
        )
    await callback.answer()


@router.message(Command("activate"))
async def cmd_activate(message: types.Message):
    if message.from_user.id != ADMIN_USER_ID:
        return
    try:
        user_id = int(message.text.split()[1])
        if db.activate_premium(user_id, days=365):
            await message.answer(f"✅ Premium активирован для {user_id} (на год)")
            try:
                await bot.send_message(user_id, "🎉 Твоя Premium-подписка активирована администратором!")
            except Exception:
                await message.answer("Юзер не найден в чатах (не начинал диалог с ботом).")
        else:
            await message.answer(f"❌ Пользователь {user_id} не найден в БД. Сначала нужно пройти /start.")
    except (IndexError, ValueError):
        await message.answer("Использование: /activate user_id")


@router.message(Command("deactivate"))
async def cmd_deactivate(message: types.Message):
    """Отключает Premium у пользователя (только админ)"""
    if message.from_user.id != ADMIN_USER_ID:
        return
    try:
        user_id = int(message.text.split()[1])
        if db.deactivate_premium(user_id):
            await message.answer(f"✅ Premium отключён для {user_id}")
            try:
                await bot.send_message(user_id, "Твоя Premium-подписка была отключена администратором.")
            except Exception:
                pass
        else:
            await message.answer(f"❌ Пользователь {user_id} не найден в БД.")
    except (IndexError, ValueError):
        await message.answer("Использование: /deactivate user_id")


@router.message(Command("subscribers"))
async def cmd_subscribers(message: types.Message):
    """Список всех Premium-пользователей (только админ)"""
    if message.from_user.id != ADMIN_USER_ID:
        return
    users = db.get_premium_users()
    if not users:
        await message.answer("Нет активных Premium-подписок.")
        return

    lines = ["👥 **Premium-подписчики:**\n"]
    for u in users:
        until = u.get("premium_until", "?")
        if until:
            until = until[:10]
        active = db.is_premium(u["user_id"])
        status = "✅ активна" if active else "⏳ истекла"
        lines.append(f"• ID {u['user_id']} — до {until} ({status})")

    await message.answer("\n".join(lines), parse_mode="Markdown")


@router.message(Command("add_premium"))
async def cmd_add_premium(message: types.Message):
    """Добавляет Premium на N дней (только админ): /add_premium user_id [days]"""
    if message.from_user.id != ADMIN_USER_ID:
        return
    parts = message.text.split()
    try:
        user_id = int(parts[1])
        days = int(parts[2]) if len(parts) > 2 else 30
        if db.activate_premium(user_id, days=days):
            await message.answer(f"✅ Premium добавлен для {user_id} на {days} дней")
            try:
                await bot.send_message(user_id, f"🎉 Твоя Premium-подписка продлена на {days} дней!")
            except Exception:
                pass
        else:
            await message.answer(f"❌ Пользователь {user_id} не найден в БД.")
    except (IndexError, ValueError):
        await message.answer("Использование: /add_premium user_id [days]")


@router.message(Command("remove_premium"))
async def cmd_remove_premium(message: types.Message):
    """Полностью убирает Premium (только админ): /remove_premium user_id"""
    if message.from_user.id != ADMIN_USER_ID:
        return
    try:
        user_id = int(message.text.split()[1])
        if db.deactivate_premium(user_id):
            await message.answer(f"✅ Premium убран у {user_id}")
            try:
                await bot.send_message(user_id, "Твоя Premium-подписка была снята администратором.")
            except Exception:
                pass
        else:
            await message.answer(f"❌ Пользователь {user_id} не найден в БД.")
    except (IndexError, ValueError):
        await message.answer("Использование: /remove_premium user_id")
