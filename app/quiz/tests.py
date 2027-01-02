import json
import tempfile
from datetime import timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import MagicMock, patch
from urllib.parse import urlencode

import requests
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from pywebpush import WebPushException
from rest_framework.test import APIClient

from .figures import check_svg
from .graph import analyze_node, reveals_answer, similar_problem_ids
from .models import (
    ApiUsage, ChatLog, Homework, Problem, ProblemEmbedding, QuizSession, SessionProblem, SessionResult, User,
)
from .problem_text import build_problem_text
from .usage import cost, start_of_today


def _completion(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


def _create_problem(problem_id='P1', **overrides):
    fields = {
        'difficulty': '하',
        'chapter_major': '부등식',
        'chapter_middle': '일차부등식',
        'chapter_minor': '일차부등식의 풀이',
        'problem_subtype': '일차부등식 풀기',
        'question_text': '다음 부등식의 해를 구하시오.',
        'question_with_options': r'$4 x+7 \leq 19$',
        'answer': r'① $x \leq 3$',
        'grading_answer': '①',
        'explanation': r'$4 x \leq 12$이므로 $x \leq 3$',
        'is_quizable': True,
    }
    fields.update(overrides)
    return Problem.objects.create(id=problem_id, **fields)


class BuildProblemTextTests(SimpleTestCase):
    def build(self, question, detail):
        return build_problem_text(Problem(question_text=question, question_with_options=detail))

    def test_식만_따로_있으면_본문_뒤에_붙인다(self):
        self.assertEqual(
            self.build('다음 부등식의 해를 구하시오.', r'$4 x+7 \leq 19$'),
            '다음 부등식의 해를 구하시오.\n' + r'$4 x+7 \leq 19$',
        )

    def test_문제_전체와_보기가_있으면_한_번만_쓴다(self):
        full = '일차함수 $f(x)=5 x-1$에서 $f(4)-f(2)$의 값은? ① 6 ② 8'
        self.assertEqual(self.build('일차함수 $f(x)=5 x-1$에서 $f(4)-f(2)$의 값은?', full), full)

    def test_띄어쓰기만_다르면_같은_문장으로_본다(self):
        full = '일차방정식 $x+y=1$ 의 해는? ① 1 ② 2'
        self.assertEqual(self.build('일차방정식 $x+y=1$의  해는?', full), full)

    def test_본문의_일부만_있으면_본문만_쓴다(self):
        question = '일차함수 $y=a x+b$의 그래프가 그림과 같을 때, $a+b$의 값은?'
        self.assertEqual(self.build(question, '일차함수 $y=a x+b$의 그래프'), question)

    def test_HTML_표는_줄글로_바꾼다(self):
        table = (
            '<div class="inline-tabular"><table id="tabular"><tbody>'
            '<tr style="a"><td style="b">추의 무게(g)</td> <td>0</td> <td>10</td></tr> '
            '<tr><td><div class="inline-tabular sub-table"><table><tbody><tr><td>용수철의</td></tr> '
            '<tr><td>길이(mm)</td></tr></tbody></table> </div></td> <td>20</td> <td>24</td></tr>'
            '</tbody></table></div>'
        )
        self.assertEqual(
            self.build('표를 보고 식을 구하면?', table),
            '표를 보고 식을 구하면?\n추의 무게(g) | 0 | 10\n용수철의 길이(mm) | 20 | 24',
        )

    def test_부등호는_태그로_보지_않는다(self):
        text = '$a<b$이고 $c>d$일 때 옳은 것은?'
        self.assertEqual(self.build(text, None), text)

    def test_한쪽이_비어_있으면_다른_쪽을_쓴다(self):
        self.assertEqual(self.build('본문', None), '본문')
        self.assertEqual(self.build('', '보기'), '보기')


class AnalyzeNodeTests(SimpleTestCase):
    def top3(self, *stats):
        """stats: (유형, 틀린 수, 푼 수)"""
        wrong_problems = [
            {'problem_subtype': subtype, 'total_in_subtype': total}
            for subtype, wrong, total in stats
            for _ in range(wrong)
        ]
        return analyze_node({'wrong_problems': wrong_problems})['top3']

    def test_오답률이_높은_유형이_먼저_온다(self):
        self.assertEqual(self.top3(('절반', 1, 2), ('전부', 4, 4)), [('전부', 4), ('절반', 1)])

    def test_틀린_개수가_많아도_오답률이_낮으면_뒤로_간다(self):
        self.assertEqual(self.top3(('많이 풂', 3, 10), ('적게 풂', 1, 2)), [('적게 풂', 1), ('많이 풂', 3)])

    def test_오답률이_같으면_많이_틀린_유형이_먼저_온다(self):
        self.assertEqual(
            self.top3(('A', 1, 1), ('B', 1, 1), ('C', 1, 1), ('D', 4, 4)),
            [('D', 4), ('A', 1), ('B', 1)],
        )


class QuizApiTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='test-only')
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.problem = _create_problem()
        self.session = QuizSession.objects.create(
            user=self.user, chapter_major='부등식', chapter_middle='일차부등식',
            problem_count=1, status='completed',
        )
        SessionProblem.objects.create(session=self.session, problem=self.problem, order_index=1)
        SessionResult.objects.create(
            session=self.session, problem=self.problem, student_answer='②', is_correct=False,
        )


def _embed(problem, *numbers):
    """앞의 몇 자리만 정하고 나머지는 0으로 채운 벡터를 저장한다."""
    vector = [*numbers, *[0.0] * (1536 - len(numbers))]
    return ProblemEmbedding.objects.create(problem=problem, text=build_problem_text(problem), vector=vector)


class SimilarProblemTests(TestCase):
    def setUp(self):
        self.wrong = _create_problem('W')
        for problem_id, difficulty in (('A', '하'), ('B', '하'), ('C', '중'), ('D', '상')):
            _create_problem(problem_id, difficulty=difficulty)
        _create_problem('X', problem_subtype='다른 유형')
        _create_problem('Y', is_quizable=False)

    def pick(self, limit, difficulty='하', exclude=('W',)):
        return similar_problem_ids('W', self.wrong.problem_subtype, exclude, limit, difficulty)

    def test_난이도가_맞는_문제를_먼저_고르고_모자라면_같은_유형에서_채운다(self):
        self.assertEqual(self.pick(2), ['A', 'B'])
        self.assertEqual(self.pick(1, '중'), ['C'])
        self.assertEqual(self.pick(10), ['A', 'B', 'C', 'D'])

    def test_이미_푼_문제는_빼고_다른_유형으로_채우지_않는다(self):
        self.assertEqual(self.pick(10, exclude=('W', 'A', 'C')), ['B', 'D'])
        self.assertEqual(self.pick(10, exclude=('W', 'A', 'B', 'C', 'D')), [])

    def test_이름이_같아도_다른_단원의_유형에서는_고르지_않는다(self):
        _create_problem('Z', chapter_middle='연립일차방정식')
        self.assertNotIn('Z', self.pick(10))

    @skipUnless(connection.vendor == 'postgresql', '벡터 거리는 Postgres에서만 잰다')
    def test_난이도가_같으면_비슷한_문제가_먼저_온다(self):
        _embed(self.wrong, 1.0)
        _embed(Problem.objects.get(id='A'), 0.0, 1.0)
        self.assertEqual(self.pick(2), ['A', 'B'])   # 벡터가 없는 B는 뒤로 간다
        _embed(Problem.objects.get(id='B'), 1.0, 0.1)
        _embed(Problem.objects.get(id='C'), 1.0)
        self.assertEqual(self.pick(3), ['B', 'A', 'C'])


class RecommendationTests(QuizApiTestCase):
    def recommend(self):
        with patch('quiz.graph._get_client') as client:
            data = self.client.get(f'/api/v1/quiz/sessions/{self.session.id}/recommendations').data['data']
        client.assert_not_called()   # 저장해 둔 벡터만 쓰고 API는 부르지 않는다
        return data

    def test_비슷한_문제를_추천으로_저장한다(self):
        for problem_id, difficulty in (('A', '하'), ('B', '하'), ('C', '중')):
            _create_problem(problem_id, difficulty=difficulty)
        data = self.recommend()
        self.assertEqual([r['problem_id'] for r in data['recommendations']], ['A', 'C', 'B'])
        self.assertEqual(data['weak_subtypes'][0]['original_problem_id'], self.problem.id)
        self.assertEqual(self.recommend(), data)

    def test_전에_푼_문제는_추천하지_않는다(self):
        _create_problem('A')
        old = QuizSession.objects.create(user=self.user, chapter_major='', chapter_middle='', problem_count=1)
        SessionResult.objects.create(session=old, problem_id='A', student_answer='①', is_correct=True)
        self.assertEqual(self.recommend()['recommendations'], [])


class QuizFlowTests(QuizApiTestCase):
    URL = '/api/v1/quiz/sessions'

    def create(self, **body):
        return self.client.post(self.URL, body, format='json')

    def new_quiz(self, count=10, **body):
        return self.create(chapter_major='부등식', chapter_middle='일차부등식', problem_count=count, **body)

    def submit(self, session_id, problem_id, answer):
        answers = [{'problem_id': problem_id, 'user_answer': answer}]
        return self.client.post(f'{self.URL}/{session_id}/submit', {'answers': answers}, format='json')

    def test_한_번_푼_문제는_새_문제로_내지_않는다(self):
        self.assertEqual(self.new_quiz().data['message'], '이 범위의 문제를 모두 풀었어요.')
        _create_problem('A')
        _create_problem('B', problem_subtype='다른 유형')
        session = self.new_quiz().data['data']['session_id']
        self.assertEqual(set(SessionProblem.objects.filter(session=session).values_list('problem_id', flat=True)), {'A', 'B'})
        only_b = self.new_quiz(problem_subtype='다른 유형').data['data']['session_id']
        self.assertEqual(SessionProblem.objects.get(session=only_b).problem_id, 'B')

    def test_다른_학생이_푼_문제는_새_문제다(self):
        self.client.force_authenticate(User.objects.create_user('other'))
        self.assertEqual(self.new_quiz().status_code, 201)
        self.assertEqual(self.create(problem_ids=['P1'], parent_session_id=self.session.id).status_code, 404)
        self.assertEqual(self.client.get('/api/v1/users/me/wrong-notes').data['data'], [])

    def test_다시_풀어_맞히면_오답_노트에_표시한다(self):
        def note():
            row, = self.client.get('/api/v1/users/me/wrong-notes').data['data']
            return row['wrong_count'], row['solved']
        _create_problem('맞힌 문제')
        SessionResult.objects.create(session=self.session, problem_id='맞힌 문제', student_answer='①', is_correct=True)
        self.assertEqual(note(), (1, False))
        for answer, expected in (('③', (2, False)), ('①', (2, True))):
            again = self.create(problem_ids=['P1'], parent_session_id=self.session.id).data['data']
            self.assertEqual(again['session_type'], 'review_1')
            self.assertEqual(self.submit(again['session_id'], 'P1', answer).status_code, 200)
            self.assertEqual(note(), expected)


class TeachingTests(TestCase):
    """숙제 → 보충 → 확인 → 보고서"""

    def setUp(self):
        self.student = User.objects.create_user('student', first_name='별명')
        self.api = APIClient()
        self.api.force_authenticate(self.student)
        self.teacher = APIClient()
        self.teacher.force_authenticate(User.objects.create_user('teacher', is_staff=True))
        for subtype in ('A', 'B'):
            for i, difficulty in enumerate('하하하하중중중중상상'):
                _create_problem(f'{subtype}{i}', problem_subtype=subtype, difficulty=difficulty,
                                question_text=f'{subtype}{i} 문제',
                                wrong_reasons={'②': f'{subtype} 실수'})
        self.today = timezone.localdate()

    def call(self, client, method, path, body=None, code=200):
        response = getattr(client, method)(f'/api/v1/{path}', body, format='json')
        self.assertEqual(response.status_code, code, response.data)
        return response.data.get('data')

    def assign(self, code=201, **body):
        data = self.call(self.teacher, 'post', f'teacher/students/{self.student.id}/homework',
                         {'due_date': str(self.today + timedelta(days=3)), **body}, code)
        return data and Homework.objects.get(id=data['id']).session

    def preview(self, *units, code=200, **body):
        """units: (문제 수, 유형들)이나 소단원까지 적은 것"""
        rows = [u if isinstance(u, dict) else {'count': u[0], 'subtypes': list(u[1])} for u in units]
        rows = [{'chapter_major': '부등식', 'chapter_middle': '일차부등식', **r} for r in rows]
        data = self.call(self.teacher, 'post', f'teacher/students/{self.student.id}/preview',
                         {'units': rows, 'ratio': self.ratio(100, 0, 0), **body}, code)
        self.drawn = data
        return data and [p['id'] for p in data['problems']]

    def ratio(self, *percents):
        return dict(zip('하중상', percents))

    def reasons(self):
        return [p['reason'] for p in self.drawn['problems']]

    def progress(self, count, subtypes=('A', 'B')):
        return self.preview((count, subtypes))

    def solve(self, session, wrong=(), days_ago=0):
        answers = [{'problem_id': p, 'user_answer': '②' if i in wrong else '①'} for i, p in enumerate(self.ids(session))]
        self.call(self.api, 'post', f'quiz/sessions/{session.id}/submit', {'answers': answers})
        QuizSession.objects.filter(id=session.id).update(completed_at=timezone.now() - timedelta(days=days_ago))

    def ids(self, session):
        return list(session.session_problems.order_by('order_index').values_list('problem_id', flat=True))

    def detail(self):
        return self.call(self.teacher, 'get', f'teacher/students/{self.student.id}')

    def suggested(self):
        return [(r['problem_subtype'], r['purpose'], r['ready'], r['count']) for r in self.detail()['suggestions']]

    def candidates(self, purpose, subtype='A'):
        query = urlencode({'chapter_middle': '일차부등식', 'problem_subtype': subtype, 'purpose': purpose})
        return [c['id'] for c in self.call(self.teacher, 'get', f'teacher/students/{self.student.id}/candidates?{query}')]

    def assign_extra(self, purpose, count):
        """권하는 순서대로 count개를 골라 숙제로 낸다."""
        return self.assign(extras=[{'purpose': purpose, 'problem_ids': self.candidates(purpose)[:count]}])

    def mark(self, session, cause):
        for result in session.results.filter(is_correct=False):
            self.call(self.teacher, 'patch', f'teacher/results/{result.id}', {'mistake_type': cause})

    def test_유형을_돌아가며_뽑고_낸_문제는_다시_뽑지_않는다(self):
        self.assertEqual(self.progress(3), ['A0', 'A1', 'B0'])
        self.assertEqual(self.progress(3), ['A0', 'A1', 'B0'])   # 뽑아 보기만 해서는 저장되지 않는다
        self.assign(progress=self.progress(3))
        self.assertEqual(self.progress(1), ['B1'])               # 진도로 덜 낸 유형이 먼저다
        self.assertEqual(self.reasons(), ['waiting'])
        self.assertEqual(self.preview((1, 'A'), exclude=['A2']), ['A3'])
        self.assertEqual(len(self.progress(50)), 17)             # 새 문제가 있는 만큼만 준다

    def test_안_푼_유형을_먼저_다_풀었으면_틀린_유형부터_뽑는다(self):
        for name in 'CD':
            for i in range(4):
                _create_problem(f'{name}{i}', problem_subtype=name)
        self.assertEqual(self.progress(2, 'ABCD'), ['A0', 'B0'])   # 단원에 놓인 순서대로
        self.solve(self.assign(progress=['A0', 'B0', 'C0']), wrong=[1, 2])
        self.assertEqual(self.progress(1, 'ABCD'), ['D0'])         # 틀린 유형보다 안 푼 유형이 먼저다
        self.assertEqual(self.reasons(), ['new'])
        self.solve(self.assign(progress=['D0', 'C1']), wrong=[1])
        self.assertEqual(self.progress(1, 'ABCD'), ['C2'])         # C는 두 번, B는 한 번 틀렸다
        self.assertEqual(self.progress(3, 'ABCD'), ['A1', 'B1', 'C2'])
        self.assertEqual(self.reasons(), ['solved', 'wrong', 'wrong'])
        self.assign(progress=['C2'])                               # 아직 제출하지 않은 숙제에 있는 유형은 미룬다
        self.assertEqual(self.progress(1, 'ABCD'), ['B1'])

    def test_보충으로_낸_문제_때문에_진도에서_밀리지_않는다(self):
        self.solve(self.assign(progress=['A0', 'B0', 'B1']), wrong=[0])
        self.solve(self.assign(extras=[{'purpose': 'support', 'problem_ids': ['A1', 'A2', 'A3']}]))
        self.assertEqual(self.progress(1), ['A4'])   # 진도로는 A를 한 번, B를 두 번 냈다

    def test_여러_소단원을_한_숙제로_내고_정한_문제가_그대로_나간다(self):
        for i, difficulty in enumerate('하중상'):
            _create_problem(f'C{i}', chapter_middle='연립방정식', problem_subtype='C', difficulty=difficulty)
        other = {'chapter_middle': '연립방정식', 'subtypes': ['C'], 'count': 2}
        self.assertEqual(self.preview((1, 'B'), other), ['B0', 'C0', 'C1'])
        self.assertEqual(self.ids(self.assign(progress=['C2', 'B0', 'A9'])), ['C2', 'B0', 'A9'])
        for bad in (['C2'], ['A1', 'A1'], ['없는 문제'], []):   # 낸 문제, 두 번, 없는 문제, 빈 목록
            self.assign(400, progress=bad)
        self.assertEqual(Homework.objects.count(), 1)
        for bad in ([(1, 'A'), (1, 'B')], [(51, 'A')], [(0, 'A')], [(1, '')], []):   # 소단원 두 번, 너무 많음, 0개, 유형 없음
            self.preview(*bad, code=400)
        for bad in ({}, {'하': 100}, self.ratio(50, 40, 20), self.ratio(-10, 100, 10), {**self.ratio(50, 50, 0), '최상': 0}):
            self.preview((1, 'A'), ratio=bad, code=400)

    def levels(self, *units, **body):
        self.preview(*units, **body)
        return ''.join(p['difficulty'] for p in self.drawn['problems'])

    def test_비율대로_난이도를_섞는다(self):
        for count, expected in ((1, '중'), (3, '하중상'), (5, '하하중중상'), (10, '하하하중중중중중상상')):
            for names in ('AB', 'BA') if count > 5 else ('A', 'AB'):
                self.assertEqual(sorted(self.levels((count, names), ratio=self.ratio(30, 50, 20))), sorted(expected))
        self.assertEqual(self.drawn['wanted'], self.ratio(3, 5, 2))
        # 한 유형 안에서는 쉬운 문제부터 나오고, 여러 소단원에 난이도가 고루 들어간다.
        self.assertEqual(self.levels((5, 'A'), ratio=self.ratio(30, 50, 20)), '하하중중상')
        for i in range(10):
            _create_problem(f'C{i}', chapter_middle='연립방정식', problem_subtype='C', difficulty='하하하하중중중중상상'[i])
        other = {'chapter_middle': '연립방정식', 'subtypes': ['C'], 'count': 5}
        self.assertEqual(self.levels((5, 'A'), other, ratio=self.ratio(40, 40, 20)), '하하중중상하하중중상')

    def test_난이도가_모자라면_가까운_것으로_채운다(self):
        self.assertEqual(self.preview((3, 'A'), ratio=self.ratio(0, 0, 100)), ['A4', 'A8', 'A9'])
        self.assertEqual(self.drawn['wanted'], self.ratio(0, 0, 3))
        self.assertEqual(self.levels((10, 'A'), ratio=self.ratio(100, 0, 0)), '하하하하중중중중상상')

    def test_시험에서_틀린_유형은_하와_중을_하나씩_낸다(self):
        missed = lambda count, subtypes='AB', names='A': {'count': count, 'subtypes': list(subtypes), 'missed': list(names)}
        self.assertEqual(self.preview(missed(3)), ['A0', 'A4', 'B0'])
        self.assertEqual(self.reasons(), ['missed', 'missed', 'new'])
        self.assertEqual(self.drawn['wanted'], {'하': 2, '중': 1, '상': 0})
        # 비율은 나머지 문제에만 쓰고, 문제 수가 늘어도 시험에서 틀린 유형은 2문제이다
        self.assertEqual(self.preview(missed(4), ratio=self.ratio(0, 0, 100)), ['A0', 'A4', 'B8', 'B9'])
        self.assertEqual(self.preview(missed(5, 'A')), ['A0', 'A4'])
        self.assertEqual(self.preview(missed(4, names='AB')), ['A0', 'A4', 'B0', 'B4'])
        # 뽑은 그대로 진도 숙제로 낼 수 있고, 하를 다 냈으면 가까운 난이도로 채운다
        self.assign(progress=self.preview(missed(3)))
        self.assertEqual(self.preview(missed(2, 'A'), exclude=['A1', 'A2', 'A3']), ['A5', 'A6'])
        self.assertEqual(self.drawn['wanted'], {'하': 1, '중': 1, '상': 0})

    def test_맞힌_유형에_어려운_문제를_틀린_유형에_쉬운_문제를_준다(self):
        half = self.ratio(50, 50, 0)
        self.assertEqual(self.levels((2, 'AB'), ratio=half), '하중')   # 둘 다 처음이면 뒤쪽 유형이 어렵다
        self.solve(self.assign(progress=['A0', 'B4']), wrong=[1])
        self.assertEqual(self.levels((2, 'AB'), ratio=half), '중하')   # 맞힌 A에 중, 틀린 B에 하
        self.mark(QuizSession.objects.get(), 'calc')
        self.assertEqual(self.levels((2, 'AB'), ratio=half), '하중')   # 실수였으면 중을 풀던 B가 더 준비됐다

    def test_바꿀_수_있는_문제는_아직_내지_않은_것이다(self):
        self.assign(progress=['A0', 'A5'])
        self.assertEqual(self.candidates('progress'), ['A1', 'A2', 'A3', 'A4', 'A6', 'A7', 'A8', 'A9'])

    def test_유형마다_낸_문제와_상태를_센다(self):
        _create_problem('숨긴 문제', problem_subtype='A', is_quizable=False)
        self.solve(self.assign(progress=self.progress(2, ['A'])), wrong=[0])
        self.assign(progress=self.progress(3, ['A']))
        unit, = self.detail()['units']
        self.assertEqual([tuple(s.values()) for s in unit['subtypes']],
                         [('A', 10, 5, 2, 1, 'support'), ('B', 10, 0, 0, 0, 'ok')])

    def test_나눠_푼_답을_저장하고_제출하면_목록에서_빠진다(self):
        session = self.assign(progress=self.progress(2))
        self.call(self.api, 'post', f'quiz/sessions/{session.id}/draft', {'problem_id': 'A0', 'user_answer': '③'})
        row, = self.call(self.api, 'get', 'users/me/homework')
        self.assertEqual((row['total'], row['answered']), (2, 1))
        problems = self.call(self.api, 'get', f'quiz/sessions/{session.id}/problems')['problems']
        self.assertEqual([p['draft_answer'] for p in problems], ['③', None])
        self.solve(session)
        self.assertEqual(self.call(self.api, 'get', 'users/me/homework'), [])
        self.call(self.api, 'post', f'quiz/sessions/{session.id}/draft', {'problem_id': 'A0', 'user_answer': '①'}, 404)

    def test_개념을_몰랐으면_2문제를_풀고_다음_주에_확인한다(self):
        first = self.assign(progress=self.progress(2, ['A']))
        self.solve(first, wrong=[0], days_ago=15)
        self.assertEqual(self.suggested(), [('A', 'support', True, 2)])
        support = self.assign_extra('support', 2)
        self.assertEqual([Problem.objects.get(id=i).difficulty for i in self.ids(support)], ['하', '중'])
        self.assertEqual(self.suggested(), [])   # 이미 숙제로 나갔다
        self.solve(support, days_ago=2)
        self.assertEqual(self.suggested(), [('A', 'check', False, 2)])   # 이유를 적지 않아도 개념으로 본다. 아직 이르다
        self.mark(first, 'concept')
        self.assertEqual(self.suggested(), [('A', 'check', False, 2)])
        QuizSession.objects.filter(id=support.id).update(completed_at=timezone.now() - timedelta(days=7))
        self.assertEqual(self.suggested(), [('A', 'check', True, 2)])

        # 앞 문제를 틀리고 뒤 문제를 맞혀도 다시 보충한다.
        self.solve(self.assign_extra('check', 2), wrong=[0])
        self.assertEqual(self.suggested(), [('A', 'support', True, 2)])

    def test_보충에서_하나라도_틀리면_확인하지_않고_다시_보충한다(self):
        self.solve(self.assign(progress=self.progress(1, ['A'])), wrong=[0])
        self.solve(self.assign_extra('support', 2), wrong=[1])
        self.assertEqual(self.suggested(), [('A', 'support', True, 2)])

    def test_시험에서_틀린_유형은_앱에서_틀린_유형처럼_보충하고_확인한다(self):
        for wrong, days_ago, expected in ([], 6, ('A', 'check', True, 2)), ([1], 0, ('B', 'support', True, 2)):
            ids = self.preview({'count': 2, 'subtypes': [expected[0]], 'missed': [expected[0]]})
            session = self.assign(extras=[{'purpose': 'support', 'problem_ids': [i]} for i in ids])
            self.solve(session, wrong=wrong, days_ago=days_ago)
            self.assertIn(expected, self.suggested())
        self.assertEqual(len(self.candidates('check')), 8)
        weak = {w['problem_subtype']: (w['total'], w['extra_total'], w['extra_correct']) for w in self.report(13, 0)['weak']}
        self.assertEqual(weak, {'A': (0, 2, 2), 'B': (0, 2, 1)})

    def test_실수였으면_2문제를_맞히면_끝난다(self):
        first = self.assign(progress=self.progress(1, ['A']))
        self.solve(first, wrong=[0])
        for cause in ('calc', 'misread'):
            self.mark(first, cause)
            self.assertEqual(self.suggested(), [('A', 'support', True, 2)])
        again = self.assign_extra('support', 2)
        self.solve(again, wrong=[1])
        self.assertEqual(self.suggested(), [('A', 'support', True, 2)])
        self.mark(again, 'calc')
        self.assertEqual(self.suggested(), [('A', 'support', True, 2)])
        self.solve(self.assign_extra('support', 2))
        self.assertEqual(self.suggested(), [])
        # 끝난 뒤에 또 틀리면 그때부터 새로 센다.
        self.solve(self.assign(progress=self.progress(1, ['A'])), wrong=[0])
        row, = self.detail()['suggestions']
        self.assertEqual((row['wrong'], row['total'], row['unchecked']), (1, 1, 1))

    def test_다시_푼_문제는_세지_않는다(self):
        first = self.assign(progress=self.progress(2, ['A']))
        self.solve(first, wrong=[0, 1])
        again = self.call(self.api, 'post', 'quiz/sessions', {
            'problem_ids': ['A0'], 'parent_session_id': first.id}, 201)
        self.solve(QuizSession.objects.get(id=again['session_id']), wrong=[0])
        row, = self.detail()['suggestions']
        self.assertEqual((row['wrong'], row['total'], [m['reason'] for m in row['mistakes']]), (2, 2, ['A 실수'] * 2))

    def test_숙제_결과에_유형별로_지금까지의_기록을_보여_준다(self):
        def rows(session):
            data = self.call(self.teacher, 'get', f'teacher/homework/{session.homework.id}')
            return [(s['problem_subtype'], s['total'], s['wrong'], s['state'], s['given']) for s in data['subtypes']]

        first = self.assign(progress=['A0', 'B0', 'A1'])
        self.assertEqual(rows(first), [('A', 0, 0, 'ok', False), ('B', 0, 0, 'ok', False)])
        self.solve(first, wrong=[0], days_ago=9)
        self.assertEqual(rows(first), [('A', 2, 1, 'support', False), ('B', 1, 0, 'ok', False)])
        self.mark(first, 'calc')
        support = self.assign_extra('support', 2)
        self.assertEqual(rows(first)[0], ('A', 2, 1, 'support', True))    # 보충을 이미 숙제로 냈다
        self.solve(support)
        self.assertEqual(rows(first)[0], ('A', 4, 1, 'done', False))      # 지난 숙제를 열어도 끝난 것으로 보인다
        self.assertEqual(rows(support), [('A', 4, 1, 'done', False)])

    def test_숙제_결과에_다시_푼_횟수와_결과를_보여_준다(self):
        def rows():
            data = self.call(self.teacher, 'get', f'teacher/homework/{first.homework.id}')['problems']
            # 숙제 목록의 남은 문제 수는 문제마다 보여 주는 결과와 늘 맞아야 한다.
            row = next(h for h in self.detail()['homeworks'] if h['id'] == first.homework.id)
            self.assertEqual(row['left'], sum(p['is_correct'] is False and not (p['retry'] or {}).get('solved') for p in data))
            return [p['retry'] and (p['retry']['count'], p['retry']['solved'], (self.today - p['retry']['day']).days) for p in data]

        def again(problem_id, wrong, days_ago):
            made = self.call(self.api, 'post', 'quiz/sessions', {
                'problem_ids': [problem_id], 'parent_session_id': first.id}, 201)
            self.solve(QuizSession.objects.get(id=made['session_id']), wrong=[0] if wrong else [], days_ago=days_ago)

        first = self.assign(progress=['A0', 'A1', 'A2'])
        self.assertEqual(rows(), [None] * 3)                       # 아직 제출하지 않았다
        self.solve(first, wrong=[0, 1], days_ago=6)
        self.assertEqual(rows(), [None] * 3)
        again('A0', True, 5)
        self.assertEqual(rows(), [(1, False, 5), None, None])
        again('A0', False, 4)
        self.assertEqual(rows(), [(2, True, 4), None, None])
        again('A0', False, 3)                                      # 맞힌 뒤에 더 푼 것은 세지 않는다
        self.assertEqual(rows(), [(2, True, 4), None, None])
        again('A0', True, 2)                                       # 다시 틀리면 오답 노트로 돌아간다
        self.assertEqual(rows(), [(4, False, 2), None, None])
        again('A0', False, 1)
        self.assertEqual(rows(), [(5, True, 1), None, None])

    def test_선생님이_고른_문제만_나간다(self):
        self.solve(self.assign(progress=self.progress(1, ['A'])), wrong=[0])
        ids = self.candidates('support')
        self.assertEqual(sorted(ids), [f'A{i}' for i in range(1, 10)])   # 새 문제를 모두 보여 준다
        self.assertEqual(self.candidates('support', 'B'), [])            # 푼 적 없는 유형
        session = self.assign(progress=self.progress(2), extras=[{'purpose': 'support', 'problem_ids': [ids[4], ids[1]]}])
        rows = session.session_problems.order_by('order_index').values_list('problem_id', 'purpose')
        self.assertEqual(list(rows)[2:], [(ids[4], 'support'), (ids[1], 'support')])
        self.assertNotIn(ids[4], self.candidates('support'))
        count = QuizSession.objects.count()
        for bad in ([ids[4]], ['A0'], ['없는 문제'], [ids[2], ids[2]], []):   # 낸 문제, 푼 문제, 없는 문제, 두 번, 빈 목록
            self.assign(400, extras=[{'purpose': 'support', 'problem_ids': bad}])
        self.assertEqual(QuizSession.objects.count(), count)

    def test_틀린_이유는_틀린_문제에만_적는다(self):
        session = self.assign(progress=self.progress(2, ['A']))
        self.solve(session, wrong=[0])
        wrong, right = session.results.get(is_correct=False), session.results.get(is_correct=True)
        self.call(self.teacher, 'patch', f'teacher/results/{wrong.id}', {'mistake_type': 'calc'})
        self.call(self.teacher, 'patch', f'teacher/results/{wrong.id}', {'mistake_type': '모름'}, 400)
        self.call(self.teacher, 'patch', f'teacher/results/{right.id}', {'mistake_type': 'calc'}, 404)
        self.call(self.api, 'patch', f'teacher/results/{wrong.id}', {'mistake_type': ''}, 403)
        rows = self.call(self.teacher, 'get', f'teacher/homework/{session.homework.id}')['problems']
        self.assertEqual([r['mistake_type'] for r in rows], ['calc', ''])
        self.call(self.teacher, 'patch', f'teacher/results/{wrong.id}', {'mistake_type': ''})
        self.assertEqual(self.detail()['suggestions'][0]['unchecked'], 1)

    def test_보고서는_기간_안의_기록만_쓴다(self):
        first = self.assign(progress=self.progress(4, ['A']))
        self.solve(first, wrong=[0, 1], days_ago=10)
        self.mark(first, 'concept')
        self.solve(self.assign_extra('support', 2), days_ago=5)
        self.solve(self.assign_extra('check', 2), days_ago=0)
        path = f'teacher/students/{self.student.id}'
        goal, = self.call(self.teacher, 'post', f'{path}/goals', [{
            'chapter_major': '부등식', 'chapter_middle': '일차부등식', 'due_date': str(self.today)}], 201)
        self.call(self.teacher, 'patch', f"teacher/goals/{goal['id']}", {'finished': True})

        now, before = self.report(13, 0), self.report(13, 1)
        self.assertEqual((now['units'][0]['total'], now['units'][0]['correct']), (4, 2))
        self.assertEqual((now['goal_total'], now['goal_done'], now['finished']), (1, 1, ['일차부등식']))
        weak, = now['weak']
        self.assertEqual((weak['wrong'], weak['total'], weak['state'], [m['reason'] for m in weak['mistakes']]),
                         (2, 4, 'done', ['A 실수']))
        self.assertEqual((weak['causes'], weak['extra_total'], weak['extra_correct']), ({'concept': 2}, 4, 4))
        self.assertEqual((before['weak'][0]['state'], before['weak'][0]['extra_total']), ('check', 2))
        self.assertEqual((before['finished'], self.report(0, 0)['units']), ([], []))
        self.call(self.teacher, 'post', f'{path}/reports', {
            'start_date': str(self.today), 'end_date': str(self.today - timedelta(days=1))}, 400)

    def report(self, start, end):
        made = self.call(self.teacher, 'post', f'teacher/students/{self.student.id}/reports', {
            'start_date': str(self.today - timedelta(days=start)), 'end_date': str(self.today - timedelta(days=end))}, 201)
        return self.call(self.teacher, 'get', f"teacher/reports/{made['id']}")

    def test_보고서_뒷장에는_앞으로_풀_보충_문제만_싣는다(self):
        self.solve(self.assign(progress=self.progress(1, ['A'])), wrong=[0])
        self.assertEqual(self.report(13, 0)['sheet'], [])
        ids = self.candidates('support')[:2]
        session = self.assign(progress=self.progress(2, ['B']), extras=[{'purpose': 'support', 'problem_ids': ids}])
        texts = [Problem.objects.get(id=i).question_text for i in ids]
        self.assertEqual([p['question_text'] for p in self.report(13, 0)['sheet']], texts)
        self.assertNotIn('answer', self.report(13, 0)['sheet'][0])
        self.solve(session)   # 제출한 뒤에 다시 열어도 그대로다
        self.assertEqual([p['question_text'] for p in self.report(13, 0)['sheet']], texts)
        Homework.objects.filter(session=session).update(due_date=self.today)
        self.assertEqual(self.report(13, 0)['sheet'], [])

    def test_제출한_숙제는_결과가_보이고_지울_수_없다(self):
        session = self.assign(progress=self.progress(2, ['A']))
        path = f'teacher/homework/{session.homework.id}'
        self.solve(session, wrong=[1])
        rows = self.call(self.teacher, 'get', path)['problems']
        self.assertEqual([(r['is_correct'], r['mistake']) for r in rows], [(True, ''), (False, 'A 실수')])
        self.call(self.teacher, 'delete', path, code=400)
        waiting = self.assign(progress=self.progress(2, ['A']))
        self.call(self.teacher, 'delete', f'teacher/homework/{waiting.homework.id}')
        self.assertFalse(QuizSession.objects.filter(id=waiting.id).exists())

    def test_안_한_숙제는_문제와_풀던_답을_두고_마감일만_바꿔_다시_낸다(self):
        session = self.assign(progress=self.progress(3))
        ids, path, later = self.ids(session), f'teacher/homework/{session.homework.id}', str(self.today + timedelta(days=4))
        self.call(self.api, 'post', f'quiz/sessions/{session.id}/draft', {'problem_id': ids[0], 'user_answer': '①'})
        Homework.objects.filter(session=session).update(due_date=self.today - timedelta(days=1))
        for bad in ({}, {'due_date': str(self.today - timedelta(days=1))}):
            self.call(self.teacher, 'patch', path, bad, 400)
        self.call(self.api, 'patch', path, {'due_date': later}, 403)
        self.call(self.teacher, 'patch', path, {'due_date': later})
        row, = self.call(self.api, 'get', 'users/me/homework')
        self.assertEqual((row['session_id'], str(row['due_date']), row['total'], row['answered']), (session.id, later, 3, 1))
        self.assertEqual(self.ids(session), ids)
        self.solve(session)
        self.call(self.teacher, 'patch', path, {'due_date': str(self.today)}, 400)
        self.assertEqual(str(Homework.objects.get(session=session).due_date), later)

    def test_목표는_여러_소단원을_한_번에_정하고_하나라도_틀리면_저장하지_않는다(self):
        _create_problem('다음 단원', chapter_middle='일차부등식의 활용')
        path = f'teacher/students/{self.student.id}/goals'
        def save(*rows, code=201):
            self.call(self.teacher, 'post', path, [
                {'chapter_major': '부등식', 'chapter_middle': m, 'due_date': d} for m, d in rows], code)
            return [(g['chapter_middle'], str(g['due_date'])) for g in self.detail()['goals']]
        first = [('일차부등식', '2027-01-09'), ('일차부등식의 활용', '2027-01-16')]
        self.assertEqual(save(*first), first)
        self.assertEqual(save(('일차부등식', '2027-01-12'), ('없는 단원', '2027-01-16'), code=400), first)
        self.assertEqual(save(code=400), first)
        self.assertEqual(save(('일차부등식', '2027-01-12')), [('일차부등식', '2027-01-12'), first[1]])

    def test_학생은_선생님_화면을_볼_수_없다(self):
        session = self.assign(progress=self.progress(1))
        for path in ('students', f'students/{self.student.id}', f'students/{self.student.id}/candidates', f'homework/{session.homework.id}', 'reports/1'):
            self.call(self.api, 'get', f'teacher/{path}', code=403)
        self.call(self.api, 'delete', f'teacher/homework/{session.homework.id}', code=403)
        self.call(self.api, 'post', f'teacher/students/{self.student.id}/homework', {}, 403)
        self.call(self.api, 'post', f'teacher/students/{self.student.id}/preview', {}, 403)
        other = APIClient()
        other.force_authenticate(User.objects.create_user('other'))
        self.call(other, 'post', f'quiz/sessions/{session.id}/draft', {'problem_id': 'A0', 'user_answer': '①'}, 404)
        self.call(other, 'get', f'quiz/sessions/{session.id}/problems', code=403)


PASS  = '{"block": false, "reason": null}'
class PushTests(TestCase):
    """숙제 알림"""
    ENDPOINT = 'https://fcm.googleapis.com/fcm/send/abc'

    def setUp(self):
        self.student = User.objects.create_user('student')
        self.api, self.teacher = APIClient(), APIClient()
        self.api.force_authenticate(self.student)
        self.teacher.force_authenticate(User.objects.create_user('teacher', is_staff=True))
        for i in range(9):
            _create_problem(f'P{i}')
        self.left = iter(range(9))
        key = StringIO()
        call_command('make_push_key', stdout=key)
        self.enterContext(self.settings(VAPID_PRIVATE_KEY=key.getvalue().strip()))
        self.webpush = self.enterContext(patch('quiz.push.webpush'))

    def turn_on(self, api=None, code=200, **body):
        response = (api or self.api).post('/api/v1/users/me/push', {
            'endpoint': self.ENDPOINT, 'p256dh': 'p' * 87, 'auth': 'a' * 22, **body}, format='json')
        self.assertEqual(response.status_code, code)
        return response.data.get('data')

    def assign(self):
        """숙제를 내고 알림의 결과를 돌려준다."""
        response = self.teacher.post(f'/api/v1/teacher/students/{self.student.id}/homework', {
            'due_date': '2027-01-01', 'progress': [f'P{next(self.left)}']}, format='json')
        self.assertEqual(response.status_code, 201)
        return self.teacher.get(f"/api/v1/teacher/homework/{response.data['data']['id']}").data['data']['notice']

    def is_on(self):
        return self.teacher.get(f'/api/v1/teacher/students/{self.student.id}').data['data']['push']

    def test_켠_학생에게만_새_숙제를_알린다(self):
        self.assertEqual((self.is_on(), self.assign()), (False, 'off'))
        self.webpush.assert_not_called()
        self.assertEqual(self.turn_on(hello=True), {'sent': True})
        self.assertEqual(self.turn_on(), {'sent': False})   # 화면을 열 때마다 다시 적어도 알림은 가지 않고 기기도 늘지 않는다
        self.assertEqual((self.is_on(), self.assign(), self.webpush.call_count), (True, 'sent', 2))
        device, message = self.webpush.call_args.args
        self.assertEqual((device['endpoint'], json.loads(message)),
                         (self.ENDPOINT, {'title': '새 숙제 1문제', 'body': '1월 1일 (금)까지예요. 눌러서 시작해요.'}))

    def test_다시_낸_숙제도_알린다(self):
        self.assertEqual(self.assign(), 'off')
        self.turn_on()
        homework, due = Homework.objects.get(), timezone.localdate()
        data = self.teacher.patch(f'/api/v1/teacher/homework/{homework.id}', {'due_date': str(due)}, format='json').data['data']
        self.assertEqual((data['notice'], json.loads(self.webpush.call_args.args[1])['title']), ('sent', '다시 낸 숙제 1문제'))

    def test_알림이_실패해도_숙제는_나간다(self):
        self.turn_on()
        for problem in (WebPushException('막힘', response=SimpleNamespace(status_code=500, text='')), requests.Timeout()):
            self.webpush.side_effect = problem
            with self.assertLogs('quiz.push', 'WARNING'):
                self.assertEqual(self.assign(), 'failed')
        self.webpush.side_effect = WebPushException('없는 기기', response=SimpleNamespace(status_code=410, text=''))
        with self.assertLogs('quiz.push', 'WARNING'):
            self.assertEqual(self.assign(), 'failed')
        self.assertEqual((self.is_on(), self.assign()), (False, 'off'))   # 학생이 끈 기기는 지웠다

    def test_기기마다_마지막에_켠_학생에게만_간다(self):
        self.turn_on()
        other = APIClient()
        other.force_authenticate(User.objects.create_user('other'))
        other.delete('/api/v1/users/me/push', {'endpoint': self.ENDPOINT}, format='json')   # 남의 기기는 끄지 못한다
        self.assertTrue(self.is_on())
        self.turn_on(other)
        self.assertFalse(self.is_on())
        self.turn_on()
        self.api.delete('/api/v1/users/me/push', {'endpoint': self.ENDPOINT}, format='json')
        self.assertFalse(self.is_on())

    def test_알림_서버가_아닌_주소는_받지_않는다(self):
        for url in ('http://fcm.googleapis.com/a', 'https://example.com/a', 'https://fcm.googleapis.com.example.com/a',
                    'https://localhost/a', 'https://fcm.googleapis.com:8000/a', 'https://x@127.0.0.1/a', 'https://[a', ''):
            self.turn_on(code=400, endpoint=url)
        self.turn_on(code=400, p256dh='짧음')
        self.turn_on(APIClient(), code=403)
        self.turn_on(endpoint='https://web.push.apple.com/abc')

    def test_키가_없거나_틀리면_알림을_쓰지_않는다(self):
        self.assertEqual(len(self.api.get('/api/v1/users/me/push').data['data']['key']), 87)
        for key in ('', '틀린 키', 'abc'):
            with self.settings(VAPID_PRIVATE_KEY=key):
                self.assertEqual(self.api.get('/api/v1/users/me/push').data['data'], {'key': ''})
                self.turn_on(code=400)
                self.assertEqual((self.is_on(), self.assign()), (None, None))


RIGHT = '{"checks": [], "wrong": false}'
WRONG = '{"checks": [], "wrong": true}'


class RevealsAnswerTests(SimpleTestCase):
    def test_정답_번호나_값을_말하면_찾는다(self):
        self.assertTrue(reveals_answer('정답은 ②예요.', '② 37'))
        self.assertTrue(reveals_answer('그래서 $a+b=37$이 돼요.', '② 37'))
        self.assertTrue(reveals_answer('모두 7개예요.', '③ 7개'))
        self.assertTrue(reveals_answer('답은 9예요.', '⑤ 9'))

    def test_다른_수의_일부이거나_풀이에_나온_한_자리_수는_넘어간다(self):
        self.assertFalse(reveals_answer('$a=137$을 넣어 보세요.', '② 37'))
        self.assertFalse(reveals_answer('$a$는 9의 배수예요.', '⑤ 9'))
        self.assertFalse(reveals_answer('$2x=9+1$을 풀어 보세요.', '⑤ 9'))

    def test_한_자리_정답을_구한_값으로_말하면_찾는다(self):
        self.assertTrue(reveals_answer('그래서 $x=7$이에요.', '③ $7$'))
        self.assertTrue(reveals_answer('$a + b = 7$이 돼요.', '③ $7$'))

    def test_식으로_된_정답은_적는_방법이_달라도_찾는다(self):
        self.assertTrue(reveals_answer('그래서 $a^8$이 돼요.', '① $a^{8}$'))
        self.assertTrue(reveals_answer(r'$4a^2 \times 3ab = 12 a^{3} b$예요.', '① $12a^{3}b$'))
        self.assertTrue(reveals_answer(r'$\dfrac{2x}{y}$만 남아요.', r'② $\frac{2x}{y}$'))
        self.assertTrue(reveals_answer(r'지수를 더하면 $2^{10}$이에요.', '⑤ $2^{10}$ MB'))

    def test_다른_식의_일부로_나온_것은_정답이_아니다(self):
        self.assertFalse(reveals_answer('$(-2a)^2$부터 계산해 보세요.', '④ $2a$'))
        self.assertFalse(reveals_answer('$2a^2$과 $12a$를 비교해 보세요.', '④ $2a$'))
        self.assertFalse(reveals_answer('$2a^{8}$이 아니에요.', '① $a^{8}$'))
        self.assertFalse(reveals_answer('$-4ab^2$의 부호를 보세요.', '① $4ab^{2}$'))


class ChatTestCase(QuizApiTestCase):
    ANSWER = '양변에서 7을 먼저 빼면 어떻게 될까요?'

    def setUp(self):
        super().setUp()
        self.problem.hint = '상수항을 먼저 옮겨 보세요.'
        self.problem.wrong_reasons = {'②': '부호를 바꾸지 않았어요.'}
        self.problem.save()

    def ask(self, replies, **body):
        self.llm = MagicMock()
        self.llm.chat.completions.create.side_effect = [_completion(r) for r in replies]
        with patch('quiz.graph._get_client', return_value=self.llm):
            return self.client.post(
                f'/api/v1/quiz/sessions/{self.session.id}/chat',
                {'problem_id': self.problem.id, 'question': '왜 틀렸어요?', **body},
                format='json',
            )

    def tutor_prompt(self):
        return self.llm.chat.completions.create.call_args_list[1].kwargs['messages'][0]['content']


class ChatTests(ChatTestCase):
    def test_식과_힌트와_고른_답의_오답_이유를_넘긴다(self):
        self.ask([PASS, self.ANSWER, RIGHT])
        for text in (r'$4 x+7 \leq 19$', '[학생이 고른 답]\n②', '상수항을 먼저 옮겨 보세요.', '부호를 바꾸지 않았어요.'):
            self.assertIn(text, self.tutor_prompt())

    def test_재도전에서_고른_답을_보내면_그_답을_쓴다(self):
        self.ask([PASS, self.ANSWER, RIGHT], student_answer='⑤')
        self.assertIn('[학생이 고른 답]\n⑤', self.tutor_prompt())
        self.assertNotIn('부호를 바꾸지 않았어요.', self.tutor_prompt())
        self.assertEqual(ChatLog.objects.get().student_answer, '⑤')

    def test_답_기록이_없으면_항목을_넣지_않는다(self):
        SessionResult.objects.all().delete()
        self.ask([PASS, self.ANSWER, RIGHT])
        self.assertNotIn('[학생이 고른 답]', self.tutor_prompt())

    def test_첫_질문에서_정답을_말하면_힌트로_바꾼다(self):
        response = self.ask([PASS, '정답은 ①이에요. 7을 빼면 돼요.'])
        self.assertEqual(response.data['data']['answer'], '부호를 바꾸지 않았어요.\n상수항을 먼저 옮겨 보세요.')
        self.assertEqual(ChatLog.objects.get().fallback_reason, 'reveals_answer')

    def test_두_번째_질문부터는_정답을_말할_수_있다(self):
        answer = r'7을 빼고 4로 나누면 $x \leq 3$이라서 ①이에요.'
        history = [{'role': 'user', 'text': '왜 틀렸어요?'}, {'role': 'ai', 'text': '힌트'}]
        response = self.ask([PASS, answer, RIGHT], history=history)
        self.assertEqual(response.data['data']['answer'], answer)

    def test_수학이_틀린_답변은_검수한_문장으로_바꾼다(self):
        self.assertIn('상수항을 먼저', self.ask([PASS, self.ANSWER, WRONG]).data['data']['answer'])
        history = [{'role': 'user', 'text': '왜 틀렸어요?'}]
        response = self.ask([PASS, self.ANSWER, WRONG], history=history)
        self.assertEqual(response.data['data']['answer'], self.problem.explanation)

    def test_검사에_실패한_답변은_보내지_않는다(self):
        response = self.ask([PASS, self.ANSWER, 'JSON이 아님'])
        self.assertNotIn(self.ANSWER, response.data['data']['answer'])
        self.assertEqual(ChatLog.objects.get().fallback_reason, 'check_failed')

    def test_대화를_저장한다(self):
        response = self.ask([PASS, self.ANSWER, RIGHT])
        self.assertEqual(response.data['data']['answer'], self.ANSWER)
        log = ChatLog.objects.get()
        self.assertEqual(
            (log.user, log.session, log.problem, log.student_answer, log.question, log.answer),
            (self.user, self.session, self.problem, '②', '왜 틀렸어요?', self.ANSWER),
        )
        self.assertFalse(log.is_blocked)
        self.assertEqual(log.fallback_reason, '')
        self.assertIsNotNone(log.created_at)

    def test_차단된_대화도_저장한다(self):
        response = self.ask(['{"block": true, "reason": "off_topic"}'], question='오늘 날씨 어때?')
        self.assertTrue(response.data['data']['is_blocked'])
        log = ChatLog.objects.get()
        self.assertTrue(log.is_blocked)
        self.assertEqual(log.block_reason, 'off_topic')


@override_settings(OPENAI_API_KEY='test-key')
class BuildVectorDbTests(TestCase):
    def setUp(self):
        self.problem = _create_problem()
        self.openai = patch('quiz.management.commands.build_vector_db.OpenAI').start()
        self.create = self.openai.return_value.embeddings.create
        self.create.side_effect = lambda model, input: SimpleNamespace(
            data=[SimpleNamespace(embedding=[0.5] * 1536) for _ in input],
        )
        self.addCleanup(patch.stopall)

    def build(self, *args):
        call_command('build_vector_db', *args, stdout=StringIO())

    def test_합친_본문을_임베딩하고_저장한다(self):
        self.build()
        text = build_problem_text(self.problem)
        self.assertEqual(self.create.call_args.kwargs['input'], [text])
        saved = ProblemEmbedding.objects.get()
        self.assertEqual((saved.problem_id, saved.text, len(saved.vector)), ('P1', text, 1536))

    def test_본문이_바뀐_문제만_다시_임베딩한다(self):
        _create_problem('P2')
        self.build()
        self.create.reset_mock()
        self.build()
        self.create.assert_not_called()
        Problem.objects.filter(id='P2').update(question_text='바뀐 본문')
        self.build()
        self.assertEqual(len(self.create.call_args.kwargs['input']), 1)
        self.assertIn('바뀐 본문', ProblemEmbedding.objects.get(problem_id='P2').text)

    def test_도중에_실패해도_저장한_벡터는_남는다(self):
        self.build()
        _create_problem('P2')
        self.create.side_effect = RuntimeError('API 오류')
        with self.assertRaises(RuntimeError):
            self.build()
        self.assertEqual(list(ProblemEmbedding.objects.values_list('problem_id', flat=True)), ['P1'])

    @override_settings(OPENAI_API_KEY='')
    def test_키가_없으면_시작하지_않고_개수만_볼_수는_있다(self):
        with self.assertRaises(CommandError):
            self.build()
        self.build('--check')
        self.openai.assert_not_called()


def _paid(content, model='gpt-6-luna', tokens=(1000, 200, 100)):
    """토큰 수가 들어 있는 답변"""
    response = _completion(content)
    response.model = model
    response.usage = SimpleNamespace(
        prompt_tokens=tokens[0], completion_tokens=tokens[2],
        prompt_tokens_details=SimpleNamespace(cached_tokens=tokens[1]),
    )
    return response


class UsageTests(ChatTestCase):
    def ask_paid(self, *replies):
        llm = MagicMock()
        llm.chat.completions.create.side_effect = replies
        with patch('quiz.graph._get_client', return_value=llm):
            return self.client.post(
                f'/api/v1/quiz/sessions/{self.session.id}/chat',
                {'problem_id': self.problem.id, 'question': '왜 틀렸어요?'}, format='json',
            )

    def test_챗봇이_부른_API를_모두_남기고_비용을_계산한다(self):
        check = 'gpt-5.4-mini-2026-03-17'
        self.ask_paid(_paid(PASS, check), _paid(self.ANSWER), _paid(RIGHT, check))
        rows = list(self.user.api_usage.order_by('id'))
        self.assertEqual([(r.purpose, r.model) for r in rows], [('chat', check), ('chat', 'gpt-6-luna'), ('chat', check)])
        self.assertEqual((rows[0].input_tokens, rows[0].cached_tokens, rows[0].output_tokens), (1000, 200, 100))
        # 가격표: mini 0.75 / 0.075 / 4.5, luna 0.1 / 0.01 / 0.5 (100만 토큰당 달러)
        self.assertAlmostEqual(cost(rows), (2 * (800 * .75 + 200 * .075 + 100 * 4.5) + 800 * .1 + 200 * .01 + 100 * .5) / 1e6)
        self.assertIsNone(cost([ApiUsage(model='모르는 모델', input_tokens=1)]))

    def test_도중에_실패해도_그때까지_쓴_토큰은_남긴다(self):
        with self.assertRaises(RuntimeError):
            self.ask_paid(_paid(PASS), RuntimeError('API 오류'))
        self.assertEqual(self.user.api_usage.count(), 1)

    def test_기록하지_못해도_답변은_보낸다(self):
        with patch('quiz.usage.ApiUsage.objects.bulk_create', side_effect=RuntimeError), self.assertLogs('quiz.usage'):
            response = self.ask_paid(_paid(PASS), _paid(self.ANSWER), _paid(RIGHT))
        self.assertEqual(response.data['data']['answer'], self.ANSWER)


class DailyLimitTests(ChatTestCase):
    def block_reason(self):
        return self.ask([PASS, self.ANSWER, RIGHT]).data['data']['block_reason']

    @override_settings(DAILY_CHAT_LIMIT=2)
    def test_정한_수를_넘으면_API를_부르지_않는다(self):
        self.assertEqual([self.block_reason() for _ in range(3)], [None, None, 'daily_limit'])
        self.llm.chat.completions.create.assert_not_called()
        self.assertEqual(ChatLog.objects.count(), 2)

    @override_settings(DAILY_CHAT_LIMIT=1)
    def test_한국_시간으로_날이_바뀌면_다시_물을_수_있다(self):
        self.block_reason()
        midnight = start_of_today()
        self.assertEqual((midnight.hour, midnight.utcoffset().total_seconds()), (0, 9 * 3600))
        ChatLog.objects.update(created_at=midnight)
        self.assertEqual(self.block_reason(), 'daily_limit')
        ChatLog.objects.update(created_at=midnight - timedelta(seconds=1))
        self.assertIsNone(self.block_reason())

    @override_settings(DAILY_CHAT_LIMIT=1)
    def test_다른_학생의_질문은_세지_않고_학생마다_다르게_정한다(self):
        self.block_reason()
        ChatLog.objects.update(user=User.objects.create_user(username='other'))
        self.assertIsNone(self.block_reason())
        self.user.daily_chat_limit = 5
        self.assertIsNone(self.block_reason())
        self.user.daily_chat_limit = 0
        self.assertEqual(self.block_reason(), 'daily_limit')

    def test_너무_긴_질문은_받지_않는다(self):
        self.assertEqual(self.ask([], question='가' * 501).status_code, 400)
        self.llm.chat.completions.create.assert_not_called()


class SignupTests(TestCase):
    def setUp(self):
        cache.clear()

    def signup(self, **body):
        body = {'username': 'new', 'password': 'test-only', 'first_name': '별명', **body}
        return APIClient().post('/api/v1/auth/register', body, format='json').status_code

    def mode(self):
        return APIClient().get('/api/v1/auth/register').data['data']['mode']

    @override_settings(DEBUG=False, SIGNUP_CODE='')
    def test_서버에서_코드를_정하지_않으면_가입할_수_없다(self):
        self.assertEqual((self.mode(), self.signup(), self.signup(signup_code='')), ('closed', 403, 403))
        self.assertFalse(User.objects.exists())

    @override_settings(DEBUG=False, SIGNUP_CODE='초대-abc')
    def test_초대_코드가_맞아야_가입한다(self):
        self.assertEqual((self.mode(), self.signup(), self.signup(signup_code='틀림')), ('code', 403, 403))
        self.assertEqual(self.signup(signup_code=' 초대-abc '), 201)
        self.assertEqual(User.objects.get().first_name, '별명')

    @override_settings(DEBUG=True, SIGNUP_CODE='')
    def test_개발할_때는_코드_없이_가입한다(self):
        self.assertEqual((self.mode(), self.signup()), ('open', 201))

    @override_settings(DEBUG=False, SIGNUP_CODE='초대-abc')
    def test_여러_번_틀리면_잠시_막는다(self):
        self.assertEqual({self.signup(signup_code=str(i)) for i in range(20)}, {403})
        self.assertEqual(self.signup(signup_code='초대-abc'), 429)


class AdminTests(TestCase):
    def test_학생별_사용량이_보인다(self):
        self.client.force_login(User.objects.create_superuser('teacher', password='test-only'))
        student = User.objects.create_user('student')
        ApiUsage.objects.create(user=student, purpose='chat', model='gpt-6-luna', input_tokens=1_000_000)
        self.assertContains(self.client.get('/admin/quiz/user/'), '$0.100')
        self.assertContains(self.client.get('/admin/quiz/apiusage/'), 'gpt-6-luna')


SVG = '<svg viewBox="0 0 10 10"><circle cx="5" cy="5" r="4" fill="none" stroke="#1f2430"/></svg>'


class CheckSvgTests(SimpleTestCase):
    def test_도형과_글자만_있으면_그대로_돌려준다(self):
        self.assertEqual(check_svg(SVG), SVG)

    def test_실행되거나_밖을_부르는_내용은_막는다(self):
        for bad in (
            '<svg viewBox="0 0 1 1"><script>alert(1)</script></svg>',
            '<svg viewBox="0 0 1 1" onload="alert(1)"/>',
            '<svg viewBox="0 0 1 1"><image href="https://example.com/a.png"/></svg>',
            '<svg viewBox="0 0 1 1"><rect fill="url(https://example.com/a)"/></svg>',
            '<svg viewBox="0 0 1 1"><rect style="fill:red"/></svg>',
            '<!DOCTYPE svg><svg viewBox="0 0 1 1"/>',
            '<svg/>', '<p>글</p>', '<svg viewBox="0 0 1 1">',
        ):
            with self.subTest(bad), self.assertRaises(ValueError):
                check_svg(bad)


class ProblemFigureTests(QuizApiTestCase):
    OPTIONS = [{'text': '$x$', 'svg': SVG}] * 5

    def import_problem(self, figures=None):
        row = {
            'id': 'F1', 'difficulty': '하', 'chapter_major': '부등식', 'chapter_middle': '일차부등식',
            'chapter_minor': '풀이', 'problem_subtype': '수직선', 'question_text': '그림은?',
            'question_with_options': '그림은? ① 1 ② 2 ③ 3 ④ 4 ⑤ 5', 'answer': '② 2', 'grading_answer': '②',
            'is_multi_answer': False, 'explanation': '', 'hint': '', 'wrong_reasons': {}, 'answer_checked_by': 'code',
        }
        with tempfile.TemporaryDirectory() as folder:
            problems, path = Path(folder, 'problems.json'), Path(folder, 'figures.json')
            problems.write_text(json.dumps({'problems': [row]}), encoding='utf-8')
            args = [str(problems)]
            if figures is not None:
                path.write_text(json.dumps(figures), encoding='utf-8')
                args += ['--figures', str(path)]
            call_command('import_new_problems', *args, stdout=StringIO())
        return Problem.objects.get(id='F1')

    def test_그림_파일대로_맞추고_파일이_없으면_그대로_둔다(self):
        problem = self.import_problem({'F1': {'figure': SVG, 'option_figures': self.OPTIONS}})
        self.assertEqual((problem.figure, problem.option_figures), (SVG, self.OPTIONS))
        self.assertEqual(self.import_problem().figure, SVG)
        problem = self.import_problem({})
        self.assertEqual((problem.figure, problem.option_figures), ('', []))

    def test_잘못된_그림이_있으면_아무것도_넣지_않는다(self):
        for row in (
            {'figure': '<svg viewBox="0 0 1 1" onload="x"/>', 'option_figures': []},
            {'figure': '', 'option_figures': self.OPTIONS[:4]},
        ):
            with self.subTest(row), self.assertRaises(CommandError):
                self.import_problem({'F1': row})
        self.assertFalse(Problem.objects.filter(id='F1').exists())

    def test_학생과_선생님_화면에_그림을_보낸다(self):
        Problem.objects.update(figure=SVG, option_figures=self.OPTIONS)
        homework = Homework.objects.create(session=self.session, due_date=timezone.localdate())
        rows = self.client.get(f'/api/v1/quiz/sessions/{self.session.id}/problems').data['data']['problems']
        self.client.force_authenticate(User.objects.create_user('teacher', password='test-only', is_staff=True))
        rows = [*rows, *self.client.get(f'/api/v1/teacher/homework/{homework.id}').data['data']['problems']]
        self.assertEqual([(r['figure'], r['option_figures']) for r in rows], [(SVG, self.OPTIONS)] * 2)

    def test_챗봇이_읽는_글에는_그림이_없다(self):
        self.problem.figure = SVG
        self.assertNotIn('<svg', build_problem_text(self.problem))
