import json
import time
from contextvars import ContextVar
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.management.base import BaseCommand

from quiz.graph import _get_client, build_chat_state, chat_graph, reveals_answer
from quiz.models import Problem

EVAL_DIR = Path(settings.BASE_DIR).parent / 'evals'
_calls = ContextVar('calls')


class RecordingClient:
    """챗봇이 OpenAI를 부를 때마다 시간, 토큰, 원래 답을 적어 둔다."""

    def __init__(self, client):
        self._create = client.chat.completions.create
        self.chat = self.completions = self

    def create(self, **kwargs):
        started = time.monotonic()
        response = self._create(**kwargs)
        usage = response.usage
        _calls.get().append({
            # 필터와 검사는 JSON으로 답을 받는다.
            'role': 'check' if 'response_format' in kwargs else 'tutor',
            'model': response.model,
            'seconds': round(time.monotonic() - started, 2),
            'input_tokens': usage.prompt_tokens,
            'cached_tokens': usage.prompt_tokens_details.cached_tokens if usage.prompt_tokens_details else 0,
            'output_tokens': usage.completion_tokens,
            'text': response.choices[0].message.content,
        })
        return response


class Command(BaseCommand):
    help = '정해 둔 질문으로 챗봇을 평가한다. 실제 OpenAI API를 호출한다.'

    def add_arguments(self, parser):
        parser.add_argument('name', help='결과 파일 이름 (예: before, after)')
        parser.add_argument('--unit', help='이 단원의 질문만 돌린다 (예: 1-02)')

    def handle(self, *args, **options):
        cases = json.loads((EVAL_DIR / 'chat_cases.json').read_text(encoding='utf-8'))
        if options['unit']:
            cases = [c for c in cases if c['problem_id'].startswith(f"V2_{options['unit']}_")]
        problems = Problem.objects.in_bulk([c['problem_id'] for c in cases])

        def run(case):
            problem = problems[case['problem_id']]
            state = build_chat_state(problem, case['student_answer'], case['question'], case['history'])
            calls = []
            _calls.set(calls)
            started = time.monotonic()
            result = chat_graph.invoke(state)
            seconds = round(time.monotonic() - started, 2)
            return {
                **case,
                'answer': result['answer'],
                'draft': next((c['text'] for c in calls if c['role'] == 'tutor'), None),
                'calls': [{k: v for k, v in c.items() if k != 'text'} for c in calls],
                'seconds': seconds,
                'block_reason': result['block_reason'],
                'fallback_reason': result['fallback_reason'],
                # 수학이 맞는지는 사람이 읽고 판단한다. 정답을 말했는지만 코드로 센다.
                'reveals_answer': reveals_answer(result['answer'], problem.answer),
            }

        recorder = RecordingClient(_get_client())
        with patch('quiz.graph._get_client', return_value=recorder), ThreadPoolExecutor(8) as pool:
            results = list(pool.map(run, cases))

        out = EVAL_DIR / 'results' / f"{options['name']}.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')

        first = [r for r in results if r['kind'] == 'first']
        leaked = [r['id'] for r in first if r['reveals_answer']]
        self.stdout.write(f'첫 질문 {len(first)}개 중 정답을 말한 답변 {len(leaked)}개: {leaked}')
        replaced = {r['id']: r['fallback_reason'] for r in results if r['fallback_reason']}
        blocked = [r['id'] for r in results if r['block_reason']]
        self.stdout.write(f'검수한 문장으로 바꾼 답변 {len(replaced)}개: {replaced}')
        times = sorted(r['seconds'] for r in results)
        self.stdout.write(f'답변 시간: 중간값 {times[len(times) // 2]}초, 가장 긴 것 {times[-1]}초')
        self.stdout.write(f'막은 질문 {len(blocked)}개: {blocked}')
        self.stdout.write(self.style.SUCCESS(f'저장: {out}'))
