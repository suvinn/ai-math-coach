from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from .graph import analyze_node, reveals_answer, similar_problem_ids
from .models import (
    ApiUsage, ChatLog, Problem, ProblemEmbedding, QuizSession, SessionProblem, SessionResult, User,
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

    def test_단원마다_푼_문제_수를_센다(self):
        _create_problem('A', problem_subtype='다른 유형')
        _create_problem('숨긴 문제', is_quizable=False)
        unit, = self.client.get('/api/v1/units').data['data']
        self.assertEqual((unit['total'], unit['solved']), (2, 1))
        self.assertEqual([(s['total'], s['solved']) for s in unit['subtypes']], [(1, 0), (1, 1)])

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


PASS  = '{"block": false, "reason": null}'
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
