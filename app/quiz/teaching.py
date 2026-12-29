"""선생님이 숙제를 낼 때 쓰는 계산: 어느 유형을 보충할지, 어떤 문제를 낼지, 보고서에 무엇을 쓸지.

처음 보는 문제를 하나라도 틀리면 수업에서 풀이하고, 그 유형을 새 문제 2개(하, 중)로 보충한다. 또 틀리면 다시 보충한다.
다 맞힌 뒤에는 선생님이 적은 틀린 이유에 따라 길이 다르다.
    실수(계산, 잘못 읽음)       → 끝
    개념을 모름, 아직 확인 안 함 → 5일 뒤 새 문제 2개로 확인 → 다 맞히면 끝
종이 시험에서 틀린 유형도 같은 보충으로 낸다. 시험의 틀린 이유는 앱에 없어서 개념을 모른 것으로 본다.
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
SUPPORT_LEVELS  = ['하', '중']           # 틀린 유형에 내는 보충 문제. front/src/utils/homework.js의 MISSED_COUNT와 개수가 같다
CHECK_COUNT     = 2
CHECK_WAIT_DAYS = 5   # 보충한 직후가 아니라 다음 주 숙제에서 확인한다
EXTRA           = ('support', 'check')

LEVELS          = ['하', '중', '상']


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
            if purpose in EXTRA:
                s['state'] = 'support' if wrong else 'done' if purpose == 'check' or careless else 'check'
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


def waiting_extras(user):
    """보충이나 확인 문제를 숙제로 냈고 아직 제출하지 않은 유형. {(중단원, 유형)}"""
    return set(SessionProblem.objects.filter(
        session__user=user, session__homework__isnull=False, session__status='in_progress', purpose__in=EXTRA,
    ).values_list('problem__chapter_middle', 'problem__problem_subtype'))


def suggestions(user):
    """다음 숙제에 넣을 보충과 확인 후보. 이미 숙제로 나간 유형은 뺀다."""
    waiting = waiting_extras(user)
    used, today, rows = used_ids(user), timezone.localdate(), []
    for key, s in subtype_states(user).items():
        if s['state'] not in EXTRA or key in waiting:
            continue
        left = Problem.objects.filter(
            chapter_middle=key[0], problem_subtype=key[1], is_quizable=True).exclude(id__in=used).count()
        if s['state'] == 'check':
            count, ready_on = CHECK_COUNT, s['since'] + timedelta(days=CHECK_WAIT_DAYS)
        else:
            count, ready_on = len(SUPPORT_LEVELS), today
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


def retries(session):
    """숙제에서 틀린 문제마다 그 뒤에 다시 푼 기록. {문제 번호: {count, solved, day}}, 다시 풀지 않은 문제는 없다.
    solved는 오답 노트처럼 마지막에 맞혔는지이다. 맞혔으면 count와 day는 맞힌 때까지만 세서, 맞힌 뒤에 더 푼 것은 넣지 않는다."""
    wrong = dict(session.results.filter(is_correct=False).values_list('problem_id', 'id'))
    tries = {}
    for r in SessionResult.objects.filter(
            session__user=session.user_id, problem_id__in=wrong).select_related('session').order_by('id'):
        if r.id > wrong[r.problem_id]:
            tries.setdefault(r.problem_id, []).append(r)
    rows = {}
    for problem_id, results in tries.items():
        count, solved = len(results), results[-1].is_correct
        while solved and count > 1 and results[count - 2].is_correct:
            count -= 1
        last = results[count - 1].session
        rows[problem_id] = {'count': count, 'solved': solved, 'day': _day(last.completed_at or last.created_at)}
    return rows


def unsolved(user):
    """숙제(세션)마다 틀린 문제 중 아직 다시 맞히지 못한 문제 수. 오답 노트처럼 마지막에 푼 결과로 본다."""
    rows = list(SessionResult.objects.filter(session__user=user).order_by('id').values_list(
        'session_id', 'problem_id', 'is_correct'))
    latest = {problem_id: is_correct for _, problem_id, is_correct in rows}
    return Counter(session_id for session_id, problem_id, is_correct in rows if not is_correct and not latest[problem_id])


def homework_subtypes(user, problems):
    """숙제에 나온 유형마다 지금까지의 기록. given은 보충(확인) 문제를 이미 숙제로 냈는지"""
    states, waiting = subtype_states(user), waiting_extras(user)
    rows = []
    for key in dict.fromkeys((p.chapter_middle, p.problem_subtype) for p in problems):
        state = states.get(key, {'state': 'ok', 'tries': []})
        rows.append({
            'chapter_middle': key[0], 'problem_subtype': key[1], 'state': state['state'], 'given': key in waiting,
            'total': len(state['tries']), 'wrong': len(wrong_of(state['tries'])),
        })
    return rows


def readiness(state):
    """유형 하나가 얼마나 어려운 문제를 풀 준비가 됐는지. 클수록 어려운 문제를 준다.
    마지막에 푼 새 문제를 맞혔으면 그보다 한 단계 위, 틀렸으면 한 단계 아래, 실수로 틀렸으면 그대로. 처음 내는 유형은 0"""
    if not state:
        return 0
    last = state['tries'][-1]
    level = LEVELS.index(last['problem'].difficulty)
    if last['is_correct']:
        return level + 1
    return level if last['cause'] in CARELESS else level - 1


def split_ratio(count, ratio):
    """문제 수를 비율(합 100)대로 나눈다. 나누어떨어지지 않으면 나머지가 큰 난이도부터, 같으면 쉬운 난이도부터 더 준다."""
    parts = {d: count * ratio[d] // 100 for d in LEVELS}
    rest = sorted(LEVELS, key=lambda d: -(count * ratio[d] % 100))[:count - sum(parts.values())]
    return {d: n + (d in rest) for d, n in parts.items()}


def pick_subtypes(user, unit, states, exclude):
    """소단원 하나에서 문제를 낼 유형을 고른다. 단원에 놓인 순서대로 돌려주고, 여러 번 낼 유형은 여러 번 들어 있다.
    안 푼 유형을 단원 순서대로 먼저, 다 풀었으면 많이 틀린 유형부터, 그다음은 진도로 덜 낸 유형부터 고른다.
    한 유형을 두 번 내는 것은 고른 유형을 한 바퀴 돈 뒤이다. 보충으로 낸 문제는 덜 낸 유형을 셀 때 빼서 진도에서 밀리지 않게 한다.
    선생님이 시험에서 틀렸다고 표시한 유형(missed)은 먼저 2문제씩 잡고, 남은 문제 수를 다른 유형에 나눈다."""
    solved, used = solved_ids(user), used_ids(user)
    extra = set(SessionProblem.objects.filter(
        session__user=user, purpose__in=EXTRA).values_list('problem_id', flat=True))
    problems = {}
    for p in Problem.objects.filter(
            chapter_major=unit['chapter_major'], chapter_middle=unit['chapter_middle'],
            problem_subtype__in=unit['subtypes'], is_quizable=True).order_by('id'):
        problems.setdefault(p.problem_subtype, []).append(p)
    groups, missed = [], unit.get('missed', ())
    for name, rows in problems.items():
        state, mine = states.get((unit['chapter_middle'], name)), {p.id for p in rows} & used
        if not mine:
            reason = 'new'
        elif mine - solved:
            reason = 'waiting'   # 아직 제출하지 않은 숙제에 있다
        else:
            reason = 'wrong' if state and state['state'] == 'support' else 'solved'
        if name in missed:
            reason = 'missed'
        groups.append({
            'reason': reason,
            'rank':   {'new': 0, 'wrong': 1}.get(reason, 2),
            'wrong':  len(wrong_of(state['open'])) if reason == 'wrong' else 0,
            'given':  len(mine - extra),
            'level':  readiness(state),
            'left':   [p for p in rows if p.id not in used and p.id not in exclude],
            'times':  0,
            'picked': [],
        })
    count = unit['count']
    for g in groups:
        if g['reason'] == 'missed':
            g['times'] = min(len(SUPPORT_LEVELS), len(g['left']), count)
            count -= g['times']
    for _ in range(count):
        ready = [g for g in groups if g['reason'] != 'missed' and len(g['left']) > g['times']]
        if not ready:
            break
        min(ready, key=lambda g: (g['times'], g['rank'], -g['wrong'], g['given']))['times'] += 1
    return [g for g in groups for _ in range(g['times'])]


def pick_progress(user, units, ratio, exclude=()):
    """선생님이 내기 전에 읽어 볼 진도 문제를 뽑는다. 새 문제가 모자라면 있는 만큼만 준다.
    units: [{chapter_major, chapter_middle, subtypes, count, missed}], ratio: 난이도별 비율 {하, 중, 상}, 합 100
    돌려주는 것: [(문제, 뽑힌 이유)], 내려고 한 난이도별 문제 수
    시험에서 틀린 유형(missed)은 하와 중을 1문제씩 내고, 비율은 나머지 문제 전체에 맞춘다. 준비된 유형에 어려운 문제를 주고, 준비된 정도가 같으면 단원 뒤쪽 유형에 준다."""
    states, slots = subtype_states(user), []
    for unit in units:
        chosen = pick_subtypes(user, unit, states, exclude)
        slots += [{'group': g, 'ready': (g['level'], (i + 0.5) / len(chosen))} for i, g in enumerate(chosen)]
    wanted = split_ratio(sum(s['group']['reason'] != 'missed' for s in slots), ratio)

    def give(slot, problem):
        slot['group']['left'].remove(problem)
        slot['group']['picked'].append(problem)
        slot['filled'] = True

    def nearest(slot, level):
        return min(slot['group']['left'], key=lambda p: abs(LEVELS.index(p.difficulty) - level))

    planned = Counter(wanted)
    for slot in slots:
        if slot['group']['reason'] == 'missed':
            level = SUPPORT_LEVELS[len(slot['group']['picked'])]
            planned[level] += 1
            give(slot, nearest(slot, LEVELS.index(level)))

    order, missing = sorted(slots, key=lambda s: s['ready']), []
    for level, line in (('상', order[::-1]), ('하', order), ('중', order)):
        need = wanted[level]
        for slot in line:
            found = next((p for p in slot['group']['left'] if p.difficulty == level), None)
            if need and found and 'filled' not in slot:
                give(slot, found)
                need -= 1
        missing += [LEVELS.index(level)] * need
    # 그 난이도의 새 문제가 모자란 자리는 가장 가까운 난이도로 채운다.
    missing.sort(reverse=True)
    for slot in order:
        if 'filled' not in slot:
            give(slot, nearest(slot, missing.pop()))
    for slot in slots:   # 한 유형 안에서는 쉬운 문제부터 놓는다
        slot['group']['picked'].sort(key=lambda p: (LEVELS.index(p.difficulty), p.id))
    return [(s['group']['picked'].pop(0), s['group']['reason']) for s in slots], dict(planned)


def new_problems(user, chapter_middle, problem_subtype):
    """한 유형에서 아직 내지 않은 문제. 뽑힌 진도 문제를 다른 것으로 바꿀 때 쓴다."""
    return list(Problem.objects.filter(
        chapter_middle=chapter_middle, problem_subtype=problem_subtype, is_quizable=True,
    ).exclude(id__in=used_ids(user)).order_by('id'))


def candidates(user, chapter_middle, problem_subtype, purpose):
    """선생님이 보고 고를 보충(확인) 문제. 새 문제를 모두, 권하는 순서로 준다.
    최근에 틀린 문제와 본문이 비슷한 것이 먼저이고, 보충은 하와 중을 하나씩, 확인은 중을 권한다."""
    state = subtype_states(user).get((chapter_middle, problem_subtype))
    if state is None:
        return []
    last = (wrong_of(state['open']) or state['tries'])[-1]['problem']
    wanted = ['중'] * CHECK_COUNT if purpose == 'check' else SUPPORT_LEVELS
    used, ids = used_ids(user), []
    for difficulty in wanted:
        ids += similar_problem_ids(last.id, problem_subtype, [*used, *ids], 1, difficulty)
    ids += similar_problem_ids(last.id, problem_subtype, [*used, *ids], 50, '중')
    problems = Problem.objects.in_bulk(ids)
    return [problems[i] for i in ids]


@transaction.atomic
def create_homework(user, due_date, progress=(), extras=()):
    """선생님이 읽어 보고 정한 문제를 그대로 낸다.
    progress: 진도 문제 번호. extras: 보충(확인) 문제 [{purpose, problem_ids}]
    낼 문제가 없으면 None, 고른 문제를 이미 냈으면 ValueError"""
    # 두 번 눌러도 같은 문제가 두 숙제에 들어가지 않게 한 학생의 숙제는 차례로 만든다.
    type(user).objects.select_for_update().get(pk=user.pk)
    chosen = [(i, 'progress') for i in progress] + [(i, extra['purpose']) for extra in extras for i in extra['problem_ids']]
    problems = Problem.objects.filter(is_quizable=True).exclude(id__in=used_ids(user)).in_bulk([i for i, _ in chosen])
    if len(problems) != len(chosen):
        raise ValueError('이미 냈거나 낼 수 없는 문제')
    if not chosen:
        return None
    first = problems[chosen[0][0]]
    session = QuizSession.objects.create(
        user=user, chapter_major=first.chapter_major, chapter_middle=first.chapter_middle, chapter_minor='',
        problem_count=len(chosen), session_type='homework',
    )
    SessionProblem.objects.bulk_create(
        SessionProblem(session=session, problem=problems[problem_id], order_index=i, purpose=purpose)
        for i, (problem_id, purpose) in enumerate(chosen, start=1)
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
