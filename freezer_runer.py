import logging
import os
import random
import re
import time
from asyncio import sleep as asleep
from pathlib import Path
from typing import Any, Dict, List, Optional

from telethon import TelegramClient
from telethon.errors import RPCError
from telethon.tl import functions
from telethon.tl.types import Channel, Chat, User

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GSESSION_DIR = os.environ.get("GSESSION_DIR", "gsessions")
GSESSION_FILE = os.environ.get("GSESSION_FILE", "").strip()
TELETHON_API_ID = int(os.environ.get("TELETHON_API_ID", 17763))
TELETHON_API_HASH = os.environ.get("TELETHON_API_HASH", "e9a6411b6f175da4190011667e357e9d")

SESSIONS_DIR = (PROJECT_ROOT / GSESSION_DIR).resolve()

BANNED_RIGHTS = {
    "view_messages": False,
    "send_messages": False,
    "send_media": False,
    "send_stickers": False,
    "send_gifs": False,
    "send_games": False,
    "send_inline": False,
    "send_polls": False,
    "change_info": False,
    "invite_users": False,
}

def _list_session_files() -> List[Path]:
    if not SESSIONS_DIR.exists():
        raise FileNotFoundError(f"Каталог сессий '{SESSIONS_DIR}' не найден. Добавьте .session файл в указанную директорию.")
    if GSESSION_FILE:
        candidate = SESSIONS_DIR / GSESSION_FILE
        if candidate.exists():
            return [candidate]
        raise FileNotFoundError(f"Указанный файл сессии '{candidate}' не найден. Проверьте переменную окружения GSESSION_FILE.")
    sessions = sorted(SESSIONS_DIR.glob("*.session"))
    if not sessions:
        raise FileNotFoundError(f"В каталоге '{SESSIONS_DIR}' отсутствуют .session файлы. Добавьте хотя бы один файл сессии Telethon.")
    return sessions

def _format_display_name(entity: Any) -> str:
    if isinstance(entity, User):
        first = (entity.first_name or "").strip()
        last = (entity.last_name or "").strip()
        name = " ".join(part for part in (first, last) if part).strip()
        if not name:
            if entity.username:
                name = f"@{entity.username}"
            else:
                name = str(entity.id)
        return name
    if isinstance(entity, Channel):
        return entity.title or str(entity.id)
    return str(entity)

async def _collect_admin_entities(client) -> List[int]:
    entities: List[int] = []
    async for dialog in client.iter_dialogs():
        entity = dialog.entity
        if isinstance(entity, (Chat, Channel)) and getattr(entity, "admin_rights", None):
            if getattr(entity.admin_rights, "ban_users", False):
                entities.append(entity.id)
    return entities

def _convert_time(t: str) -> int:
    try:
        if not str(t)[:-1].isdigit():
            return 0
        if "d" in str(t):
            t = int(t[:-1]) * 60 * 60 * 24
        if "h" in str(t):
            t = int(t[:-1]) * 60 * 60
        if "m" in str(t):
            t = int(t[:-1]) * 60
        if "s" in str(t):
            t = int(t[:-1])
        t = int(re.sub(r"[^0-9]", "", str(t)))
    except ValueError:
        return 0
    return t

async def _resolve_user_by_arg(client, raw: str) -> Optional[User]:
    raw = raw.strip()
    if raw.lstrip("-").isdigit():
        try:
            user = await client.get_entity(int(raw))
            return user
        except Exception:
            return None
    username = raw
    if "t.me/" in username:
        username = username.split("t.me/", maxsplit=1)[1]
    username = username.split("/", maxsplit=1)[0]
    if username.startswith("@"):
        username = username[1:]
    if not username:
        return None
    try:
        user = await client.get_entity(username)
        return user
    except Exception:
        pass
    try:
        result = await client(functions.contacts.SearchRequest(q=username, limit=10))
    except Exception:
        return None
    if not getattr(result, "users", None):
        return None
    for user in result.users:
        if getattr(user, "username", None) and user.username.lower() == username.lower():
            return user
    if result.users:
        return result.users[0]
    return None

async def _get_user_dc_id(client, target_entity) -> Optional[int]:
    try:
        full = await client(functions.users.GetFullUserRequest(id=target_entity))
        profile_photo = getattr(full, "profile_photo", None)
        dc_id = getattr(profile_photo, "dc_id", None)
        if dc_id:
            return dc_id
    except Exception:
        pass
    try:
        return getattr(getattr(target_entity, "photo", None), "dc_id", None)
    except Exception:
        return None

async def _ban_in_chat(client, chat_id: int, user_id: int, period: int = 0) -> None:
    until_date = (time.time() + period) if period else 0
    if time.time() + period >= 2208978000:
        until_date = 0
    await client.edit_permissions(chat_id, user_id, until_date=until_date, **BANNED_RIGHTS)

async def run_multisession_gban(target: str, period: int = 0, reason: str = None, sender_id: Optional[int] = None, sender_username: Optional[str] = None) -> Dict[str, Any]:
    normalized = target.strip()
    if not normalized:
        raise ValueError("Цель не указана")
    session_paths = _list_session_files()
    total_attempts = 0
    target_display = normalized
    target_username: Optional[str] = None
    session_reports: List[Dict[str, Any]] = []
    for session_path in session_paths:
        client = TelegramClient(str(session_path), TELETHON_API_ID, TELETHON_API_HASH)
        session_success = 0
        errors: List[str] = []
        try:
            await client.connect()
            if not await client.is_user_authorized():
                session_reports.append({"session": str(session_path), "chat_count": 0, "errors": ["Сессия не авторизована"]})
                continue
            target_entity = await _resolve_user_by_arg(client, normalized)
            if not target_entity:
                session_reports.append({"session": str(session_path), "chat_count": 0, "errors": [f"Пользователь '{normalized}' не найден"]})
                continue
            dc_id = await _get_user_dc_id(client, target_entity)
            if dc_id in (2,):
                session_reports.append({"session": str(session_path), "chat_count": 0, "errors": ["Неподходящий DC, отправка отменена"]})
                continue
            user_id = int(getattr(target_entity, "id", 0)) or None
            if not user_id:
                session_reports.append({"session": str(session_path), "chat_count": 0, "errors": ["Не удалось получить ID пользователя"]})
                continue
            target_display = _format_display_name(target_entity)
            target_username = getattr(target_entity, "username", None)
            if target_username:
                if not target_username.startswith("@"):
                    target_username = f"@{target_username}"
            else:
                target_username = None
            try:
                first_name = getattr(target_entity, "first_name", "") or getattr(target_entity, "title", "User")
                last_name = getattr(target_entity, "last_name", "") or ""
                await client(functions.contacts.AddContactRequest(id=target_entity, first_name=first_name, last_name=last_name, phone="", add_phone_privacy_exception=False))
            except Exception:
                pass
            admin_entities = await _collect_admin_entities(client)
            if not admin_entities:
                session_reports.append({"session": str(session_path), "chat_count": 0, "errors": []})
                continue
            for chat_id in admin_entities:
                try:
                    await _ban_in_chat(client, chat_id, user_id, period)
                    session_success += 1
                    total_attempts += 1
                except RPCError as exc:
                    err_text = f"{chat_id}: {exc}"
                    errors.append(err_text)
                    logger.warning("[GBAN][%s] %s", session_path.name, err_text)
                except Exception as exc:
                    err_text = f"{chat_id}: {exc}"
                    errors.append(err_text)
                    logger.warning("[GBAN][%s] %s", session_path.name, err_text)
            session_reports.append({"session": str(session_path), "chat_count": session_success, "errors": errors})
        except Exception as e:
            session_reports.append({"session": str(session_path), "chat_count": 0, "errors": [f"Критическая ошибка: {e}"]})
        finally:
            await client.disconnect()
    logger.info("[GBAN] Итог по цели '%s': %s попыток через %s сессий", target_display, total_attempts, len(session_paths))
    for report in session_reports:
        session_name = os.path.basename(report.get("session", ""))
        chat_count = report.get("chat_count", 0)
        errors = report.get("errors", [])
        logger.info("[GBAN][%s] Успешных банов: %s", session_name, chat_count)
        for err in errors:
            logger.warning("[GBAN][%s] %s", session_name, err)

    return {
        "target_display": target_display,
        "target_username": target_username,
        "total_attempts": total_attempts,
        "session_reports": session_reports,
        "total_sessions": len(session_paths),
        "sender_id": sender_id,
        "sender_username": sender_username,
    }

__all__ = ["run_multisession_gban"]
