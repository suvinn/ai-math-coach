from base64 import urlsafe_b64encode

from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = '숙제 알림에 쓸 VAPID_PRIVATE_KEY를 만들어 출력한다. 저장하지 않는다. 바꾸면 학생이 알림을 다시 켜야 한다.'
    requires_system_checks = []

    def handle(self, *args, **options):
        secret = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, 'big')
        self.stdout.write(urlsafe_b64encode(secret).rstrip(b'=').decode())
