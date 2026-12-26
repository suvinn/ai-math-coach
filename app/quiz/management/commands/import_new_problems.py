import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from quiz.models import Problem

LABELS = '①②③④⑤'


class Command(BaseCommand):
    help = '새로 만든 문제(problems.json)를 DB에 넣는다. 같은 id가 있으면 내용을 갱신한다.'

    def add_arguments(self, parser):
        parser.add_argument('paths', nargs='+', help='problems.json 경로 (여러 개 가능)')

    @transaction.atomic
    def handle(self, *args, **options):
        created = updated = held = 0
        for path in options['paths']:
            with open(path, encoding='utf-8') as f:
                rows = json.load(f)['problems']
            for row in rows:
                self._check(row)
                # 코드로 검산할 수 없는데 사람도 아직 확인하지 않은 문제는 넣되 출제하지 않는다.
                quizable = row['answer_checked_by'] != 'human_needed'
                held += not quizable
                _, is_new = Problem.objects.update_or_create(
                    id=row['id'],
                    defaults={
                        'difficulty':            row['difficulty'],
                        'chapter_major':         row['chapter_major'],
                        'chapter_middle':        row['chapter_middle'],
                        'chapter_minor':         row['chapter_minor'],
                        'problem_subtype':       row['problem_subtype'],
                        'question_text':         row['question_text'],
                        'question_with_options': row['question_with_options'],
                        'answer':                row['answer'],
                        'grading_answer':        row['grading_answer'],
                        'is_multi_answer':       row['is_multi_answer'],
                        'explanation':           row['explanation'],
                        'hint':                  row['hint'],
                        'wrong_reasons':         row['wrong_reasons'],
                        'option_type':           'text',
                        'is_quizable':           quizable,
                    },
                )
                created += is_new
                updated += not is_new
        self.stdout.write(self.style.SUCCESS(f'추가 {created}개, 갱신 {updated}개, 확인 전이라 출제하지 않는 문제 {held}개'))

    def _check(self, row):
        """화면에서 고를 수 없거나 채점할 수 없는 문제는 넣지 않는다."""
        text = row['question_with_options']
        if any(text.count(label) != 1 for label in LABELS):
            raise CommandError(f"{row['id']}: 보기 ①~⑤가 하나씩 있어야 합니다.")
        if row['grading_answer'] not in LABELS or not row['answer'].startswith(row['grading_answer']):
            raise CommandError(f"{row['id']}: 정답 번호가 올바르지 않습니다.")
