import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from quiz.figures import check_svg
from quiz.models import Problem

LABELS = '①②③④⑤'


class Command(BaseCommand):
    help = '새로 만든 문제(problems.json)를 DB에 넣는다. 같은 id가 있으면 내용을 갱신한다.'

    def add_arguments(self, parser):
        parser.add_argument('paths', nargs='+', help='problems.json 경로 (여러 개 가능)')
        parser.add_argument('--figures', help='figures.json 경로. 넣는 문제의 그림을 이 파일대로 맞춘다. 없으면 그림은 건드리지 않는다.')

    @transaction.atomic
    def handle(self, *args, **options):
        created = updated = held = drawn = 0
        figures = self._figures(options['figures'])
        for path in options['paths']:
            with open(path, encoding='utf-8') as f:
                rows = json.load(f)['problems']
            for row in rows:
                self._check(row)
                # 코드로 검산할 수 없는데 사람도 아직 확인하지 않은 문제는 넣되 출제하지 않는다.
                quizable = row['answer_checked_by'] != 'human_needed'
                held += not quizable
                figure = {} if figures is None else figures.get(row['id'], {'figure': '', 'option_figures': []})
                drawn += bool(figure.get('figure') or figure.get('option_figures'))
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
                        **figure,
                    },
                )
                created += is_new
                updated += not is_new
        self.stdout.write(self.style.SUCCESS(f'추가 {created}개, 갱신 {updated}개, 확인 전이라 출제하지 않는 문제 {held}개, 그림이 있는 문제 {drawn}개'))

    def _figures(self, path):
        if not path:
            return None
        with open(path, encoding='utf-8') as f:
            figures = json.load(f)
        for problem_id, row in figures.items():
            try:
                for svg in [row['figure']] * bool(row['figure']) + [o['svg'] for o in row['option_figures']]:
                    check_svg(svg)
            except ValueError as e:
                raise CommandError(f'{problem_id}: {e}') from e
            if len(row['option_figures']) not in (0, len(LABELS)):
                raise CommandError(f'{problem_id}: 보기 그림은 다섯 개여야 합니다.')
        return figures

    def _check(self, row):
        """화면에서 고를 수 없거나 채점할 수 없는 문제는 넣지 않는다."""
        text = row['question_with_options']
        if any(text.count(label) != 1 for label in LABELS):
            raise CommandError(f"{row['id']}: 보기 ①~⑤가 하나씩 있어야 합니다.")
        if row['grading_answer'] not in LABELS or not row['answer'].startswith(row['grading_answer']):
            raise CommandError(f"{row['id']}: 정답 번호가 올바르지 않습니다.")
