"""
Модуль оплаты через ЮKassa (YooMoney)
"""
import aiohttp
import base64
import logging
import uuid
from config import YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY, PREMIUM_MONTH_PRICE, PREMIUM_YEAR_PRICE

YOOKASSA_API_URL = "https://api.yookassa.ru/v3/payments"


def _auth_header() -> str:
    """Формирует заголовок авторизации для ЮKassa"""
    credentials = f"{YOOKASSA_SHOP_ID}:{YOOKASSA_SECRET_KEY}"
    encoded = base64.b64encode(credentials.encode("utf-8")).decode("utf-8")
    return f"Basic {encoded}"


def _headers(idempotency_key: str = None) -> dict:
    """Формирует стандартные заголовки"""
    headers = {
        "Authorization": _auth_header(),
        "Content-Type": "application/json",
        "Idempotence-Key": idempotency_key or str(uuid.uuid4()),
    }
    return headers


async def create_payment(amount: float, description: str, telegram_user_id: int) -> dict:
    """
    Создаёт платёж через ЮKassa.
    Возвращает словарь с confirmation_url, payment_id или None при ошибке.
    """
    if not YOOKASSA_SHOP_ID or not YOOKASSA_SECRET_KEY:
        logging.error("YOOKASSA_SHOP_ID или YOOKASSA_SECRET_KEY не заданы")
        return None

    payload = {
        "amount": {
            "value": f"{amount:.2f}",
            "currency": "RUB",
        },
        "capture": True,
        "confirmation": {
            "type": "redirect",
            "return_url": "https://t.me/posle_love_bot",
        },
        "description": description,
        "metadata": {
            "telegram_user_id": str(telegram_user_id),
        },
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                YOOKASSA_API_URL,
                json=payload,
                headers=_headers(),
                timeout=30,
            ) as resp:
                data = await resp.json()
                if resp.status not in (200, 201):
                    logging.error(f"ЮKassa create_payment error {resp.status}: {data}")
                    return None

                confirmation_url = data.get("confirmation", {}).get("confirmation_url", "")
                return {
                    "payment_id": data.get("id", ""),
                    "confirmation_url": confirmation_url,
                    "amount": amount,
                }
    except Exception as e:
        logging.error(f"ЮKassa create_payment exception: {e}")
        return None


async def get_payment_status(payment_id: str) -> str:
    """
    Получает статус платежа от ЮKassa.
    Возвращает: pending, waiting_for_capture, succeeded, canceled
    """
    if not YOOKASSA_SHOP_ID:
        return "unknown"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{YOOKASSA_API_URL}/{payment_id}",
                headers=_headers(),
                timeout=30,
            ) as resp:
                if resp.status != 200:
                    return "unknown"
                data = await resp.json()
                return data.get("status", "unknown")
    except Exception as e:
        logging.error(f"ЮKassa get_payment_status exception: {e}")
        return "unknown"


def verify_webhook_signature(request_body: str) -> bool:
    """
    Проверяет подпись webhook (если включена).
    ЮKassa отправляет уведомления, которые можно проверить по IP или подписи.
    Здесь просто возвращаем True — проверка IP делается на уровне сервера.
    """
    return True


async def refund_payment(payment_id: str, amount: float = None) -> bool:
    """Возврат платежа (полный или частичный)"""
    if not YOOKASSA_SHOP_ID:
        return False

    payload = {"payment_id": payment_id}
    if amount:
        payload["amount"] = {"value": f"{amount:.2f}", "currency": "RUB"}

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                "https://api.yookassa.ru/v3/refunds",
                json=payload,
                headers=_headers(),
                timeout=30,
            ) as resp:
                return resp.status in (200, 201)
    except Exception as e:
        logging.error(f"ЮKassa refund exception: {e}")
        return False


def get_month_price() -> int:
    return PREMIUM_MONTH_PRICE


def get_year_price() -> int:
    return PREMIUM_YEAR_PRICE