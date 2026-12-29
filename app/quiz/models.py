from django.db import models
from django.contrib.auth.models import AbstractUser
from django.conf import settings
from pgvector.django import VectorField


class User(AbstractUser):
    grade = models.CharField(max_length=10, default='중2')
    streak = models.IntegerField(default=0)
    last_active_date = models.DateField(null=True, blank=True)
    total_solved = models.IntegerField(default=0)
    # 회원가입 시 입력한 현재 진도 — 빠른 진단 세션 자동 생성에 사용
    current_chapter_major  = models.CharField(max_length=50, blank=True, default='')
    current_chapter_middle = models.CharField(max_length=50, blank=True, default='')
    daily_chat_limit = models.PositiveSmallIntegerField(
        '하루 질문 수', null=True, blank=True,
        help_text='비워 두면 기본값(DAILY_CHAT_LIMIT)을 쓰고, 0이면 챗봇을 막는다.',
    )

    class Meta:
        db_table = 'user'


class Problem(models.Model):
    id = models.CharField(max_length=50, primary_key=True)

    difficulty = models.CharField(max_length=5)
    chapter_major = models.CharField(max_length=50)
    chapter_middle = models.CharField(max_length=50)
    chapter_minor = models.CharField(max_length=50)
    problem_subtype = models.CharField(max_length=100)
    question_text = models.TextField()
    question_with_options = models.TextField(null=True, blank=True)
    question_image_bbox = models.JSONField(default=list)
    answer = models.CharField(max_length=200)
    explanation = models.TextField()
    hint = models.TextField(blank=True, default='')
    # 보기별 오답 이유: {"④": "..."}. 이유를 적어 둔 보기만 들어 있다.
    wrong_reasons = models.JSONField(blank=True, default=dict)
    # 문제 아래에 보여 줄 그림(SVG). 챗봇과 추천은 글만 읽는다.
    figure = models.TextField(blank=True, default='')
    # 보기를 그림으로 보여 줄 때만 쓴다: [{"text": "그림 앞에 쓸 글", "svg": "..."}, ...] 보기 순서대로
    option_figures = models.JSONField(blank=True, default=list)
    is_quizable = models.BooleanField(default=False)
    grading_answer = models.CharField(max_length=10, null=True, blank=True)
    is_multi_answer = models.BooleanField(default=False)
    option_type = models.CharField(
        max_length=20,
        choices=[("text", "text"), ("mixed_with_image", "mixed_with_image")],
        null=True,
        blank=True,
    )
    extraction_status = models.CharField(
        max_length=30,
        null=True,
        blank=True,
        help_text="recovered / recovered_needs_review",
    )
    recovered_answer = models.TextField(null=True, blank=True)
    answer_match = models.BooleanField(null=True, blank=True)
    backfilled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'problem'
        indexes = [
            models.Index(fields=['is_quizable']),
            models.Index(fields=['problem_subtype']),
            models.Index(fields=['is_quizable', 'difficulty']),      # 세션 생성 시 복합 필터
            models.Index(fields=['is_quizable', 'chapter_middle']),  # 단원 필터링
        ]


class ProblemEmbedding(models.Model):
    """비슷한 문제를 찾는 데 쓰는 벡터. build_vector_db가 채운다."""
    problem = models.OneToOneField(Problem, on_delete=models.CASCADE, primary_key=True, related_name='embedding')
    text    = models.TextField(help_text='임베딩한 문제 본문. 본문이 바뀐 문제만 다시 임베딩하려고 남긴다.')
    vector  = VectorField(dimensions=1536)   # text-embedding-3-small

    class Meta:
        db_table = 'problem_embedding'


class ProblemAsset(models.Model):
    """
    그래프/도형 등 텍스트로 표현 불가능한 보기(선택지) 이미지.
    option_type='mixed_with_image' 인 Problem에 한해 1개 이상 존재.
    """
    problem = models.ForeignKey(
        Problem, on_delete=models.CASCADE, related_name="assets",
    )
    asset_role = models.CharField(
        max_length=30,
        help_text="원본 class_name 그대로 저장: 정답(이미지) / 오답(이미지) 등",
    )
    image_path = models.CharField(max_length=500)
    bbox_x1 = models.FloatField()
    bbox_y1 = models.FloatField()
    bbox_x2 = models.FloatField()
    bbox_y2 = models.FloatField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["problem"])]


class QuizSession(models.Model):
    STATUS_CHOICES = [
        ('in_progress', 'In Progress'),
        ('completed',   'Completed'),
    ]
    SESSION_TYPE_CHOICES = [
        ('normal',    '일반 세션'),
        ('diagnosis', '빠른 진단'),   # ← 신규: 회원가입 직후 자동 생성
        ('review_1',  '1차 오답 보완'),
        ('review_2',  '2차 오답 보완'),
        ('homework',  '숙제'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    chapter_major  = models.CharField(max_length=50)
    chapter_middle = models.CharField(max_length=50)
    chapter_minor  = models.CharField(max_length=50, null=True, blank=True)
    problem_count  = models.IntegerField()
    status         = models.CharField(max_length=20, choices=STATUS_CHOICES, default='in_progress')
    score          = models.IntegerField(null=True, blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)
    completed_at   = models.DateTimeField(null=True, blank=True)
    session_type   = models.CharField(
        max_length=20,
        choices=SESSION_TYPE_CHOICES,
        default='normal',
    )
    parent_session = models.ForeignKey(
        'self',
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name='child_sessions',
    )

    class Meta:
        db_table = 'quiz_session'


class SessionProblem(models.Model):
    """세션에 출제된 문제 목록 + 순서"""
    session  = models.ForeignKey(QuizSession, on_delete=models.CASCADE, related_name='session_problems')
    problem  = models.ForeignKey(Problem, on_delete=models.PROTECT)
    order_index = models.IntegerField()
    # 숙제에만 쓴다. 왜 낸 문제인지와, 아직 제출하지 않은 답
    purpose      = models.CharField(max_length=10, null=True, blank=True, choices=[
        ('progress', '진도'), ('support', '보충'), ('check', '확인'),
    ])
    draft_answer = models.CharField(max_length=200, null=True, blank=True)

    class Meta:
        db_table = 'session_problem'
        unique_together = ('session', 'order_index')


class Homework(models.Model):
    """선생님이 낸 숙제. 문제와 답은 세션에 있다."""
    session  = models.OneToOneField(QuizSession, on_delete=models.CASCADE, related_name='homework')
    due_date = models.DateField()
    # 새 숙제 알림의 결과. 알림을 쓰지 않을 때 낸 숙제는 비어 있다
    notice   = models.CharField(max_length=10, null=True, blank=True, choices=[
        ('sent', '보냄'), ('failed', '보내지 못함'), ('off', '학생이 켜지 않음')])

    class Meta:
        db_table = 'homework'


class PushSubscription(models.Model):
    """숙제 알림을 켠 기기. 주소와 키는 브라우저가 만들어 준다."""
    user       = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='push_subscriptions')
    endpoint   = models.CharField(max_length=1000, unique=True)
    p256dh     = models.CharField(max_length=200)
    auth       = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'push_subscription'


class UnitGoal(models.Model):
    """진도 목표: 이 단원을 언제까지 마칠지"""
    student        = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='unit_goals')
    chapter_major  = models.CharField(max_length=50)
    chapter_middle = models.CharField(max_length=50)
    due_date       = models.DateField()
    finished_on    = models.DateField(null=True, blank=True)

    class Meta:
        db_table = 'unit_goal'
        ordering = ['due_date', 'id']
        unique_together = ('student', 'chapter_major', 'chapter_middle')


class StudyReport(models.Model):
    """학생과 학부모에게 주는 보고서. 숫자는 볼 때 기록으로 계산하고, 선생님이 쓴 글만 저장한다."""
    student    = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='study_reports')
    start_date = models.DateField()
    end_date   = models.DateField()
    comment    = models.TextField(blank=True, default='')
    next_plan  = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'study_report'
        ordering = ['-end_date', '-id']


class SessionResult(models.Model):
    """제출 후 채점 결과"""
    session        = models.ForeignKey(QuizSession, on_delete=models.CASCADE, related_name='results')
    problem        = models.ForeignKey(Problem, on_delete=models.PROTECT)
    student_answer = models.CharField(max_length=200)
    is_correct     = models.BooleanField()
    # 선생님이 수업에서 물어보고 적는 틀린 이유. 비어 있으면 아직 확인하지 않은 것
    mistake_type   = models.CharField(max_length=10, blank=True, default='', choices=[
        ('concept', '개념을 모름'), ('calc', '계산 실수'), ('misread', '문제를 잘못 읽음'),
    ])

    class Meta:
        db_table = 'session_result'
        unique_together = ('session', 'problem')


class WeaknessReport(models.Model):
    """세션당 1개 생성되는 분석 리포트"""
    session     = models.OneToOneField(QuizSession, on_delete=models.CASCADE, related_name='weakness_report')
    ai_feedback = models.TextField(null=True, blank=True)
    all_correct = models.BooleanField(default=False)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'weakness_report'


class WeakSubtype(models.Model):
    """취약 유형 Top N (최대 3개)"""
    report          = models.ForeignKey(WeaknessReport, on_delete=models.CASCADE, related_name='weak_subtypes')
    problem_subtype = models.CharField(max_length=100)
    wrong_count     = models.IntegerField()
    total_count     = models.IntegerField()
    rank            = models.IntegerField()

    class Meta:
        db_table = 'weak_subtype'
        ordering = ['rank']
        unique_together = ('report', 'rank')


class Recommendation(models.Model):
    report       = models.ForeignKey(WeaknessReport, on_delete=models.CASCADE, related_name='recommendations')
    weak_subtype = models.ForeignKey(WeakSubtype, on_delete=models.CASCADE, related_name='rec_problems', null=True, blank=True)
    problem      = models.ForeignKey(Problem, on_delete=models.PROTECT)
    similarity_score = models.FloatField(null=True, blank=True)
    order_index  = models.IntegerField()
    reason       = models.CharField(max_length=200, null=True, blank=True)

    class Meta:
        db_table = 'recommendation'
        ordering = ['order_index']


class SubtypeMastery(models.Model):
    """유저별 유형 마스터 현황 — submit 시마다 갱신"""
    user            = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='subtype_masteries')
    problem_subtype = models.CharField(max_length=100)
    mastered        = models.BooleanField(default=False)
    accuracy_before = models.FloatField(null=True, blank=True)
    accuracy_after  = models.FloatField(null=True, blank=True)
    total_attempts  = models.IntegerField(default=0)
    correct_count   = models.IntegerField(default=0)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'subtype_mastery'
        unique_together = ('user', 'problem_subtype')

class Post(models.Model):
    """문제별 토론 게시글"""
    problem    = models.ForeignKey(Problem, on_delete=models.CASCADE, related_name='posts')
    user       = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='posts')
    title      = models.CharField(max_length=200)
    content    = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'post'
        ordering = ['-created_at']


class Comment(models.Model):
    """게시글 댓글"""
    post       = models.ForeignKey(Post, on_delete=models.CASCADE, related_name='comments')
    user       = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='comments')
    content    = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'comment'
        ordering = ['created_at']


class ChatLog(models.Model):
    """해설 챗봇 대화 — 질문과 답변 한 쌍이 한 행"""
    user           = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='chat_logs')
    session        = models.ForeignKey(QuizSession, on_delete=models.CASCADE, related_name='chat_logs')
    problem        = models.ForeignKey(Problem, on_delete=models.PROTECT)
    student_answer = models.CharField(max_length=200, blank=True)
    question       = models.TextField()
    answer         = models.TextField()
    is_blocked     = models.BooleanField(default=False)
    block_reason   = models.CharField(max_length=30, blank=True)
    # AI 답변이 검사에 걸려 검수한 문장으로 바꾼 이유
    fallback_reason = models.CharField(max_length=30, blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'chat_log'
        ordering = ['created_at']


class ApiUsage(models.Model):
    """OpenAI를 한 번 부를 때마다 한 행. 비용은 볼 때 가격표로 계산한다."""
    user          = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='api_usage')
    purpose       = models.CharField(max_length=20, choices=[('chat', '챗봇'), ('coaching', 'AI 코칭')])
    model         = models.CharField(max_length=60)
    input_tokens  = models.PositiveIntegerField()
    cached_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'api_usage'
        ordering = ['-created_at']
        verbose_name = verbose_name_plural = 'API 사용량'
        indexes = [models.Index(fields=['user', 'created_at'])]
