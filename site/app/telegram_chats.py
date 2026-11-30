"""Current role allowlist, read by the bot on every operation."""
import os
import re


def allowed_chats():
    roles = {'tutor': set(), 'student': set()}
    for entry in os.getenv('TELEGRAM_ALLOWED_CHATS', '').split(','):
        role, separator, chat = entry.strip().partition(':')
        if not entry.strip():
            continue
        if not separator or role not in roles or not re.fullmatch(r'-?[1-9][0-9]*', chat):
            raise ValueError('Неверный формат TELEGRAM_ALLOWED_CHATS: роль:id через запятую')
        roles[role].add(chat)
    return roles
