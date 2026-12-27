from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from openai import OpenAI

from quiz.models import Problem, ProblemEmbedding
from quiz.problem_text import build_problem_text

# 한 번에 너무 많이 보내면 API 한도 초과 — 100개씩 배치 처리
BATCH_SIZE = 100


class Command(BaseCommand):
    help = '새로 넣었거나 본문이 바뀐 문제만 임베딩해서 DB에 저장'

    def add_arguments(self, parser):
        parser.add_argument('--check', action='store_true', help='API를 부르지 않고 임베딩할 문제 수만 본다')

    def handle(self, *args, **options):
        # 임베딩할 텍스트: 식과 보기까지 합친 문제 본문 (빈 문제는 건너뛰기)
        saved = dict(ProblemEmbedding.objects.values_list('problem_id', 'text'))
        items = [(p.id, build_problem_text(p)) for p in Problem.objects.order_by('id')]
        items = [(pid, text) for pid, text in items if text and saved.get(pid) != text]
        total = len(items)
        self.stdout.write(f'임베딩할 문제 {total}개 (이미 저장한 문제 {len(saved)}개)')
        if options['check'] or not total:
            return
        if not settings.OPENAI_API_KEY:
            raise CommandError('OPENAI_KEY가 없습니다. .env에 먼저 넣어 주세요.')

        client = OpenAI(api_key=settings.OPENAI_API_KEY, base_url=settings.OPENAI_BASE_URL)
        for i in range(0, total, BATCH_SIZE):
            batch = items[i:i + BATCH_SIZE]
            response = client.embeddings.create(model='text-embedding-3-small', input=[text for _, text in batch])
            # 받은 만큼 바로 저장한다. 도중에 실패하면 다시 실행할 때 남은 문제만 보낸다.
            ProblemEmbedding.objects.bulk_create(
                [ProblemEmbedding(problem_id=pid, text=text, vector=item.embedding)
                 for (pid, text), item in zip(batch, response.data, strict=True)],
                update_conflicts=True, unique_fields=['problem'], update_fields=['text', 'vector'],
            )
            self.stdout.write(f'  {i + len(batch)}/{total} 완료')
        self.stdout.write(self.style.SUCCESS('임베딩 저장 완료!'))
