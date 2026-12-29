from django.conf import settings
from django.contrib.auth import authenticate, login, logout, get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.middleware.csrf import get_token
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework import serializers, status
from .serializers import RegisterSerializer, ProblemPublicSerializer, ProblemWithAnswerSerializer
from .models import Problem, QuizSession, SessionProblem, SessionResult, WeaknessReport, WeakSubtype, Recommendation, ChatLog, Homework, PushSubscription
import random
from collections import Counter
from . import push
from .graph import build_chat_state, chat_graph, coaching_graph
from .teaching import used_ids
from .usage import chat_limit, chats_today, track

MAX_QUESTION_CHARS = 500


def _serialize_problem(problem, request, extra_fields=None):
    context = {'request': request}
    if extra_fields:
        context['extra_fields'] = extra_fields
    return ProblemPublicSerializer(problem, context=context).data


def _serialize_problem_with_answer(problem, request, extra_fields=None):
    context = {'request': request}
    if extra_fields:
        context['extra_fields'] = extra_fields
    return ProblemWithAnswerSerializer(problem, context=context).data


User = get_user_model()


def _error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'status': 'error', 'message': message}, status=code)


def signup_mode():
    """open: 누구나 가입(개발용), code: 초대 코드가 있어야 가입, closed: 가입할 수 없음"""
    if settings.SIGNUP_CODE:
        return 'code'
    return 'open' if settings.DEBUG else 'closed'


class RegisterView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = 'auth'

    def get(self, request):
        return Response({'status': 'success', 'data': {'mode': signup_mode()}})

    def post(self, request):
        mode = signup_mode()
        code = str(request.data.get('signup_code') or '').strip()
        if mode == 'closed':
            return Response({'status': 'error', 'message': '지금은 가입할 수 없어요.'},
                            status=status.HTTP_403_FORBIDDEN)
        if mode == 'code' and not constant_time_compare(code, settings.SIGNUP_CODE):
            return Response({'status': 'error', 'message': '초대 코드가 맞지 않아요.'},
                            status=status.HTTP_403_FORBIDDEN)
        serializer = RegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({'status': 'error', 'message': serializer.errors},
                            status=status.HTTP_400_BAD_REQUEST)
        if User.objects.filter(username=serializer.validated_data['username']).exists():
            return Response({'status': 'error', 'message': '이미 존재하는 아이디입니다.'},
                            status=status.HTTP_409_CONFLICT)
        user = serializer.save()
        response_data = {
            'username': user.username,
            'name':     user.first_name,
        }
        return Response({'status': 'success', 'data': response_data},
                        status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = 'auth'

    def post(self, request):
        username = request.data.get('username')
        password = request.data.get('password')
        if not username or not password:
            return Response({'status': 'error', 'message': 'username과 password를 입력해주세요.'},
                            status=status.HTTP_400_BAD_REQUEST)
        user = authenticate(request, username=username, password=password)
        if user is None:
            return Response({'status': 'error', 'message': '아이디 또는 비밀번호가 틀렸습니다.'},
                            status=status.HTTP_401_UNAUTHORIZED)
        login(request, user)
        return Response({
            'status': 'success',
            'data': {
                'username': user.username,
                'name': user.first_name,
                'is_teacher': user.is_staff,
            }
        })


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)
        return Response({'status': 'success', 'message': '로그아웃 되었습니다.'})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        u = request.user
        return Response({
            'status': 'success',
            'data': {
                'username': u.username,
                'name':     u.first_name,
                'is_teacher': u.is_staff,
            }
        })


class QuizSessionCreateView(APIView):
    """새 문제를 뽑거나(단원·유형·문제 수), 정해 준 문제로(problem_ids) 세션을 만든다."""

    def post(self, request):
        if request.data.get('problem_ids'):
            return self._create_review(request)

        chapter_major   = request.data.get('chapter_major')
        chapter_middle  = request.data.get('chapter_middle')
        problem_subtype = request.data.get('problem_subtype')
        problem_count   = request.data.get('problem_count')
        if not chapter_major or not chapter_middle or not problem_count:
            return _error('chapter_major, chapter_middle, problem_count는 필수입니다.')
        try:
            problem_count = int(problem_count)
        except (ValueError, TypeError):
            problem_count = 0
        if problem_count < 1:
            return _error('problem_count는 1 이상의 정수여야 합니다.')

        problems = Problem.objects.filter(
            chapter_major=chapter_major, chapter_middle=chapter_middle, is_quizable=True,
        )
        if problem_subtype:
            problems = problems.filter(problem_subtype=problem_subtype)
        if not problems.exists():
            return _error('해당 범위에 문제가 없습니다.')
        # 한 번 푼 문제는 새 문제로 다시 내지 않는다. 틀린 문제는 오답 노트에서 다시 푼다.
        unsolved = list(problems.exclude(id__in=used_ids(request.user)))
        if not unsolved:
            return _error('이 범위의 문제를 모두 풀었어요.')
        selected = random.sample(unsolved, min(problem_count, len(unsolved)))
        return self._save(request.user, chapter_major, chapter_middle, selected)

    def _create_review(self, request):
        try:
            parent = QuizSession.objects.get(id=request.data.get('parent_session_id'), user=request.user)
        except (QuizSession.DoesNotExist, ValueError, TypeError):
            return _error('부모 세션을 찾을 수 없습니다.', status.HTTP_404_NOT_FOUND)
        problem_ids = request.data['problem_ids']
        by_id = Problem.objects.filter(is_quizable=True).in_bulk(problem_ids)
        selected = [by_id[problem_id] for problem_id in problem_ids if problem_id in by_id]
        if not selected:
            return _error('다시 풀 문제를 찾을 수 없습니다.')
        return self._save(
            request.user, parent.chapter_major, parent.chapter_middle, selected,
            session_type='review_1' if parent.session_type in ('normal', 'homework') else 'review_2', parent_session=parent,
        )

    def _save(self, user, chapter_major, chapter_middle, selected, **fields):
        session = QuizSession.objects.create(
            user=user, chapter_major=chapter_major, chapter_middle=chapter_middle, chapter_minor='',
            problem_count=len(selected), **fields,
        )
        SessionProblem.objects.bulk_create(
            SessionProblem(session=session, problem=problem, order_index=index)
            for index, problem in enumerate(selected, start=1)
        )
        return Response({'status': 'success', 'data': {
            'session_id':   session.id,
            'session_type': session.session_type,
            'status':       session.status,
            'actual_count': len(selected),
            'created_at':   session.created_at,
        }}, status=status.HTTP_201_CREATED)


class QuizSessionProblemsView(APIView):

    def get(self, request, session_id):
        try:
            session = QuizSession.objects.get(id=session_id)
        except QuizSession.DoesNotExist:
            return Response({'status': 'error', 'message': '세션을 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)
        if session.user != request.user:
            return Response({'status': 'error', 'message': '접근 권한이 없습니다.'}, status=status.HTTP_403_FORBIDDEN)
        session_problems = SessionProblem.objects.filter(
            session=session
        ).select_related('problem').prefetch_related('problem__assets').order_by('order_index')
        problems = [
            _serialize_problem(sp.problem, request, extra_fields={'order': sp.order_index, 'draft_answer': sp.draft_answer})
            for sp in session_problems
        ]
        return Response({'status': 'success', 'data': {'session_id': session.id, 'status': session.status, 'total': len(problems), 'problems': problems}})


class DraftAnswerView(APIView):
    """숙제를 나눠 풀 수 있게, 제출하기 전에 고른 답을 저장한다."""

    def post(self, request, session_id):
        answer = str(request.data.get('user_answer') or '').strip()[:200]
        saved = SessionProblem.objects.filter(
            session_id=session_id, session__user=request.user, session__homework__isnull=False,
            session__status='in_progress', problem_id=str(request.data.get('problem_id')),
        ).update(draft_answer=answer)
        if not saved:
            return _error('저장할 숙제 문제를 찾을 수 없습니다.', status.HTTP_404_NOT_FOUND)
        return Response({'status': 'success', 'data': None})


class MyHomeworkView(APIView):
    """아직 제출하지 않은 숙제"""

    def get(self, request):
        rows = Homework.objects.filter(
            session__user=request.user, session__status='in_progress').order_by('due_date', 'id')
        data = []
        for homework in rows:
            answers = list(SessionProblem.objects.filter(
                session_id=homework.session_id).values_list('draft_answer', flat=True))
            data.append({
                'session_id': homework.session_id,
                'due_date':   homework.due_date,
                'total':      len(answers),
                'answered':   sum(bool(a) for a in answers),
            })
        return Response({'status': 'success', 'data': data})


class PushSerializer(serializers.Serializer):
    endpoint = serializers.CharField(max_length=1000)
    p256dh   = serializers.RegexField(r'^[\w-]{80,100}$')
    auth     = serializers.RegexField(r'^[\w-]{16,40}$')
    hello    = serializers.BooleanField(default=False)   # 방금 켰으면 잘 오는지 볼 수 있게 하나 보낸다

    def validate_endpoint(self, url):
        if not push.is_push_address(url):
            raise serializers.ValidationError('알림 서버의 주소가 아니다')
        return url


class PushView(APIView):
    """이 기기의 숙제 알림을 켜고 끈다."""

    def get(self, request):
        return Response({'status': 'success', 'data': {'key': push.public_key()}})

    def post(self, request):
        data = PushSerializer(data=request.data)
        if not push.public_key() or not data.is_valid():
            return Response({'status': 'error', 'message': '이 기기에서는 알림을 켤 수 없어요.'},
                            status=status.HTTP_400_BAD_REQUEST)
        row = data.validated_data
        # 한 기기를 여러 학생이 쓰면 마지막에 켠 학생의 알림만 간다.
        subscription, _ = PushSubscription.objects.update_or_create(endpoint=row['endpoint'], defaults={
            'user': request.user, 'p256dh': row['p256dh'], 'auth': row['auth']})
        sent = row['hello'] and push.send(subscription, '숙제 알림을 켰어요', '새 숙제가 나오면 이렇게 알려 드릴게요.')
        return Response({'status': 'success', 'data': {'sent': sent}})

    def delete(self, request):
        PushSubscription.objects.filter(user=request.user, endpoint=str(request.data.get('endpoint') or '')).delete()
        return Response({'status': 'success'})


class QuizSessionSubmitView(APIView):

    def post(self, request, session_id):
        try:
            session = QuizSession.objects.get(id=session_id)
        except QuizSession.DoesNotExist:
            return Response({'status': 'error', 'message': '세션을 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)
        if session.user != request.user:
            return Response({'status': 'error', 'message': '접근 권한이 없습니다.'}, status=status.HTTP_403_FORBIDDEN)
        if session.status == 'completed':
            return Response({'status': 'error', 'message': '이미 제출된 세션입니다.'}, status=status.HTTP_409_CONFLICT)
        answers = request.data.get('answers', [])
        if not answers:
            return Response({'status': 'error', 'message': 'answers가 비어있습니다.'}, status=status.HTTP_400_BAD_REQUEST)
        session_problems = SessionProblem.objects.filter(session=session).select_related('problem')
        problem_map = {sp.problem.id: sp.problem for sp in session_problems}
        results = []
        score = 0
        for answer in answers:
            problem_id  = answer.get('problem_id')
            user_answer = answer.get('user_answer', '').strip()[:200]
            if problem_id not in problem_map:
                continue
            problem = problem_map[problem_id]
            correct_label = problem.grading_answer or problem.answer.strip()
            if problem.is_multi_answer:
                submitted = set(s.strip() for s in user_answer.split(','))
                correct   = set(correct_label.split(','))
                is_correct = (submitted == correct)
            else:
                is_correct = (user_answer == correct_label)
            if is_correct:
                score += 1
            SessionResult.objects.create(
                session=session, problem=problem,
                student_answer=user_answer, is_correct=is_correct,
            )
            results.append({
                'problem_id':      problem_id,
                'user_answer':     user_answer,
                'correct_answer':  problem.answer,
                'grading_answer':  correct_label,
                'is_correct':      is_correct,
                'explanation':     problem.explanation,
                'hint':            problem.hint,
                'wrong_reason':    problem.wrong_reasons.get(user_answer, ''),
                'problem_subtype': problem.problem_subtype,
                'difficulty':      problem.difficulty,
            })
        session.status = 'completed'
        session.completed_at = timezone.now()
        session.score  = score
        session.save()
        return Response({'status': 'success', 'data': {'session_id': session.id, 'score': score, 'total': len(results), 'accuracy': round(score / len(results), 2) if results else 0, 'results': results}})


class QuizSessionWrongAnswersView(APIView):

    def get(self, request, session_id):
        try:
            session = QuizSession.objects.get(id=session_id)
        except QuizSession.DoesNotExist:
            return Response({'status': 'error', 'message': '세션을 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)
        if session.user != request.user:
            return Response({'status': 'error', 'message': '접근 권한이 없습니다.'}, status=status.HTTP_403_FORBIDDEN)
        if session.status != 'completed':
            return Response({'status': 'error', 'message': '아직 제출되지 않은 세션입니다.'}, status=status.HTTP_400_BAD_REQUEST)
        wrong_results = SessionResult.objects.filter(
            session=session, is_correct=False
        ).select_related('problem').prefetch_related('problem__assets')
        wrong_problems = [
            _serialize_problem_with_answer(result.problem, request, extra_fields={'user_answer': result.student_answer})
            for result in wrong_results
        ]
        return Response({'status': 'success', 'data': {'session_id': session.id, 'wrong_count': len(wrong_problems), 'wrong_problems': wrong_problems}})


class WrongNoteView(APIView):
    """오답 노트: 한 번이라도 틀린 문제와, 가장 최근에 풀었을 때 맞혔는지"""

    def get(self, request):
        notes = {}
        results = SessionResult.objects.filter(session__user=request.user).order_by('id')
        for r in results.values('problem_id', 'session_id', 'is_correct', 'session__created_at', 'session__completed_at',
                                'problem__chapter_middle', 'problem__problem_subtype', 'problem__difficulty'):
            note = notes.get(r['problem_id'])
            if note is None:
                if r['is_correct']:
                    continue
                note = notes[r['problem_id']] = {
                    'problem_id':      r['problem_id'],
                    'session_id':      r['session_id'],
                    'chapter_middle':  r['problem__chapter_middle'],
                    'problem_subtype': r['problem__problem_subtype'],
                    'difficulty':      r['problem__difficulty'],
                    'wrong_count':     0,
                }
            if not r['is_correct']:
                note['wrong_count'] += 1
                note['wrong_at'] = r['session__completed_at'] or r['session__created_at']
            note['solved'] = r['is_correct']
        data = sorted(notes.values(), key=lambda n: n['wrong_at'], reverse=True)
        return Response({'status': 'success', 'data': data})


class QuizSessionRecommendationsView(APIView):

    def get(self, request, session_id):
        try:
            session = QuizSession.objects.get(id=session_id)
        except QuizSession.DoesNotExist:
            return Response({'status': 'error', 'message': '세션을 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)
        if session.user != request.user:
            return Response({'status': 'error', 'message': '접근 권한이 없습니다.'}, status=status.HTTP_403_FORBIDDEN)
        if session.status != 'completed':
            return Response({'status': 'error', 'message': '아직 제출되지 않은 세션입니다.'}, status=status.HTTP_400_BAD_REQUEST)

        # 한 번 고른 문제는 다시 들어와도 그대로 보여 준다.
        try:
            report = session.weakness_report
            return Response({'status': 'success', 'data': _serialize_report(report)})
        except WeaknessReport.DoesNotExist:
            pass

        results = SessionResult.objects.filter(session=session).select_related('problem')
        wrong_results = [r for r in results if not r.is_correct]
        subtype_total = Counter(r.problem.problem_subtype for r in results)
        with transaction.atomic():
            report = WeaknessReport.objects.create(session=session, all_correct=not wrong_results)
            if wrong_results:
                state = coaching_graph.invoke({
                    'solved_ids':     list(used_ids(request.user)),
                    'wrong_problems': [
                        {
                            'problem_id':       r.problem.id,
                            'problem_subtype':  r.problem.problem_subtype,
                            'total_in_subtype': subtype_total[r.problem.problem_subtype],
                        }
                        for r in wrong_results
                    ],
                })
                for item in state['weak_subtypes_data']:
                    weak = WeakSubtype.objects.create(
                        report=report,
                        problem_subtype=item['problem_subtype'],
                        wrong_count=item['wrong_count'],
                        total_count=subtype_total[item['problem_subtype']],
                        rank=item['rank'],
                    )
                    # 하 난이도 1개 → 중 난이도 1개 → 하 난이도 1개 순서로 푼다.
                    ordered_ids = item['s1_ids'][:1] + item['mid_ids'] + item['s1_ids'][1:2]
                    Recommendation.objects.bulk_create(
                        Recommendation(report=report, weak_subtype=weak, problem_id=problem_id, order_index=index)
                        for index, problem_id in enumerate(ordered_ids, start=1)
                    )
        return Response({'status': 'success', 'data': _serialize_report(report)})


def _serialize_report(report):
    first_wrong = {}
    for problem_id, subtype in SessionResult.objects.filter(
            session=report.session, is_correct=False).order_by('id').values_list('problem_id', 'problem__problem_subtype'):
        first_wrong.setdefault(subtype, problem_id)
    return {
        'weak_subtypes': [
            {
                'rank':                weak.rank,
                'problem_subtype':     weak.problem_subtype,
                'original_problem_id': first_wrong.get(weak.problem_subtype),
            }
            for weak in report.weak_subtypes.all()
        ],
        'recommendations': [
            {'problem_id': r.problem_id, 'difficulty': r.problem.difficulty, 'rank': r.weak_subtype.rank}
            for r in report.recommendations.select_related('problem', 'weak_subtype').filter(weak_subtype__isnull=False)
        ],
    }


class CSRFTokenView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        token = get_token(request)
        return Response({"status": "success", "data": {"csrfToken": token}})


class QuizSessionChatView(APIView):

    def post(self, request, session_id):
        try:
            session = QuizSession.objects.get(id=session_id)
        except QuizSession.DoesNotExist:
            return Response({'status': 'error', 'message': '세션을 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)
        if session.user != request.user:
            return Response({'status': 'error', 'message': '접근 권한이 없습니다.'}, status=status.HTTP_403_FORBIDDEN)
        problem_id = request.data.get('problem_id')
        question   = request.data.get('question', '').strip()
        history    = request.data.get('history', [])
        if not problem_id or not question:
            return Response({'status': 'error', 'message': 'problem_id와 question은 필수입니다.'}, status=status.HTTP_400_BAD_REQUEST)
        if len(question) > MAX_QUESTION_CHARS:
            return Response({'status': 'error', 'message': f'질문은 {MAX_QUESTION_CHARS}자까지 쓸 수 있어요.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            problem = Problem.objects.get(id=problem_id)
        except Problem.DoesNotExist:
            return Response({'status': 'error', 'message': '문제를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)

        # 재도전 중에 고른 답은 서버에 저장되지 않아 화면에서 보내고, 없으면 제출 기록을 쓴다.
        student_answer = str(request.data.get('student_answer') or '').strip()[:200]
        if not student_answer:
            student_answer = SessionResult.objects.filter(
                session=session, problem=problem,
            ).values_list('student_answer', flat=True).first() or ''

        # 오늘 질문을 다 썼으면 API를 부르지 않고 알려 준다.
        limit = chat_limit(request.user)
        if chats_today(request.user) >= limit:
            answer = (f'오늘 할 수 있는 질문 {limit}개를 모두 썼어요. 해설을 다시 읽어 보고, 내일 또 물어봐 주세요.'
                      if limit else '지금은 챗봇을 쓸 수 없어요. 궁금한 점은 선생님께 물어봐 주세요.')
            return Response({'status': 'success', 'data': {
                'question': question, 'answer': answer, 'is_blocked': True, 'block_reason': 'daily_limit',
            }})

        # chat_graph 호출
        with track(request.user, 'chat'):
            result = chat_graph.invoke(build_chat_state(problem, student_answer, question, history))
        block_reason = result.get('block_reason')
        ChatLog.objects.create(
            user=request.user,
            session=session,
            problem=problem,
            student_answer=student_answer,
            question=question,
            answer=result['answer'],
            is_blocked=block_reason is not None,
            block_reason=block_reason or '',
            fallback_reason=result['fallback_reason'] or '',
        )
        return Response({'status': 'success', 'data': {
            'question':     question,
            'answer':       result['answer'],
            'is_blocked':   block_reason is not None,
            'block_reason': block_reason,
        }})
