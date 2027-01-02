"""숙제를 내면 학생 휴대폰에 웹 알림을 보낸다. 비용이 없고 OpenAI API도 쓰지 않는다.

서버의 VAPID_PRIVATE_KEY 하나로 켠다(python manage.py make_push_key로 만든다). 비어 있으면 알림 기능이 화면에 나오지 않는다.
알림을 보내지 못해도 숙제는 그대로 나간다.
"""
import json
import logging
from base64 import urlsafe_b64encode
from urllib.parse import urlparse

import requests
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.conf import settings
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from .models import PushSubscription

logger = logging.getLogger(__name__)

# 브라우저 회사의 알림 서버. 학생이 보낸 주소로 서버가 요청을 보내므로 이 밖의 주소는 받지 않는다.
PUSH_HOSTS = ('.googleapis.com', '.google.com', '.push.apple.com', '.push.services.mozilla.com', '.notify.windows.com')
TIMEOUT = 5                  # 초. 알림 때문에 숙제 내기가 오래 걸리지 않게 한다
TTL = 3 * 24 * 60 * 60       # 휴대폰이 꺼져 있으면 3일까지 기다렸다가 전한다
DAYS = '월화수목금토일'


def public_key():
    """브라우저가 알림을 신청할 때 쓰는 공개 키. 알림을 쓰지 않으면 빈 값"""
    if not settings.VAPID_PRIVATE_KEY:
        return ''
    try:
        key = Vapid.from_string(settings.VAPID_PRIVATE_KEY).public_key
    except Exception:   # 키를 잘못 넣어도 숙제는 낼 수 있어야 한다. 오류에 키가 섞일 수 있어 내용은 적지 않는다
        logger.error('VAPID_PRIVATE_KEY를 읽을 수 없어 숙제 알림을 껐다')
        return ''
    return urlsafe_b64encode(key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)).rstrip(b'=').decode()


def is_push_address(url):
    try:
        parts = urlparse(url)
        return parts.scheme == 'https' and not parts.port and (parts.hostname or '').endswith(PUSH_HOSTS)
    except ValueError:
        return False


def send(subscription, title, body):
    """기기 하나에 보낸다. 알림 서버가 받았으면 True. 학생이 알림을 끈 기기는 지운다."""
    try:
        webpush(
            {'endpoint': subscription.endpoint, 'keys': {'p256dh': subscription.p256dh, 'auth': subscription.auth}},
            json.dumps({'title': title, 'body': body}, ensure_ascii=False),
            vapid_private_key=settings.VAPID_PRIVATE_KEY, vapid_claims={'sub': settings.VAPID_CONTACT},
            ttl=TTL, timeout=TIMEOUT,
        )
        return True
    except WebPushException as e:
        code = getattr(e.response, 'status_code', None)
        if code in (404, 410):
            subscription.delete()
        logger.warning('알림을 보내지 못함: %s', code)
    except (requests.RequestException, ValueError) as e:
        logger.warning('알림을 보내지 못함: %s', type(e).__name__)
    return False


def notify_homework(homework, again=False):
    """새 숙제나 다시 낸 숙제(again)를 알리고 결과를 숙제에 적는다. sent: 한 기기라도 보냄, failed: 보내지 못함, off: 학생이 켜지 않음"""
    if not public_key():
        return
    session, due = homework.session, homework.due_date
    title = f"{'다시 낸' if again else '새'} 숙제 {session.problem_count}문제"
    body = f'{due.month}월 {due.day}일 ({DAYS[due.weekday()]})까지예요. 눌러서 시작해요.'
    results = [send(s, title, body) for s in PushSubscription.objects.filter(user=session.user_id)]
    homework.notice = 'off' if not results else 'sent' if any(results) else 'failed'
    homework.save(update_fields=['notice'])
