from io import StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from .graph import analyze_node, feedback_node, reveals_answer
from .models import ChatLog, Problem, QuizSession, SessionProblem, SessionResult, User
from .problem_text import build_problem_text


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
        return analyze_node({'all_correct': False, 'wrong_problems': wrong_problems})['top3']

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


class RecommendationQueryTests(QuizApiTestCase):
    def test_추천_질의에_식이_들어간다(self):
        with patch('quiz.views.coaching_graph.invoke', return_value={'ai_feedback': '피드백'}) as invoke:
            self.client.get(f'/api/v1/quiz/sessions/{self.session.id}/recommendations')
        wrong_problem = invoke.call_args.args[0]['wrong_problems'][0]
        self.assertIn(r'$4 x+7 \leq 19$', wrong_problem['problem_text'])

    def test_고른_답의_오답_이유를_코칭에_넘긴다(self):
        Problem.objects.filter(id=self.problem.id).update(wrong_reasons={'②': '부호를 바꾸지 않았어요.'}, hint='힌트')
        with patch('quiz.views.coaching_graph.invoke', return_value={'ai_feedback': '피드백'}) as invoke:
            self.client.get(f'/api/v1/quiz/sessions/{self.session.id}/recommendations')
        self.assertEqual(invoke.call_args.args[0]['wrong_problems'][0]['mistake'], '부호를 바꾸지 않았어요.')

    def test_합친_본문을_임베딩한다(self):
        llm = MagicMock()
        llm.chat.completions.create.return_value = _completion('피드백')
        collection = MagicMock()
        collection.query.return_value = {'ids': [[]]}
        with patch('quiz.graph._get_client', return_value=llm), \
             patch('quiz.graph._get_collection', return_value=collection):
            self.client.get(f'/api/v1/quiz/sessions/{self.session.id}/recommendations')
        self.assertEqual(
            llm.embeddings.create.call_args.kwargs['input'], [build_problem_text(self.problem)],
        )


PASS  = '{"block": false, "reason": null}'
RIGHT = '{"checks": [], "wrong": false}'
WRONG = '{"checks": [], "wrong": true}'


class CoachingFeedbackTests(SimpleTestCase):
    @override_settings(OPENAI_CHAT_MODEL='test-model', OPENAI_CHAT_EFFORT='none')
    def test_설정한_모델로_피드백을_만든다(self):
        llm = MagicMock()
        llm.chat.completions.create.return_value = _completion('피드백')
        with patch('quiz.graph._get_client', return_value=llm):
            state = {'top3': [('순환마디 찾기', 1)], 'wrong_problems': [
                {'problem_subtype': '순환마디 찾기', 'mistake': '첫째 자리를 안 뺐어요.', 'explanation': '빼고 센다.'},
                {'problem_subtype': '다른 유형', 'mistake': '다른 실수', 'explanation': ''},
            ]}
            self.assertEqual(feedback_node(state), {'ai_feedback': '피드백'})
        sent = llm.chat.completions.create.call_args.kwargs
        self.assertEqual((sent['model'], sent['reasoning_effort']), ('test-model', 'none'))
        self.assertIn('첫째 자리를 안 뺐어요. / 올바른 풀이: 빼고 센다.', sent['messages'][1]['content'])
        self.assertNotIn('다른 실수', sent['messages'][1]['content'])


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


class ChatTests(QuizApiTestCase):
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
        self.chroma = patch('quiz.management.commands.build_vector_db.chromadb.PersistentClient').start()
        self.addCleanup(patch.stopall)
        self.chroma.return_value.list_collections.return_value = [SimpleNamespace(name='problems')]

    def test_합친_본문을_임베딩하고_저장한다(self):
        create = self.openai.return_value.embeddings.create
        create.return_value = SimpleNamespace(data=[SimpleNamespace(embedding=[0.1])])
        call_command('build_vector_db', stdout=StringIO())
        text = build_problem_text(self.problem)
        self.assertEqual(create.call_args.kwargs['input'], [text])
        added = self.chroma.return_value.create_collection.return_value.add.call_args.kwargs
        self.assertEqual((added['ids'], added['documents']), (['P1'], [text]))

    def test_임베딩이_실패하면_기존_컬렉션을_지우지_않는다(self):
        self.openai.return_value.embeddings.create.side_effect = RuntimeError('API 오류')
        with self.assertRaises(RuntimeError):
            call_command('build_vector_db', stdout=StringIO())
        self.chroma.return_value.delete_collection.assert_not_called()

    @override_settings(OPENAI_API_KEY='')
    def test_키가_없으면_시작하지_않는다(self):
        with self.assertRaises(CommandError):
            call_command('build_vector_db', stdout=StringIO())
        self.chroma.assert_not_called()
