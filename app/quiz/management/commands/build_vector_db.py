from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from quiz.models import Problem
from quiz.problem_text import build_problem_text
from openai import OpenAI
import chromadb

# 한 번에 너무 많이 보내면 API 한도 초과 — 100개씩 배치 처리
BATCH_SIZE = 100


class Command(BaseCommand):
    help = '전체 문제를 임베딩해서 ChromaDB에 저장'

    def handle(self, *args, **options):
        if not settings.OPENAI_API_KEY:
            raise CommandError('OPENAI_KEY가 없습니다. .env에 먼저 넣어 주세요.')

        client = OpenAI(
            api_key=settings.OPENAI_API_KEY,
            base_url=settings.OPENAI_BASE_URL,
        )

        # 임베딩할 텍스트: 식과 보기까지 합친 문제 본문 (빈 문제는 건너뛰기)
        items = [(p, build_problem_text(p)) for p in Problem.objects.all()]
        items = [(p, text) for p, text in items if text]
        total = len(items)
        self.stdout.write(f'총 {total}개 문제 임베딩 시작...')

        # 임베딩을 모두 받은 뒤에 컬렉션을 바꾼다.
        # 도중에 API가 실패해도 기존 벡터 DB는 그대로 남는다.
        embeddings = []
        for i in range(0, total, BATCH_SIZE):
            response = client.embeddings.create(
                model='text-embedding-3-small',
                input=[text for _, text in items[i:i + BATCH_SIZE]],
            )
            embeddings.extend(item.embedding for item in response.data)
            self.stdout.write(f'  {len(embeddings)}/{total} 완료')

        # ChromaDB 컬렉션 재생성 (settings.CHROMA_DIR에 저장)
        chroma_client = chromadb.PersistentClient(path=str(settings.CHROMA_DIR))
        if 'problems' in [c.name for c in chroma_client.list_collections()]:
            chroma_client.delete_collection('problems')
        collection = chroma_client.create_collection('problems')

        for i in range(0, total, BATCH_SIZE):
            batch = items[i:i + BATCH_SIZE]
            collection.add(
                ids=[str(p.id) for p, _ in batch],
                embeddings=embeddings[i:i + BATCH_SIZE],
                metadatas=[
                    {
                        "problem_subtype": p.problem_subtype,
                        "chapter_minor": p.chapter_minor,
                        "chapter_middle": p.chapter_middle,
                        "difficulty": p.difficulty,
                        "is_quizable": str(p.is_quizable),
                    }
                    for p, _ in batch
                ],
                documents=[text for _, text in batch],
            )

        self.stdout.write(self.style.SUCCESS('벡터 DB 구축 완료!'))
