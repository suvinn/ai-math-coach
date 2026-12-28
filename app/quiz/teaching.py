"""선생님이 숙제를 낼 때 쓰는 계산: 어느 유형을 보충할지, 어떤 문제를 낼지, 보고서에 무엇을 쓸지.

처음 보는 문제를 하나라도 틀리면 그 유형을 보충한다. 선생님이 적은 틀린 이유에 따라 길이 다르다.
    실수(계산, 잘못 읽음)       → 새 문제 2개 → 다 맞히면 끝, 틀리면 다시 보충
    개념을 모름, 아직 확인 안 함 → 새 문제 3개 → 5일 뒤 새 문제 2개로 확인 → 다 맞히면 끝
                                    └ 2개 이상 틀리면 바로 다시 보충
API는 쓰지 않는다. 오답 설명은 문제에 미리 써 둔 것을 보여 준다.
"""
from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .figures import figure_fields
from .graph import similar_problem_ids
from .models import Homework, Problem, QuizSession, SessionProblem, SessionResult

CARELESS        = ('calc', 'misread')   # 개념은 아는데 실수로 틀린 것
CARELESS_COUNT  = 2
CONCEPT_COUNT   = 3
CHECK_COUNT     = 2
CHECK_WAIT_DAYS = 5   # 보충한 직후가 아니라 다음 주 숙제에서 확인한다
EXTRA           = ('support', 'check')

# 한 유형(하 4, 중 4, 상 2)을 진도 숙제로 내는 순서
DIFFICULTY_ORDER = ['하', '중', '하', '중', '상', '하', '중', '하', '중', '상']


def solved_ids(user):
    """한 번이라도 답을 낸 문제"""
    return set(SessionResult.objects.filter(session__user=user).values_list('problem_id', flat=True))


def used_ids(user):
    """새 문제로 내면 안 되는 문제: 푼 문제와, 아직 제출하지 않은 숙제에 있는 문제"""
    waiting = SessionProblem.objects.filter(
        session__user=user, session__homework__isnull=False, session__status='in_progress',
    ).values_list('problem_id', flat=True)
    return solved_ids(user) | set(waiting)


def _day(moment):
    return timezone.localtime(moment).date()


def first_tries(user, until=None):
    """처음 보는 문제를 푼 기록을 푼 순서대로. 다시 푼 것은 빼서, 외워서 맞힌 것을 세지 않는다."""
    results = SessionResult.objects.filter(session__user=user).select_related('session', 'problem').order_by('id')
    purposes = {
        (sp['session_id'], sp['problem_id']): sp['purpose'] for sp in SessionProblem.objects.filter(
            session__user=user, purpose__isnull=False).values('session_id', 'problem_id', 'purpose')
    }
    seen, tries = set(), []
    for r in results:
        if r.problem_id in seen:
            continue
        seen.add(r.problem_id)
        day = _day(r.session.completed_at or r.session.created_at)
        if until and day > until:
            continue
        tries.append({
            'session_id': r.session_id,
            'problem':    r.problem,
            'day':        day,
            'purpose':    purposes.get((r.session_id, r.problem_id)),
            'is_correct': r.is_correct,
            'answer':     r.student_answer,
            'result_id':  r.id,
            'cause':      r.mistake_type,
        })
    return tries


def wrong_of(tries):
    return [t for t in tries if not t['is_correct']]


def is_careless(tries):
    """틀린 이유가 모두 실수로 확인됐는가"""
    wrong = wrong_of(tries)
    return bool(wrong) and all(t['cause'] in CARELESS for t in wrong)


def subtype_states(user, until=None):
    """푼 적이 있는 유형마다 지금 상태. {(중단원, 유형): {...}}
    tries는 처음 보는 문제를 푼 기록 전부, open은 그중 마지막 보충이 끝난 뒤의 것이다."""
    states = {}
    for t in first_tries(user, until):
        p = t['problem']
        s = states.setdefault((p.chapter_middle, p.problem_subtype), {
            'chapter_major': p.chapter_major, 'chapter_middle': p.chapter_middle, 'problem_subtype': p.problem_subtype,
            'state': 'ok', 'since': None, 'tries': [], 'open': [], 'rounds': {},
        })
        s['tries'].append(t)
        s['rounds'].setdefault((t['session_id'], t['purpose']), []).append(t)
    for s in states.values():
        # 한 숙제에서 함께 푼 보충(확인) 문제들은 한 번으로 본다.
        for (_, purpose), tries in s.pop('rounds').items():
            careless, wrong = is_careless(s['open']), len(wrong_of(tries))
            s['open'] += tries
            if purpose == 'support' and not careless:
                s['state'] = 'support' if wrong >= 2 else 'check'
            elif purpose in EXTRA:
                s['state'] = 'support' if wrong else 'done'
            elif wrong and s['state'] in ('ok', 'done'):
                s['state'] = 'support'
            else:
                continue
            s['since'] = tries[-1]['day']
            if s['state'] == 'done':
                s['open'] = []
    return states


def mistakes(tries, limit):
    """최근에 틀린 문제와 그 설명. 설명을 써 둔 답을 고른 문제가 먼저다."""
    rows = [
        {
            'result_id':             t['result_id'],
            'mistake_type':          t['cause'],
            'question_text':         t['problem'].question_text,
            'question_with_options': t['problem'].question_with_options,
            'answer':                t['problem'].answer,
            'user_answer':           t['answer'],
            'reason':                t['problem'].wrong_reasons.get(t['answer'], ''),
        }
        for t in reversed(wrong_of(tries))
    ]
    return sorted(rows, key=lambda r: not r['reason'])[:limit]


def suggestions(user):
    """다음 숙제에 넣을 보충과 확인 후보. 이미 숙제로 나간 유형은 뺀다."""
    waiting = set(SessionProblem.objects.filter(
        session__user=user, session__homework__isnull=False, session__status='in_progress', purpose__in=EXTRA,
    ).values_list('problem__chapter_middle', 'problem__problem_subtype'))
    used, today, rows = used_ids(user), timezone.localdate(), []
    for key, s in subtype_states(user).items():
        if s['state'] not in EXTRA or key in waiting:
            continue
        left = Problem.objects.filter(
            chapter_middle=key[0], problem_subtype=key[1], is_quizable=True).exclude(id__in=used).count()
        if s['state'] == 'check':
            count, ready_on = CHECK_COUNT, s['since'] + timedelta(days=CHECK_WAIT_DAYS)
        else:
            count, ready_on = CARELESS_COUNT if is_careless(s['open']) else CONCEPT_COUNT, today
        rows.append({
            'chapter_major':   s['chapter_major'],
            'chapter_middle':  s['chapter_middle'],
            'problem_subtype': s['problem_subtype'],
            'purpose':         s['state'],
            'wrong':           len(wrong_of(s['open'])),
            'total':           len(s['open']),
            'unchecked':       sum(not t['cause'] for t in wrong_of(s['open'])),
            'mistakes':        mistakes(s['open'], 3),
            'count':           min(left, count),
            'ready_on':        ready_on,
            'ready':           ready_on <= today,
        })
    return sorted(rows, key=lambda r: (not r['ready'], r['purpose'], -r['wrong']))


def unit_list(user):
    """단원과 유형별로 낸 문제, 푼 문제, 틀린 문제 수와 보충 상태"""
    solved, used, states = solved_ids(user), used_ids(user), subtype_states(user)
    units = {}
    rows = Problem.objects.filter(is_quizable=True).order_by('chapter_major', 'chapter_middle', 'id')
    for problem_id, major, middle, name in rows.values_list('id', 'chapter_major', 'chapter_middle', 'problem_subtype'):
        unit = units.setdefault((major, middle), {'chapter_major': major, 'chapter_middle': middle, 'subtypes': {}})
        state = states.get((middle, name), {'state': 'ok', 'tries': []})
        subtype = unit['subtypes'].setdefault(name, {
            'problem_subtype': name, 'total': 0, 'given': 0, 'solved': 0,
            'wrong': len(wrong_of(state['tries'])), 'state': state['state'],
        })
        subtype['total'] += 1
        subtype['given'] += problem_id in used
        subtype['solved'] += problem_id in solved
    return [{**unit, 'subtypes': list(unit['subtypes'].values())} for unit in units.values()]


def pick_progress(user, chapter_major, chapter_middle, subtypes, count, exclude=()):
    """진도 문제: 고른 유형을 돌아가며 하나씩, 쉬운 것과 보통을 섞어 뽑는다."""
    used = used_ids(user) | set(exclude)
    rows = Problem.objects.filter(
        chapter_major=chapter_major, chapter_middle=chapter_middle, is_quizable=True).order_by('id')
    groups = {}
    for p in rows:
        if not subtypes or p.problem_subtype in subtypes:
            group = groups.setdefault(p.problem_subtype, {'step': 0, 'now': 0, 'left': []})
            if p.id in used:
                group['step'] += 1
            else:
                group['left'].append(p)
    picked = []
    while len(picked) < count and any(g['left'] for g in groups.values()):
        # 이번 숙제에서 유형을 한 바퀴씩 돌고, 그 안에서는 지금까지 덜 낸 유형부터 낸다. 같으면 교과서 순서다.
        group = min((g for g in groups.values() if g['left']), key=lambda g: (g['now'], g['step']))
        want = DIFFICULTY_ORDER[group['step'] % len(DIFFICULTY_ORDER)]
        problem = next((p for p in group['left'] if p.difficulty == want), group['left'][0])
        group['left'].remove(problem)
        group['step'] += 1
        group['now'] += 1
        picked.append(problem)
    order = list(groups)
    return sorted(picked, key=lambda p: order.index(p.problem_subtype))


def candidates(user, chapter_middle, problem_subtype, purpose):
    """선생님이 보고 고를 보충(확인) 문제. 새 문제를 모두, 권하는 순서로 준다.
    최근에 틀린 문제와 본문이 비슷한 것이 먼저이고, 실수는 틀린 난이도로, 개념은 쉬운 것부터 권한다."""
    state = subtype_states(user).get((chapter_middle, problem_subtype))
    if state is None:
        return []
    last = (wrong_of(state['open']) or state['tries'])[-1]['problem']
    if purpose == 'check':
        wanted = ['중'] * CHECK_COUNT
    elif is_careless(state['open']):
        wanted = [last.difficulty] * CARELESS_COUNT
    else:
        wanted = ['하', '하', '중']
    used, ids = used_ids(user), []
    for difficulty in wanted:
        ids += similar_problem_ids(last.id, problem_subtype, [*used, *ids], 1, difficulty)
    ids += similar_problem_ids(last.id, problem_subtype, [*used, *ids], 50, '중')
    problems = Problem.objects.in_bulk(ids)
    return [problems[i] for i in ids]


@transaction.atomic
def create_homework(user, due_date, progress=None, extras=()):
    """progress: {chapter_major, chapter_middle, subtypes, count}
    extras: 선생님이 보고 고른 보충(확인) 문제 [{purpose, problem_ids}]
    낼 문제가 없으면 None, 고른 문제를 이미 냈으면 ValueError"""
    # 두 번 눌러도 같은 문제가 두 숙제에 들어가지 않게 한 학생의 숙제는 차례로 만든다.
    type(user).objects.select_for_update().get(pk=user.pk)
    chosen = [i for extra in extras for i in extra['problem_ids']]
    problems = Problem.objects.filter(is_quizable=True).exclude(id__in=used_ids(user)).in_bulk(chosen)
    if len(problems) != len(chosen):
        raise ValueError('이미 냈거나 낼 수 없는 문제')
    items = []
    if progress:
        items = [(p, 'progress') for p in pick_progress(
            user, progress['chapter_major'], progress['chapter_middle'],
            progress.get('subtypes'), progress['count'], chosen)]
    items += [(problems[i], extra['purpose']) for extra in extras for i in extra['problem_ids']]
    if not items:
        return None
    first = items[0][0]
    session = QuizSession.objects.create(
        user=user, chapter_major=first.chapter_major, chapter_middle=first.chapter_middle, chapter_minor='',
        problem_count=len(items), session_type='homework',
    )
    SessionProblem.objects.bulk_create(
        SessionProblem(session=session, problem=p, order_index=i, purpose=purpose)
        for i, (p, purpose) in enumerate(items, start=1)
    )
    return Homework.objects.create(session=session, due_date=due_date)


def report_data(report):
    """보고서에 넣을 숫자. 기간이 끝난 뒤의 기록은 넣지 않아 나중에 열어도 같다."""
    student, start, end = report.student, report.start_date, report.end_date
    tries = [t for t in first_tries(student, end) if t['day'] >= start]
    units = {}
    for t in tries:
        if t['purpose'] in EXTRA:
            continue
        unit = units.setdefault(t['problem'].chapter_middle, {
            'chapter_middle': t['problem'].chapter_middle, 'total': 0, 'correct': 0})
        unit['total'] += 1
        unit['correct'] += t['is_correct']

    month_goals = [g for g in student.unit_goals.all() if (g.due_date.year, g.due_date.month) == (end.year, end.month)]
    weak = []
    for s in subtype_states(student, end).values():
        extra = [t for t in s['tries'] if t['day'] >= start and t['purpose'] in EXTRA]
        if not extra and s['state'] not in EXTRA:
            continue
        usual = [t for t in s['tries'] if t['purpose'] not in EXTRA]
        weak.append({
            'chapter_middle':  s['chapter_middle'],
            'problem_subtype': s['problem_subtype'],
            'state':           s['state'],
            'total':           len(usual),
            'wrong':           len(wrong_of(usual)),
            'causes':          Counter(t['cause'] for t in wrong_of(usual) if t['cause']),
            'careless':        is_careless(s['tries']),   # 보고서에 한 줄로만 싣는다
            'mistakes':        mistakes(usual, 1),
            'extra_total':     len(extra),
            'extra_correct':   len(extra) - len(wrong_of(extra)),
        })
    # 이 기간에 내고 마감은 아직 남은 보충 문제. 종이에 풀 수 있게 뒷장에 싣는다.
    sheet = SessionProblem.objects.filter(
        session__homework__due_date__gt=end, session__created_at__date__range=(start, end),
        session__user=student, purpose__in=EXTRA,
    ).select_related('problem').order_by('session_id', 'order_index')
    homework = Homework.objects.filter(session__user=student, due_date__range=(start, end)).select_related('session')
    return {
        'units':       list(units.values()),
        'finished':    [g.chapter_middle for g in student.unit_goals.all() if g.finished_on and start <= g.finished_on <= end],
        'goal_month':  end.month,
        'goal_total':  len(month_goals),
        'goal_done':   sum(bool(g.finished_on and g.finished_on <= end) for g in month_goals),
        'homework_total': len(homework),
        'homework_done':  sum(bool(h.session.completed_at and _day(h.session.completed_at) <= end) for h in homework),
        'weak':        sorted(weak, key=lambda w: -w['wrong']),
        'sheet': [
            {
                'problem_subtype': sp.problem.problem_subtype, 'question_text': sp.problem.question_text,
                'question_with_options': sp.problem.question_with_options, **figure_fields(sp.problem),
            }
            for sp in sheet
        ],
    }
