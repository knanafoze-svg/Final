import logging
from datetime import datetime, timedelta
from typing import Dict, Optional
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command, CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery, Message
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from freezer_runer import run_multisession_gban
import asyncio
import json
import time
import threading
import requests

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

bot_token = "8486267181:AAEVMWVh4c0wM0YNuJI3amz9g-SeF7eWgII"
owner_id = "9358447"
channel_1_id = "-1003454124444"
channel_2_id = "-1003454124444"
channel_1_invite_link = "https://t.me/+CpbaL7phkQQ1YzNk"
channel_2_invite_link = "https://t.me/+CpbaL7phkQQ1YzNk"
logs_channel_link = "https://t.me/+CpbaL7phkQQ1YzNk"
log_channel_id = "-1003454124444"
support_username = "@h_r_b"
crypto_bot_api_token = "332885:AAxkArAW7PCfpiNA6Gzeg2vNtgwAaH3LKI4"
crypto_bot_api_url = "https://pay.crypt.bot/api"

SUBSCRIPTION_PRICES = {
    "1_day": 2.0,
    "7_days": 7.0,
    "30_days": 13.0
}

BOT_TOKEN = bot_token
OWNER_ID = int(owner_id) if owner_id.isdigit() else owner_id
CHANNEL_1_ID = int(channel_1_id) if channel_1_id.lstrip('-').isdigit() else channel_1_id
CHANNEL_2_ID = int(channel_2_id) if channel_2_id.lstrip('-').isdigit() else channel_2_id
CHANNEL_1_INVITE_LINK = channel_1_invite_link
CHANNEL_2_INVITE_LINK = channel_2_invite_link
LOGS_CHANNEL_LINK = logs_channel_link
LOG_CHANNEL_ID = int(log_channel_id) if log_channel_id.lstrip('-').isdigit() else log_channel_id
SUPPORT_USERNAME = support_username
CRYPTO_BOT_API_TOKEN = crypto_bot_api_token
CRYPTO_BOT_API_URL = crypto_bot_api_url

SUBSCRIPTIONS_FILE = "subscriptions.json"
PAYMENTS_FILE = "payments.json"
COOLDOWNS_FILE = "cooldowns.json"

user_subscriptions: Dict[int, Dict] = {}
pending_payments: Dict[int, str] = {}

class FreezeState(StatesGroup):
    waiting_for_target = State()

storage = MemoryStorage()
dp = Dispatcher(storage=storage)
bot = Bot(token=bot_token)
class CryptoBot:
    def __init__(self, token):
        self.token = token
        self.base_url = "https://pay.crypt.bot/api"

    def create_invoice(self, amount, description, user_id, days_val, bot_username=None):
        """Create invoice with payload for payment tracking"""
        headers = {
            "Crypto-Pay-API-Token": self.token,
            "Content-Type": "application/json"
        }

        amount_str = str(amount)
        payload = f"{user_id}_{days_val}"

        data = {
            "asset": "USDT",
            "amount": amount_str,
            "description": description,
            "payload": payload,
            "paid_btn_name": "callback",
            "paid_btn_url": f"https://t.me/{bot_username}?start=paid_{user_id}_{days_val}" if bot_username else ""
        }

        logger.info(f"Creating invoice with data: {data}")

        try:
            response = requests.post(f"{self.base_url}/createInvoice", headers=headers, json=data, timeout=15)
            logger.info(f"CryptoBot createInvoice response status: {response.status_code}")

            if response.status_code == 200:
                result = response.json()
                if result.get("ok"):
                    invoice_data = result["result"]
                    logger.info(f"Successfully created invoice: invoice_id={invoice_data.get('invoice_id')}")
                    logger.info(f"Full invoice response: {invoice_data}")
                    logger.info(f"Invoice fields - invoice_id: {invoice_data.get('invoice_id')}, hash: {invoice_data.get('hash')}, pay_url: {invoice_data.get('pay_url')}")
                    return True, invoice_data
                else:
                    error_info = result.get("error", {})
                    error_msg = error_info.get("name", "Unknown error")
                    logger.error(f"CryptoBot API error: {error_msg}")
                    return False, error_msg
            else:
                logger.error(f"CryptoBot API HTTP error: {response.status_code} - {response.text}")
                return False, f"HTTP {response.status_code}: {response.text}"
        except requests.exceptions.Timeout:
            logger.error("CryptoBot API request timeout")
            return False, "Request timeout. Please try again."
        except requests.exceptions.RequestException as e:
            logger.error(f"CryptoBot API request exception: {e}")
            return False, f"Network error: {str(e)}"
        except Exception as e:
            logger.error(f"CryptoBot createInvoice exception: {e}")
            return False, str(e)

    def get_invoices(self, invoice_ids=None):
        headers = {
            "Crypto-Pay-API-Token": self.token
        }
        params = {}
        if invoice_ids:
            if isinstance(invoice_ids, list):
                params["invoice_ids"] = ",".join(str(i) for i in invoice_ids)
            else:
                params["invoice_ids"] = str(invoice_ids)

        try:
            response = requests.get(f"{self.base_url}/getInvoices", headers=headers, params=params)
            logger.info(f"CryptoBot getInvoices response status: {response.status_code}")

            if response.status_code == 200:
                result = response.json()
                if result.get("ok"):
                    return True, result["result"]
                else:
                    error_msg = result.get("error", {}).get("name", "Unknown error")
                    logger.error(f"CryptoBot API error: {error_msg}")
                    return False, error_msg
            else:
                logger.error(f"CryptoBot API HTTP error: {response.status_code} - {response.text}")
                return False, f"HTTP {response.status_code}: {response.text}"
        except Exception as e:
            logger.error(f"CryptoBot getInvoices exception: {e}")
            return False, str(e)

cryptobot = CryptoBot(CRYPTO_BOT_API_TOKEN)

def load_json(filename):
    """Загрузить JSON файл"""
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {}

def save_json(filename, data):
    """Сохранить JSON файл"""
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_subscriptions():
    """Загрузить подписки из файла в память"""
    global user_subscriptions
    try:
        subscriptions = load_json(SUBSCRIPTIONS_FILE)
        user_subscriptions = {}

        for user_id_str, sub_data in subscriptions.items():
            user_id = int(user_id_str)
            if 'end_time' in sub_data:
                end_date = datetime.fromtimestamp(sub_data['end_time'])
                user_subscriptions[user_id] = {
                    'end_date': end_date,
                    'subscription_type': sub_data.get('subscription_type', 'unknown'),
                    'activated_at': datetime.fromtimestamp(sub_data.get('start_time', time.time()))
                }
    except Exception as e:
        logger.error(f"Error loading subscriptions: {e}")
        user_subscriptions = {}

def save_subscriptions():
    """Сохранить подписки из памяти в файл"""
    try:
        subscriptions = {}
        for user_id, sub_data in user_subscriptions.items():
            subscriptions[str(user_id)] = {
                'end_time': sub_data['end_date'].timestamp(),
                'start_time': sub_data['activated_at'].timestamp(),
                'subscription_type': sub_data['subscription_type']
            }
        save_json(SUBSCRIPTIONS_FILE, subscriptions)
    except Exception as e:
        logger.error(f"Error saving subscriptions: {e}")

async def check_user_subscription(user_id: int, bot_instance: Bot) -> bool:
    """Check if user is subscribed to both required channels by ID"""
    try:
        try:
            member1 = await bot_instance.get_chat_member(chat_id=CHANNEL_1_ID, user_id=user_id)
            status1 = member1.status in ['member', 'administrator', 'creator']
        except Exception as e:
            logger.error(f"Error checking channel 1 (ID: {CHANNEL_1_ID}) for user {user_id}: {e}")
            status1 = False

        # Check channel 2 subscription by ID
        try:
            member2 = await bot_instance.get_chat_member(chat_id=CHANNEL_2_ID, user_id=user_id)
            status2 = member2.status in ['member', 'administrator', 'creator']
        except Exception as e:
            logger.error(f"Error checking channel 2 (ID: {CHANNEL_2_ID}) for user {user_id}: {e}")
            status2 = False

        has_paid_subscription = user_id in user_subscriptions and \
                               user_subscriptions[user_id]['end_date'] > datetime.now()

        return status1 and status2 and has_paid_subscription
    except Exception as e:
        logger.error(f"Error checking subscription for user {user_id}: {e}")
        return False

async def check_channel_subscription_only(user_id: int, bot_instance: Bot) -> Dict[str, bool]:
    """Check only channel subscriptions (without paid subscription check)"""
    try:
        try:
            member1 = await bot_instance.get_chat_member(chat_id=CHANNEL_1_ID, user_id=user_id)
            status1 = member1.status in ['member', 'administrator', 'creator']
        except Exception as e:
            logger.error(f"Error checking channel 1 (ID: {CHANNEL_1_ID}) for user {user_id}: {e}")
            status1 = False

        # Check channel 2 subscription by ID
        try:
            member2 = await bot_instance.get_chat_member(chat_id=CHANNEL_2_ID, user_id=user_id)
            status2 = member2.status in ['member', 'administrator', 'creator']
        except Exception as e:
            logger.error(f"Error checking channel 2 (ID: {CHANNEL_2_ID}) for user {user_id}: {e}")
            status2 = False

        return {
            "channel_1": status1,
            "channel_2": status2,
            "both": status1 and status2
        }
    except Exception as e:
        logger.error(f"Error checking channel subscription for user {user_id}: {e}")
        return {"channel_1": False, "channel_2": False, "both": False}

async def get_user_subscription_status(user_id: int) -> Dict:
    """Get user's subscription status"""
    if user_id not in user_subscriptions:
        return {"has_subscription": False, "end_date": None, "type": None}

    sub_data = user_subscriptions[user_id]
    has_active = sub_data['end_date'] > datetime.now()

    return {
        "has_subscription": has_active,
        "end_date": sub_data['end_date'],
        "type": sub_data['subscription_type'] if has_active else None,
        "days_left": (sub_data['end_date'] - datetime.now()).days if has_active else 0
    }

async def create_crypto_invoice(user_id: int, amount: float, description: str, days_val, bot_username: str = None) -> Optional[str]:
    """Create a CryptoBot invoice - техническая часть как в ghostbot.py"""
    success, invoice = cryptobot.create_invoice(amount, description, user_id, days_val, bot_username)

    if success:
        if not isinstance(invoice, dict):
            logger.error(f"CryptoBot returned invalid invoice format: {invoice}")
            return None

        invoice_id = invoice.get("invoice_id")

        if not invoice_id:
            logger.error(f"CryptoBot invoice missing invoice_id. Invoice: {invoice}")
            return None

        invoice_hash = invoice.get("hash")

        if invoice_hash:
            pay_url = f"https://t.me/CryptoBot?start={invoice_hash}"
            logger.info(f"✅ Using hash from API response: {invoice_hash}")
        else:
            logger.warning(f"⚠️ Hash not found in createInvoice response, trying getInvoices...")
            await asyncio.sleep(1)

            success_get, invoice_info = cryptobot.get_invoices([invoice_id])
            if success_get and invoice_info.get("items"):
                invoice_item = invoice_info["items"][0]
                invoice_hash = invoice_item.get("hash")
                if invoice_hash:
                    pay_url = f"https://t.me/CryptoBot?start={invoice_hash}"
                    logger.info(f"✅ Got hash from getInvoices: {invoice_hash}")
                else:
                    pay_url_from_item = invoice_item.get("pay_url", "")
                    if pay_url_from_item and "start=" in pay_url_from_item:
                        hash_from_url = pay_url_from_item.split("start=")[-1]
                        if hash_from_url and not hash_from_url.startswith("invoice-"):
                            pay_url = pay_url_from_item
                            invoice_hash = hash_from_url
                            logger.info(f"✅ Extracted hash from getInvoices pay_url: {invoice_hash}")
                        else:
                            logger.error(f"❌ getInvoices pay_url also has wrong format: {pay_url_from_item}")
                            return None
                    else:
                        logger.error(f"❌ getInvoices doesn't return hash. Invoice item: {invoice_item}")
                        return None
            else:
                pay_url_raw = invoice.get("pay_url", "")
                if pay_url_raw and pay_url_raw.startswith("https://t.me/CryptoBot?start="):
                    hash_from_url = pay_url_raw.split("start=")[-1]
                    if hash_from_url and not hash_from_url.startswith("invoice-"):
                        pay_url = pay_url_raw
                        invoice_hash = hash_from_url
                        logger.info(f"✅ Using hash from createInvoice pay_url: {invoice_hash}")
                    else:
                        logger.error(f"❌ pay_url contains invalid format (invoice-): {pay_url_raw}")
                        logger.error(f"Full invoice data: {invoice}")
                        return None
                else:
                    logger.error(f"❌ CryptoBot invoice missing hash and has invalid pay_url: {pay_url_raw}")
                    logger.error(f"Full invoice data: {invoice}")
                    return None

        payments = load_json(PAYMENTS_FILE)
        payments[str(invoice_id)] = {
            "user_id": user_id,
            "amount": amount,
            "description": description,
            "status": "pending",
            "created_at": time.time(),
            "pay_url": pay_url,
            "hash": invoice_hash,
            "days_val": days_val
        }
        save_json(PAYMENTS_FILE, payments)
        pending_payments[user_id] = str(invoice_id)

        logger.info(f"✅ Created invoice {invoice_id} for user {user_id}, amount: {amount}, URL: {pay_url}")
        return pay_url
    else:
        logger.error(f"CryptoBot API error for user {user_id}: {invoice}")
        return None

async def check_payment_status(invoice_id: str) -> bool:
    """Check if invoice is paid - используем ваш метод"""
    success, result = cryptobot.get_invoices(invoice_id)

    if success and result["items"]:
        invoice = result["items"][0]
        return invoice.get("status") == "paid"

    return False

async def activate_subscription(user_id: int, subscription_type: str):
    """Activate user subscription"""
    if subscription_type == "1_day":
        end_date = datetime.now() + timedelta(days=1)
    elif subscription_type == "7_days":
        end_date = datetime.now() + timedelta(days=7)
    elif subscription_type == "30_days":
        end_date = datetime.now() + timedelta(days=30)
    elif subscription_type == "forever":
        end_date = datetime.now() + timedelta(days=36500)
    else:
        end_date = datetime.now() + timedelta(days=1)  # Default

    user_subscriptions[user_id] = {
        'end_date': end_date,
        'subscription_type': subscription_type,
        'activated_at': datetime.now()
    }
    save_subscriptions()

    return end_date

async def send_logs(message: str, bot_instance: Bot):
    """Send ALL logs to owner's PM"""
    try:
        if OWNER_ID:
            await bot_instance.send_message(chat_id=OWNER_ID, text=message)
    except Exception as e:
        logger.error(f"Error sending logs: {e}")

async def send_freeze_log_to_channel(message: str, bot_instance: Bot):
    """Send ONLY Freeze logs to logs channel"""
    try:
        if LOG_CHANNEL_ID:
            await bot_instance.send_message(chat_id=LOG_CHANNEL_ID, text=message)
    except Exception as e:
        logger.error(f"Error sending freeze log to channel: {e}")

async def show_main_menu(message_or_query, bot_instance: Bot):
    """Show main menu with Freeze at top and other buttons in grid below"""
    user_id = message_or_query.from_user.id if isinstance(message_or_query, CallbackQuery) else message_or_query.from_user.id
    sub_status = await get_user_subscription_status(user_id)

    if sub_status["has_subscription"]:
        subscription_text = f"\n\n💰 Subscription: {sub_status['type'].replace('_', ' ').title()} ({sub_status['days_left']} days left)"
    else:
        subscription_text = "\n\n❌ No active subscription"
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="❄️ Freeze", callback_data="freeze")],
        [
            InlineKeyboardButton(text="💰 Buy Subscription", callback_data="buy_subscription"),
            InlineKeyboardButton(text="📋 Logs", url=LOGS_CHANNEL_LINK)
        ],
        [
            InlineKeyboardButton(text="💬 Support", callback_data="support"),
            InlineKeyboardButton(text="👤 Owner", callback_data="owner")
        ]
    ])

    text = f"🎯 Main Menu{subscription_text}\n\nSelect an option:"

    if isinstance(message_or_query, CallbackQuery):
        await message_or_query.message.edit_text(text=text, reply_markup=keyboard)
    else:
        await message_or_query.answer(text=text, reply_markup=keyboard)

async def show_subscription_plans(query: CallbackQuery):
    """Show subscription plans for purchase"""
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="1 Day - $2", callback_data="buy_1_day"),
            InlineKeyboardButton(text="7 Days - $7", callback_data="buy_7_days")
        ],
        [
            InlineKeyboardButton(text="30 Days - $13", callback_data="buy_30_days")
        ],
        [InlineKeyboardButton(text="🔙 Back to Main Menu", callback_data="main_menu")]
    ])

    await query.message.edit_text(
        "💰 Choose Your Subscription Plan:\n\n"
        "• 1 Day - $2\n"
        "• 7 Days - $7\n"
        "• 30 Days - $13\n\n"
        "Select a plan to proceed with payment:",
        reply_markup=keyboard
    )

async def show_channel_subscription_menu(message_or_query, check_again: bool = False):
    """Show menu with channel subscription buttons using private invite links"""
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📢 Channel 1", url=CHANNEL_1_INVITE_LINK),
            InlineKeyboardButton(text="📢 Channel 2", url=CHANNEL_2_INVITE_LINK)
        ],
        [InlineKeyboardButton(text="✅ Check Subscription", callback_data="check_channel_subscription")]
    ])

    if check_again:
        text = "❌ You are not subscribed to one or both channels.\n\nPlease subscribe to both channels and click 'Check Subscription':"
    else:
        text = "👋 Welcome!\n\nTo use this bot, you need to:\n1. Subscribe to our channels\n2. Buy a subscription\n\nPlease subscribe to both channels first:"

    if isinstance(message_or_query, CallbackQuery):
        await message_or_query.message.edit_text(text=text, reply_markup=keyboard)
    else:
        await message_or_query.answer(text=text, reply_markup=keyboard)

async def check_expired_subscriptions():
    """Periodically check and remove expired subscriptions"""
    while True:
        await asyncio.sleep(3600)  # Check every hour

        current_time = datetime.now()
        expired_users = []

        for user_id, sub_data in user_subscriptions.items():
            if sub_data['end_date'] <= current_time:
                expired_users.append(user_id)

        for user_id in expired_users:
            try:
                await bot.send_message(
                    user_id,
                    "⚠️ Your subscription has expired!\n\n"
                    "To continue using the Freeze feature, please renew your subscription.",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="💰 Renew Subscription", callback_data="buy_subscription")]
                    ])
                )
            except Exception as e:
                logger.error(f"Error notifying user {user_id} about expired subscription: {e}")
            log_msg = f"⏰ Subscription expired for user {user_id}"
            await send_logs(log_msg, bot)

async def check_pending_payments(bot_instance: Bot):
    """Периодическая проверка всех pending платежей - техническая часть как в ghostbot.py"""
    try:
        cutoff_time = time.time() - (24 * 60 * 60)

        payments = load_json(PAYMENTS_FILE)
        pending_invoices = []

        for invoice_id, data in payments.items():
            if data.get("status") == "pending" and data.get("created_at", 0) > cutoff_time:
                pending_invoices.append(invoice_id)

        if not pending_invoices:
            return

        logger.info(f"Checking {len(pending_invoices)} pending payments...")
        for i in range(0, len(pending_invoices), 10):
            batch_ids = pending_invoices[i:i+10]

            try:
                success, result = cryptobot.get_invoices(batch_ids)

                if success and result.get("items"):
                    invoices = result["items"]

                    for invoice in invoices:
                        invoice_id = str(invoice.get("invoice_id"))
                        status = invoice.get("status")

                        if status == "paid" and invoice_id in payments:
                            payment_data = payments[invoice_id]
                            user_id = payment_data["user_id"]
                            amount = payment_data.get("amount", 0)
                            payload = invoice.get("payload", "")
                            if not payload:
                                days_val = payment_data.get("days_val", "1")
                                logger.warning(f"No payload in invoice {invoice_id}, using saved days_val: {days_val}")
                            else:
                                parts = payload.split("_")
                                if len(parts) >= 2:
                                    days_val = parts[1]
                                else:
                                    days_val = "1"
                            payments[invoice_id]["status"] = "paid"
                            payments[invoice_id]["paid_at"] = time.time()
                            save_json(PAYMENTS_FILE, payments)
                            if user_id in pending_payments:
                                del pending_payments[user_id]
                            if days_val == "forever":
                                subscription_type = "forever"
                                end_date = await activate_subscription(user_id, subscription_type)
                                period_text = "Forever"
                            else:
                                try:
                                    days = int(days_val)
                                    if days == 1:
                                        subscription_type = "1_day"
                                    elif days == 7:
                                        subscription_type = "7_days"
                                    elif days == 30:
                                        subscription_type = "30_days"
                                    else:
                                        subscription_type = "1_day"
                                    end_date = await activate_subscription(user_id, subscription_type)
                                    period_text = f"{days} days"
                                except ValueError:
                                    days = 1
                                    subscription_type = "1_day"
                                    end_date = await activate_subscription(user_id, subscription_type)
                                    period_text = "1 day"
                            try:
                                await bot_instance.send_message(
                                    chat_id=user_id,
                                    text=f"✅ <b>Payment successfully processed!</b>\n\n"
                                         f"Your subscription for <b>{period_text}</b> has been activated.\n"
                                         f"Valid until: {end_date.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                                         f"You can now use all bot features.",
                                    parse_mode="HTML"
                                )
                            except Exception as e:
                                logger.error(f"Failed to notify user {user_id} about payment: {e}")
                            log_msg = (
                                f"✅ Automatic subscription activation\n"
                                f"User: {user_id}\n"
                                f"Amount: {amount} USDT\n"
                                f"Period: {period_text}\n"
                                f"Invoice ID: {invoice_id}"
                            )
                            await send_logs(log_msg, bot_instance)
                            logger.info(f"Auto-activated subscription for user {user_id}: {period_text}")
                await asyncio.sleep(1)

            except Exception as e:
                logger.error(f"Error checking payment batch: {e}")
                continue

    except Exception as e:
        logger.error(f"Error in check_pending_payments: {e}")

def setup_handlers(dp: Dispatcher):
    """Setup all message and callback handlers"""

    @dp.message(CommandStart())
    async def start_handler(message: Message):
        """Handle /start command"""
        user = message.from_user
        user_id = user.id
        channel_status = await check_channel_subscription_only(user_id, bot)

        if not channel_status["both"]:
            await show_channel_subscription_menu(message)
            return
        await show_main_menu(message, bot)
        log_msg = f"✅ User {user.id} (@{user.username or 'N/A'}) started bot successfully"
        await send_logs(log_msg, bot)

    @dp.callback_query(F.data == "check_channel_subscription")
    async def check_channel_subscripltion_callback(query: CallbackQuery):
        """Handle channel subscription check"""
        await query.answer()
        user_id = query.from_user.id
        channel_status = await check_channel_subscription_only(user_id, bot)

        if channel_status["both"]:
            await show_subscription_plans(query)
        else:
            missing_channels = []
            if not channel_status["channel_1"]:
                missing_channels.append("Channel 1")
            if not channel_status["channel_2"]:
                missing_channels.append("Channel 2")

            missing_text = ", ".join(missing_channels)

            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [
                    InlineKeyboardButton(text="📢 Channel 1", url=CHANNEL_1_INVITE_LINK),
                    InlineKeyboardButton(text="📢 Channel 2", url=CHANNEL_2_INVITE_LINK)
                ],
                [InlineKeyboardButton(text="🔄 Check Again", callback_data="check_channel_subscription")]
            ])

            await query.message.edit_text(
                f"❌ You are not subscribed to: {missing_text}\n\n"
                f"Please subscribe to both channels and try again.",
                reply_markup=keyboard
            )

    @dp.callback_query(F.data == "buy_subscription")
    async def buy_subscription_menu_callback(query: CallbackQuery):
        """Show subscription purchase menu"""
        await query.answer()
        await show_subscription_plans(query)

    @dp.callback_query(F.data.startswith("buy_"))
    async def buy_subscription_callback(query: CallbackQuery):
        """Handle subscription purchase for specific plan"""
        await query.answer()
        user_id = query.from_user.id

        subscription_type = query.data.replace("buy_", "")

        if subscription_type not in SUBSCRIPTION_PRICES:
            await query.answer("Invalid subscription type!", show_alert=True)
            return

        price = SUBSCRIPTION_PRICES[subscription_type]
        if subscription_type == "1_day":
            days_val = "1"
        elif subscription_type == "7_days":
            days_val = "7"
        elif subscription_type == "30_days":
            days_val = "30"
        else:
            days_val = subscription_type
        try:
            bot_info = await bot.get_me()
            bot_username = bot_info.username if bot_info else None

            pay_url = await create_crypto_invoice(
                user_id=user_id,
                amount=price,
                description=f"{subscription_type.replace('_', ' ').title()} Subscription",
                days_val=days_val,
                bot_username=bot_username
            )

            if not pay_url:
                logger.error(f"Failed to create invoice for user {user_id}, subscription {subscription_type}")
                await query.answer(
                    "❌ Error creating payment link. Please contact support or try again later.",
                    show_alert=True
                )
                return
        except Exception as e:
            logger.error(f"Exception creating invoice for user {user_id}: {e}")
            await query.answer(
                f"❌ Error: {str(e)}. Please contact support.",
                show_alert=True
            )
            return
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💳 Pay Now", url=pay_url)],
            [InlineKeyboardButton(text="✅ Check Payment", callback_data=f"check_payment_{subscription_type}")],
            [InlineKeyboardButton(text="🔙 Back", callback_data="buy_subscription")]
        ])

        await query.message.edit_text(
            f"💰 Payment for {subscription_type.replace('_', ' ').title()} Subscription\n\n"
            f"Amount: ${price} USDT\n\n"
            f"Click 'Pay Now' to complete the payment via CryptoBot.\n"
            f"After paying, the subscription will activate automatically within 1-2 minutes\n\n"
            f"Or click 'Check Payment' to verify manually.",
            reply_markup=keyboard
        )

    @dp.callback_query(F.data.startswith("check_payment_"))
    async def check_payment_callback(query: CallbackQuery):
        """Check payment status manually"""
        await query.answer()
        user_id = query.from_user.id
        subscription_type = query.data.replace("check_payment_", "")
        payments = load_json(PAYMENTS_FILE)
        user_payments = {k: v for k, v in payments.items()
                        if v["user_id"] == user_id and v["status"] == "pending"}

        if not user_payments:
            await query.answer("No pending payment found!", show_alert=True)
            return
        last_invoice_id = max(user_payments.keys(), key=lambda k: user_payments[k]["created_at"])
        success, result = cryptobot.get_invoices(last_invoice_id)

        if success and result["items"]:
            invoice = result["items"][0]
            if invoice.get("status") == "paid":
                end_date = await activate_subscription(user_id, subscription_type)
                payments[last_invoice_id]["status"] = "paid"
                payments[last_invoice_id]["paid_at"] = time.time()
                save_json(PAYMENTS_FILE, payments)
                if user_id in pending_payments:
                    del pending_payments[user_id]
                keyboard = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🎯 Go to Main Menu", callback_data="main_menu")]
                ])

                await query.message.edit_text(
                    f"✅ Payment Successful!\n\n"
                    f"Your {subscription_type.replace('_', ' ').title()} subscription has been activated.\n"
                    f"Valid until: {end_date.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                    f"You can now use the Freeze feature.",
                    reply_markup=keyboard
                )
                log_msg = f"💰 User {user_id} (@{query.from_user.username or 'N/A'}) purchased {subscription_type} subscription"
                await send_logs(log_msg, bot)
            else:
                await query.answer("Payment not received yet. Please try again in a minute.", show_alert=True)
        else:
            await query.answer("Error checking payment. Please try again.", show_alert=True)

    @dp.callback_query(F.data == "freeze")
    async def freeze_callback(query: CallbackQuery, state: FSMContext):
        """Handle freeze button"""
        await query.answer()
        user = query.from_user
        if not await check_user_subscription(user.id, bot):
            sub_status = await get_user_subscription_status(user.id)
            channel_status = await check_channel_subscription_only(user.id, bot)

            if not sub_status["has_subscription"]:
                message = "❌ You need an active paid subscription to use the Freeze feature!"
                keyboard = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="💰 Buy Subscription", callback_data="buy_subscription")],
                    [InlineKeyboardButton(text="🔙 Back to Main Menu", callback_data="main_menu")]
                ])
            elif not channel_status["both"]:
                message = "❌ You need to subscribe to our channels!"
                keyboard = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="📢 Check Channels", callback_data="check_channel_subscription")],
                    [InlineKeyboardButton(text="🔙 Back to Main Menu", callback_data="main_menu")]
                ])
            else:
                message = "❌ Subscription expired! Please renew."
                keyboard = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="💰 Renew Subscription", callback_data="buy_subscription")],
                    [InlineKeyboardButton(text="🔙 Back to Main Menu", callback_data="main_menu")]
                ])

            await query.message.edit_text(message, reply_markup=keyboard)
            return
        await query.message.edit_text(
            "❄️ Freeze User\n\n"
            "Please send the username or user ID of the user you want to freeze.\n\n"
            "Example: @username or 123456789"
        )
        await state.set_state(FreezeState.waiting_for_target)
        log_msg = f"❄️ User {user.id} (@{user.username or 'N/A'}) clicked Freeze button"
        await send_logs(log_msg, bot)

    @dp.callback_query(F.data == "support")
    async def support_callback(query: CallbackQuery):
        """Handle support button"""
        await query.answer()
        user = query.from_user

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💬 Contact Support", url=f"https://t.me/{SUPPORT_USERNAME.lstrip('@')}")],
            [InlineKeyboardButton(text="🔙 Back to Main Menu", callback_data="main_menu")]
        ])

        await query.message.edit_text(
            f"💬 Support\n\n"
            f"For support, please contact:\n"
            f"{SUPPORT_USERNAME}\n\n"
            f"Or click the button below.",
            reply_markup=keyboard
        )
        log_msg = f"💬 User {user.id} (@{user.username or 'N/A'}) clicked Support"
        await send_logs(log_msg, bot)

    @dp.callback_query(F.data == "owner")
    async def owner_callback(query: CallbackQuery):
        """Handle owner button"""
        await query.answer()
        user = query.from_user

        try:
            owner = await bot.get_chat(OWNER_ID)
            owner_name = owner.first_name or "Owner"
            owner_username = f"@{owner.username}" if owner.username else "N/A"
        except:
            owner_name = "Owner"
            owner_username = "N/A"

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Back to Main Menu", callback_data="main_menu")]
        ])

        await query.message.edit_text(
            f"👤 Bot Owner\n\n"
            f"Name: {owner_name}\n"
            f"Username: {owner_username}\n"
            f"ID: {OWNER_ID}",
            reply_markup=keyboard,
            parse_mode='Markdown'
        )
        log_msg = f"👤 User {user.id} (@{user.username or 'N/A'}) viewed owner info"
        await send_logs(log_msg, bot)

    @dp.callback_query(F.data == "main_menu")
    async def main_menu_callback(query: CallbackQuery):
        """Handle back to main menu"""
        await query.answer()
        await show_main_menu(query, bot)

    @dp.message(FreezeState.waiting_for_target)
    async def handle_freeze_target(message: Message, state: FSMContext):
        """Handle freeze target input"""
        user = message.from_user
        target = message.text.strip()
        await state.clear()
        await message.answer("⏳ Processing freeze request...")
        try:
            result = await run_multisession_gban(
                target=target,
                period=0,
                reason="Freeze command",
                sender_id=user.id,
                sender_username=user.username
            )

            result_text = (
                f"✅ Freeze Completed\n\n"
                f"Target: {result.get('target_display', target)}\n"
                f"Total attempts: {result.get('total_attempts', 0)}\n"
                f"Sessions used: {result.get('total_sessions', 0)}"
            )
            await message.answer(result_text)
            log_msg = (
                f"❄️ FREEZE ACTION\n"
                f"By: {user.id} (@{user.username or 'N/A'})\n"
                f"Target: {target}\n"
                f"Result: {result.get('total_attempts', 0)} bans across {result.get('total_sessions', 0)} sessions"
            )
            await send_logs(log_msg, bot)
            await send_freeze_log_to_channel(log_msg, bot)
        except Exception as e:
            error_msg = f"❌ Error processing freeze: {str(e)}"
            await message.answer(error_msg)
            log_msg = (
                f"❌ FREEZE ERROR\n"
                f"By: {user.id} (@{user.username or 'N/A'})\n"
                f"Target: {target}\n"
                f"Error: {str(e)}"
            )
            await send_logs(log_msg, bot)
            await send_freeze_log_to_channel(log_msg, bot)

async def on_startup(dp: Dispatcher):
    logger.info("Bot starting ...")
    load_subscriptions()
    asyncio.create_task(check_expired_subscriptions())
    async def periodic_payment_check():
        while True:
            try:
                await check_pending_payments(bot)
            except Exception as e:
                logger.error(f"Error in periodic payment check: {e}")
            await asyncio.sleep(30)
    asyncio.create_task(periodic_payment_check())
    logger.info("Automatic payment checking started (every 30 seconds)")
    if OWNER_ID:
        try:
            await bot.send_message(OWNER_ID, "🤖 Bot started successfully!")
        except:
            pass

async def on_shutdown(dp: Dispatcher):
    """Actions to perform on bot shutdown"""
    logger.info("Bot shutting down...")
    save_subscriptions()
    if OWNER_ID:
        try:
            await bot.send_message(OWNER_ID, "👋 Bot is shutting down...")
        except:
            pass

# --- الكود الجديد لنهاية الملف ---

async def main():
    logger.info("Bot starting ...")
    load_subscriptions()
    
    # تشغيل المهام الخلفية كـ tasks
    # ملاحظة: يجب تعديل الدوال لتقبل bot كمتغير إذا كانت تعتمد عليه
    asyncio.create_task(check_expired_subscriptions()) 
    
    # دالة الدفع التلقائي (تم دمج المنطق هنا للتبسيط)
    async def periodic_payment_check():
        while True:
            try:
                await check_pending_payments(bot)
            except Exception as e:
                logger.error(f"Error in periodic payment check: {e}")
            await asyncio.sleep(30)
            
    asyncio.create_task(periodic_payment_check())
    setup_handlers(dp)
    if OWNER_ID:
        try:
            await bot.send_message(OWNER_ID, "🤖 Bot started successfully (v3)!")
        except:
            pass

    # هذا هو الأمر الجديد للتشغيل في v3
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped!")