"""선생님 화면. 관리자 계정(is_staff)만 쓸 수 있다."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from .figures import figure_fields
from .models import Homework, Problem, SessionProblem, SessionResult, StudyReport, UnitGoal
from .push import notify_homework, public_key
from .teaching import (
    EXTRA, LEVELS, candidates, create_homework, homework_subtypes, new_problems, pick_progress, report_data, retries,
    suggestions, unit_list, unsolved,
)

User = get_user_model()


def ok(data=None, code=status.HTTP_200_OK):
    return Response({'status': 'success', 'data': data}, status=code)


def error(message):
    return Response({'status': 'error', 'message': message}, status=status.HTTP_400_BAD_REQUEST)


def homework_summary(homework, left):
    """left는 teaching.unsolved의 결과"""
    session = homework.session
    problems = list(session.session_problems.all())
    return {
        'id':           homework.id,
        'session_id':   session.id,
        'due_date':     homework.due_date,
        'created_at':   session.created_at,
        'completed_at': session.completed_at,
        'total':        len(problems),
        'answered':     sum(bool(p.draft_answer) for p in problems),
        'score':        session.score,
        'left':         left[session.id],
        'notice':       homework.notice,
    }


def homeworks_of(user):
    return Homework.objects.filter(session__user=user).select_related('session').prefetch_related(
        Prefetch('session__session_problems', SessionProblem.objects.order_by('order_index'))).order_by('-id')


class TeacherView(APIView):
    permission_classes = [IsAdminUser]

    def student(self, student_id):
        return get_object_or_404(User, id=student_id, is_staff=False)


class StudentListView(TeacherView):
    def get(self, request):
        return ok([
            {
                'id':       student.id,
                'name':     student.first_name or student.username,
                'homework': next((homework_summary(h, unsolved(student)) for h in homeworks_of(student)[:1]), None),
                'todo':     sum(s['ready'] and s['count'] > 0 for s in suggestions(student)),
            }
            for student in User.objects.filter(is_staff=False, is_active=True).order_by('first_name', 'id')
        ])


class StudentDetailView(TeacherView):
    def get(self, request, student_id):
        student = self.student(student_id)
        left = unsolved(student)
        return ok({
            'id':          student.id,
            'name':        student.first_name or student.username,
            'push':        student.push_subscriptions.exists() if public_key() else None,   # 숙제 알림을 켰는지. 알림을 쓰지 않으면 None
            'suggestions': suggestions(student),
            'units':       unit_list(student),
            'homeworks':   [homework_summary(h, left) for h in homeworks_of(student)[:10]],
            'goals':       GoalSerializer(student.unit_goals.all(), many=True).data,
            'reports':     ReportSerializer(student.study_reports.all()[:10], many=True).data,
        })


MAX_PROGRESS = 50   # 한 숙제의 진도 문제 수. front/src/utils/homework.js의 MAX_COUNT와 같다


class UnitPickSerializer(serializers.Serializer):
    chapter_major  = serializers.CharField(max_length=50)
    chapter_middle = serializers.CharField(max_length=50)
    subtypes       = serializers.ListField(child=serializers.CharField(max_length=100), allow_empty=False, max_length=50)
    count          = serializers.IntegerField(min_value=1, max_value=MAX_PROGRESS)
    missed         = serializers.ListField(child=serializers.CharField(max_length=100), required=False, max_length=50)


class PreviewSerializer(serializers.Serializer):
    units   = UnitPickSerializer(many=True, allow_empty=False, max_length=20)
    ratio   = serializers.DictField(child=serializers.IntegerField(min_value=0, max_value=100))
    exclude = serializers.ListField(child=serializers.CharField(max_length=100), required=False, max_length=200)

    def validate_units(self, units):
        if len({(u['chapter_major'], u['chapter_middle']) for u in units}) != len(units):
            raise serializers.ValidationError('같은 소단원이 두 번 있다')
        if sum(u['count'] for u in units) > MAX_PROGRESS:
            raise serializers.ValidationError('문제가 너무 많다')
        return units

    def validate_ratio(self, ratio):
        if set(ratio) != set(LEVELS) or sum(ratio.values()) != 100:
            raise serializers.ValidationError('하, 중, 상의 합이 100이어야 한다')
        return ratio


class ExtraSerializer(serializers.Serializer):
    purpose     = serializers.ChoiceField(EXTRA)
    problem_ids = serializers.ListField(child=serializers.CharField(max_length=100), allow_empty=False, max_length=10)


class HomeworkSerializer(serializers.Serializer):
    due_date = serializers.DateField()
    progress = serializers.ListField(child=serializers.CharField(max_length=100), required=False, max_length=MAX_PROGRESS)
    extras   = ExtraSerializer(many=True, required=False, max_length=MAX_PROGRESS + 20)


class AgainSerializer(serializers.Serializer):
    due_date = serializers.DateField()

    def validate_due_date(self, day):
        if day < timezone.localdate():
            raise serializers.ValidationError('지난 날짜')
        return day


def problem_card(p):
    """선생님이 내기 전에 읽어 보는 문제"""
    return {
        'id': p.id, 'chapter_middle': p.chapter_middle, 'problem_subtype': p.problem_subtype, 'difficulty': p.difficulty,
        'question_text': p.question_text, 'question_with_options': p.question_with_options,
        'answer': p.answer, 'explanation': p.explanation, **figure_fields(p),
    }


class PreviewView(TeacherView):
    """정한 범위와 난이도 비율로 진도 문제를 뽑아 보여 준다. 저장하지 않는다."""

    def post(self, request, student_id):
        data = PreviewSerializer(data=request.data)
        if not data.is_valid():
            return error('범위와 문제 수, 난이도 비율을 다시 확인해 주세요.')
        picked, wanted = pick_progress(self.student(student_id), **data.validated_data)
        return ok({'problems': [{**problem_card(p), 'reason': reason} for p, reason in picked], 'wanted': wanted})


class CandidateView(TeacherView):
    """한 유형에서 낼 수 있는 새 문제. 보충과 확인은 권하는 순서로 준다."""

    def get(self, request, student_id):
        params, student = request.query_params, self.student(student_id)
        middle, subtype, purpose = params.get('chapter_middle'), params.get('problem_subtype'), params.get('purpose')
        if purpose == 'progress':
            problems = new_problems(student, middle, subtype)
        elif purpose in EXTRA:
            problems = candidates(student, middle, subtype, purpose)
        else:
            return error('진도인지 보충인지 확인인지 정해 주세요.')
        return ok([problem_card(p) for p in problems])


class HomeworkCreateView(TeacherView):
    def post(self, request, student_id):
        data = HomeworkSerializer(data=request.data)
        if not data.is_valid():
            return error('숙제 내용을 다시 확인해 주세요.')
        try:
            homework = create_homework(self.student(student_id), **data.validated_data)
        except ValueError:
            return error('이미 낸 문제가 들어 있어요. 화면을 새로 열어 다시 골라 주세요.')
        if homework is None:
            return error('낼 문제를 골라 주세요.')
        notify_homework(homework)
        return ok({'id': homework.id}, status.HTTP_201_CREATED)


class HomeworkDetailView(TeacherView):
    def get(self, request, homework_id):
        homework = get_object_or_404(homeworks_of_all(), id=homework_id)
        session = homework.session
        results = {r.problem_id: r for r in SessionResult.objects.filter(session=session)}
        again = retries(session)
        problems = []
        given = list(session.session_problems.select_related('problem').order_by('order_index'))
        for sp in given:
            p, r = sp.problem, results.get(sp.problem_id)
            problems.append({
                'order': sp.order_index, 'purpose': sp.purpose, 'chapter_middle': p.chapter_middle,
                'problem_subtype': p.problem_subtype, 'difficulty': p.difficulty,
                'question_text': p.question_text, 'question_with_options': p.question_with_options, **figure_fields(p),
                'answer': p.answer, 'explanation': p.explanation,
                'user_answer': r.student_answer if r else None,
                'is_correct':  r.is_correct if r else None,
                'result_id':   r.id if r else None,
                'mistake_type': r.mistake_type if r else '',
                'mistake':     p.wrong_reasons.get(r.student_answer, '') if r and not r.is_correct else '',
                'retry':       again.get(p.id),
            })
        return ok({
            **homework_summary(homework, unsolved(session.user)), 'student_id': session.user_id,
            'student_name': session.user.first_name or session.user.username, 'problems': problems,
            'subtypes': homework_subtypes(session.user, [sp.problem for sp in given]),
        })

    def patch(self, request, homework_id):
        """재출제: 아직 제출하지 않은 숙제를 마감일만 바꿔 다시 낸다. 문제와 풀던 답은 그대로 둔다."""
        homework = get_object_or_404(homeworks_of_all(), id=homework_id)
        data = AgainSerializer(data=request.data)
        if not data.is_valid():
            return error('마감 날짜를 오늘이나 그 뒤로 골라 주세요.')
        # 그사이 학생이 제출했으면 바꾸지 않는다.
        if not Homework.objects.filter(id=homework.id, session__status='in_progress').update(**data.validated_data):
            return error('이미 제출한 숙제는 다시 낼 수 없어요.')
        homework.refresh_from_db(fields=['due_date'])
        notify_homework(homework, again=True)
        return ok({'due_date': homework.due_date, 'notice': homework.notice})

    def delete(self, request, homework_id):
        homework = get_object_or_404(homeworks_of_all(), id=homework_id)
        if homework.session.status == 'completed':
            return error('이미 제출한 숙제는 지울 수 없어요.')
        homework.session.delete()
        return ok()


class MistakeTypeView(TeacherView):
    """수업에서 확인한 틀린 이유를 적는다. 빈 값이면 지운다."""

    def patch(self, request, result_id):
        result = get_object_or_404(SessionResult, id=result_id, is_correct=False)
        value = request.data.get('mistake_type') or ''
        if value and value not in dict(SessionResult._meta.get_field('mistake_type').choices):
            return error('틀린 이유를 다시 골라 주세요.')
        result.mistake_type = value
        result.save()
        return ok({'mistake_type': value})


def homeworks_of_all():
    return Homework.objects.select_related('session__user')


class GoalSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnitGoal
        fields = ['id', 'chapter_major', 'chapter_middle', 'due_date', 'finished_on']
        read_only_fields = ['finished_on']


class GoalCreateView(TeacherView):
    """소단원마다 마칠 날짜를 한 번에 저장한다. 이미 있는 목표는 날짜만 바꾼다."""

    @transaction.atomic
    def post(self, request, student_id):
        student = self.student(student_id)
        data = GoalSerializer(data=request.data, many=True, allow_empty=False, max_length=50)
        if not data.is_valid():
            return error('단원과 날짜를 골라 주세요.')
        units = set(Problem.objects.filter(is_quizable=True).values_list('chapter_major', 'chapter_middle').distinct())
        if any((g['chapter_major'], g['chapter_middle']) not in units for g in data.validated_data):
            return error('앱에 없는 단원이에요.')
        goals = [
            UnitGoal.objects.update_or_create(
                student=student, chapter_major=g['chapter_major'], chapter_middle=g['chapter_middle'],
                defaults={'due_date': g['due_date']})[0]
            for g in data.validated_data
        ]
        return ok(GoalSerializer(goals, many=True).data, status.HTTP_201_CREATED)


class GoalDetailView(TeacherView):
    def patch(self, request, goal_id):
        goal = get_object_or_404(UnitGoal, id=goal_id)
        goal.finished_on = timezone.localdate() if request.data.get('finished') else None
        goal.save()
        return ok(GoalSerializer(goal).data)

    def delete(self, request, goal_id):
        get_object_or_404(UnitGoal, id=goal_id).delete()
        return ok()


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = StudyReport
        fields = ['id', 'start_date', 'end_date', 'comment', 'next_plan']

    def validate(self, data):
        if 'start_date' in data and 'end_date' in data and data['start_date'] > data['end_date']:
            raise serializers.ValidationError('기간')
        return data


class ReportCreateView(TeacherView):
    def post(self, request, student_id):
        data = ReportSerializer(data=request.data)
        if not data.is_valid():
            return error('보고서 기간을 다시 확인해 주세요.')
        report = data.save(student=self.student(student_id))
        return ok({'id': report.id}, status.HTTP_201_CREATED)


class ReportDetailView(TeacherView):
    def get(self, request, report_id):
        report = get_object_or_404(StudyReport.objects.select_related('student'), id=report_id)
        return ok({
            **ReportSerializer(report).data, 'student_id': report.student_id,
            'student_name': report.student.first_name or report.student.username, **report_data(report),
        })

    def patch(self, request, report_id):
        report = get_object_or_404(StudyReport, id=report_id)
        for field in ('comment', 'next_plan'):
            if field in request.data:
                setattr(report, field, str(request.data[field])[:2000])
        report.save()
        return ok(ReportSerializer(report).data)

    def delete(self, request, report_id):
        get_object_or_404(StudyReport, id=report_id).delete()
        return ok()
