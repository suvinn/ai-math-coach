"""OpenAI를 부를 때마다 누가 토큰을 얼마나 썼는지 남기고, 하루 질문 수를 센다."""
import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from .models import ApiUsage, ChatLog

logger = logging.getLogger(__name__)
_calls = ContextVar('api_calls', default=None)


@contextmanager
def track(user, purpose):
    """이 안에서 부른 API의 토큰을 모아 한 번에 저장한다. 도중에 실패해도 그때까지 쓴 것은 남긴다."""
    calls = []
    token = _calls.set(calls)
    try:
        yield
    finally:
        _calls.reset(token)
        try:
            ApiUsage.objects.bulk_create(ApiUsage(user=user, purpose=purpose, **call) for call in calls)
        except Exception:
            # 기록에 실패했다고 학생이 받을 답변까지 막지 않는다.
            logger.exception('API 사용량을 저장하지 못했습니다.')


def record(response):
    """track 밖에서 부르면(평가 명령 등) 아무것도 하지 않는다."""
    calls, usage = _calls.get(), getattr(response, 'usage', None)
    if calls is None or usage is None:
        return
    details = getattr(usage, 'prompt_tokens_details', None)
    calls.append({
        'model': str(response.model)[:60],
        'input_tokens': int(usage.prompt_tokens or 0),
        'cached_tokens': int(getattr(details, 'cached_tokens', 0) or 0),
        'output_tokens': int(getattr(usage, 'completion_tokens', 0) or 0),
    })


def start_of_today():
    return timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)


def chat_limit(user):
    """하루에 할 수 있는 질문 수. 관리자 화면에서 학생마다 다르게 정할 수 있다."""
    return settings.DAILY_CHAT_LIMIT if user.daily_chat_limit is None else user.daily_chat_limit


def chats_today(user):
    return ChatLog.objects.filter(user=user, created_at__gte=start_of_today()).count()


@lru_cache
def _prices():
    path = Path(settings.BASE_DIR).parent / 'evals' / 'prices.json'
    return json.loads(path.read_text(encoding='utf-8'))['가격'] if path.exists() else {}


def cost(rows):
    """저장된 토큰을 evals/prices.json의 가격으로 계산한 달러 금액. 가격을 모르는 모델이 있으면 None."""
    total = 0
    for row in rows:
        # API는 'gpt-5.4-mini-2026-03-17'처럼 날짜를 붙여 답하므로 가장 길게 맞는 이름을 쓴다.
        name = max((n for n in _prices() if row.model == n or row.model.startswith(n + '-20')), key=len, default=None)
        if name is None:
            return None
        price = _prices()[name]
        total += ((row.input_tokens - row.cached_tokens) * price['input'] + row.cached_tokens * price['cached']
                  + row.output_tokens * price['output']) / 1_000_000
    return total
