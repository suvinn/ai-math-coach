# LangGraph 기반 AI 코칭 파이프라인.
# views.py의 QuizSessionRecommendationsView에서 coaching_graph.invoke()로 호출.
#
# 그래프 흐름:
#   analyze ──(all_correct?)──▶ harder ──▶ END
#            └──(has_wrong)──▶ feedback ──▶ rag ──▶ END
#
# invoke() 반환값(state)에서 views.py가 꺼내 쓰는 키:
#   all_correct, ai_feedback,
#   weak_subtypes_data  (오답 있을 때)
#   harder_problem_ids  (전부 맞았을 때)

import json
import re
from typing import TypedDict, List, Optional, Tuple
from openai import OpenAI
import chromadb
from django.conf import settings
from .models import Problem
from .problem_text import build_problem_text, table_to_text
from .usage import record
from langgraph.graph import StateGraph, END


class CoachingState(TypedDict):
    # ── 입력 (views.py가 채워줌) ──────────────
    session_id:     int
    chapter_middle: str
    session_type:   str
    solved_ids:     List[str]
    all_correct:    bool

    # wrong_problems: 오답 문제 목록
    # [{ problem_id, problem_subtype, problem_text, chapter_minor, total_in_subtype }]
    # total_in_subtype: 이 세션에서 푼 같은 유형 문제 수 (같은 유형이면 모두 같은 값)
    wrong_problems: List[dict]

    # ── 노드 간 중간값 ────────────────────────
    # [(subtype, wrong_count), ...]  — analyze_node가 채움
    top3: List[Tuple[str, int]]

    # ── 출력 (views.py가 읽어 DB 저장) ───────
    ai_feedback: Optional[str]

    # 오답 있을 때: 취약 유형별 추천 문제 데이터
    # [{
    #   rank, problem_subtype, wrong_count,
    #   s1_ids:  [str]  — 하 난이도, 최대 2개 (index 0 = s1용, index 1 = s2용)
    #   mid_ids: [str]  — 중 난이도, 최대 1개 (s1mid용)
    # }]
    weak_subtypes_data: List[dict]

    # 전부 맞았을 때: 더 어려운 문제 ID 목록
    # [{ problem_id, difficulty, reason }]
    harder_problem_ids: List[dict]


def _get_client():
    return OpenAI(api_key=settings.OPENAI_API_KEY, base_url=settings.OPENAI_BASE_URL)


def _get_collection():
    chroma_client = chromadb.PersistentClient(path=str(settings.CHROMA_DIR))
    return chroma_client.get_collection('problems')


def _backfill_ids(collection, query_embedding, problem_subtype,
                  chapter_minor, exclude_ids, limit, preferred_difficulty):
    """
    ChromaDB에서 유사 문제 ID를 limit개까지 단계적으로 채운다.
    1티어: subtype + preferred_difficulty
    2티어: subtype (난이도 무관)
    — subtype이 다른 문제로는 절대 채우지 않음 (보완 문제는 같은 유형이어야 하므로)
    """
    exclude = set(exclude_ids)

    def _query(where_filter, already):
        result = collection.query(
            query_embeddings=[query_embedding],
            n_results=20,
            where=where_filter,
        )
        return [pid for pid in result['ids'][0]
                if pid not in exclude and pid not in already]

    chosen = []
    tiers = [
        {'$and': [
            {'problem_subtype': {'$eq': problem_subtype}},
            {'difficulty':      {'$eq': preferred_difficulty}},
            {'is_quizable':     {'$eq': 'True'}},
        ]},
        {'$and': [
            {'problem_subtype': {'$eq': problem_subtype}},
            {'is_quizable':     {'$eq': 'True'}},
        ]},
    ]
    for tier in tiers:
        if len(chosen) >= limit:
            break
        chosen.extend(_query(tier, chosen)[:limit - len(chosen)])
    return chosen


def analyze_node(state: CoachingState) -> dict:
    """오답을 subtype별로 집계해 top3 산출. all_correct면 아무것도 안 함."""
    if state['all_correct']:
        return {}

    from collections import defaultdict

    subtype_stats = defaultdict(lambda: {'wrong': 0, 'total': 0})
    for wp in state['wrong_problems']:
        subtype = wp['problem_subtype']
        subtype_stats[subtype]['wrong'] += 1
        subtype_stats[subtype]['total'] = wp['total_in_subtype']

    # 오답률이 높은 순, 같으면 많이 틀린 순
    weak_list = sorted(
        subtype_stats.items(),
        key=lambda x: (x[1]['wrong'] / x[1]['total'], x[1]['wrong']),
        reverse=True,
    )
    top3 = [(subtype, stats['wrong']) for subtype, stats in weak_list[:3]]
    return {'top3': top3}


def _write(**kwargs):
    """학생에게 보일 글을 쓰는 모델을 부른다."""
    if settings.OPENAI_CHAT_EFFORT:
        kwargs['reasoning_effort'] = settings.OPENAI_CHAT_EFFORT
    response = _get_client().chat.completions.create(model=settings.OPENAI_CHAT_MODEL, **kwargs)
    record(response)
    return response


def feedback_node(state: CoachingState) -> dict:
    """취약 유형 Top3와, 그 유형에서 틀린 문제의 검수한 오답 이유·풀이로 LLM 피드백 생성."""
    lines = []
    for rank, (subtype, wrong_count) in enumerate(state['top3'], start=1):
        lines.append(f'{rank}. {subtype} ({wrong_count}개 틀림)')
        # 유형 이름만 주면 이름에서 짐작한 엉뚱한 방법을 알려 준다
        for wp in state['wrong_problems']:
            if wp['problem_subtype'] == subtype:
                lines.append(f"   - 고른 답이 틀린 이유: {wp['mistake'] or '모름'} / 올바른 풀이: {wp['explanation']}")
    subtype_text = '\n'.join(lines)

    response = _write(
        messages=[
            {
                'role': 'system',
                'content': (
                    '당신은 중학교 수학 학습 코치입니다. '
                    '학생의 취약 유형을 분석해서 따뜻하고 구체적인 피드백을 제공해주세요. '
                    '3문장 이내로 간결하게, "~해요"로 끝나는 말로 작성해주세요. '
                    '푸는 방법은 함께 주는 틀린 이유와 풀이에 나온 것만 쓰고, 유형 이름만 보고 짐작하지 마세요. '
                    '학생은 이 자료를 볼 수 없으니 자료 이야기는 하지 말고, 다음에 비슷한 문제를 풀 때 확인할 점을 알려주세요. '
                    '문제에 나온 수나 정답은 말하지 마세요. '
                    '$ 기호나 LaTeX는 쓰지 말고, 숫자가 꼭 필요하면 "2와 5 이외의 소인수"처럼 아라비아 숫자로 써주세요.'
                ),
            },
            {
                'role': 'user',
                'content': f'학생이 다음 유형에서 틀렸습니다:\n{subtype_text}',
            },
        ],
        max_completion_tokens=1000,  # 추론에 쓰는 토큰도 여기에 포함된다
    )
    return {'ai_feedback': response.choices[0].message.content}


def rag_node(state: CoachingState) -> dict:
    """
    취약 유형별로 보완 학습용 문제를 RAG로 추천.
    유형당 출력:
      s1_ids:  하 난이도 최대 2개 [s1용, s2용]
      mid_ids: 중 난이도 최대 1개 [s1mid용]
    views.py가 이 ID들로 Recommendation 레코드를 생성하고
    order_index를 s1(1) → mid(2) → s2(3) 순으로 저장한다.
    """
    client     = _get_client()
    collection = _get_collection()

    weak_subtypes_data = []

    for rank, (subtype, wrong_count) in enumerate(state['top3'], start=1):
        sample = next(
            (wp for wp in state['wrong_problems']
             if wp['problem_subtype'] == subtype),
            None,
        )
        if sample is None:
            continue

        # 오답 문제 텍스트로 임베딩 생성
        response = client.embeddings.create(
            model='text-embedding-3-small',
            input=[sample['problem_text']],
        )
        record(response)
        query_embedding = response.data[0].embedding

        chapter_minor = sample.get('chapter_minor', '')

        # 하 난이도 2개 (s1용 + s2용)
        s1_ids = _backfill_ids(
            collection, query_embedding, subtype, chapter_minor,
            exclude_ids=state['solved_ids'],
            limit=2,
            preferred_difficulty='하',
        )

        # 중 난이도 1개 (s1mid용) — 하 추천 문제도 제외
        mid_ids = _backfill_ids(
            collection, query_embedding, subtype, chapter_minor,
            exclude_ids=list(set(state['solved_ids']) | set(s1_ids)),
            limit=1,
            preferred_difficulty='중',
        )

        weak_subtypes_data.append({
            'rank':            rank,
            'problem_subtype': subtype,
            'wrong_count':     wrong_count,
            's1_ids':          s1_ids,   # [s1용, s2용]
            'mid_ids':         mid_ids,  # [s1mid용]
        })

    return {'weak_subtypes_data': weak_subtypes_data}


def harder_node(state: CoachingState) -> dict:
    """전부 맞았을 때 더 어려운 문제 3개 추천."""
    if state['session_type'] in ('normal', 'review_1'):
        next_difficulties = ['중', '상']
    else:
        next_difficulties = ['상']

    harder_problems = list(
        Problem.objects.filter(
            chapter_middle=state['chapter_middle'],
            difficulty__in=next_difficulties,
            is_quizable=True,
        ).exclude(id__in=state['solved_ids'])[:3]
    )

    harder_problem_ids = [
        {
            'problem_id': p.id,
            'difficulty': p.difficulty,
            'reason':     f'현재 수준보다 높은 난이도 도전 문제 (난이도: {p.difficulty})',
        }
        for p in harder_problems
    ]

    return {
        'ai_feedback':       '모든 문제를 맞혔어요! 더 어려운 문제에 도전해보세요.',
        'harder_problem_ids': harder_problem_ids,
    }


def route_after_analyze(state: CoachingState) -> str:
    return 'harder' if state['all_correct'] else 'feedback'


def build_coaching_graph():
    graph = StateGraph(CoachingState)

    graph.add_node('analyze',  analyze_node)
    graph.add_node('feedback', feedback_node)
    graph.add_node('rag',      rag_node)
    graph.add_node('harder',   harder_node)

    graph.set_entry_point('analyze')

    graph.add_conditional_edges(
        'analyze',
        route_after_analyze,
        {'feedback': 'feedback', 'harder': 'harder'},
    )
    graph.add_edge('feedback', 'rag')
    graph.add_edge('rag',      END)
    graph.add_edge('harder',   END)

    return graph.compile()

coaching_graph = build_coaching_graph()


# ── 챗봇 LangGraph ────────────────────────────────────────────────────
#
# 그래프 흐름:
#   validate ──(막음)──▶ blocked_response ──▶ END
#            └─(통과)──▶ llm_chat ──▶ check_answer ──▶ END
#
# llm_chat:     첫 질문에는 힌트, 두 번째 질문부터 풀이를 설명한다.
# check_answer: 정답을 미리 말했거나 수학이 틀렸으면 검수한 힌트나 해설로 바꾼다.

MAX_HISTORY_CHARS = 2000   # 누적 대화 합산 글자 수 상한
CIRCLED           = '①②③④⑤'


class ChatState(TypedDict):
    # ── 입력 ──────────────────────────────────────────────────────────
    problem_text:    str
    correct_answer:  str
    explanation:     str
    hint:            str   # 미리 검수한 힌트. 없으면 ''
    wrong_reason:    str   # 학생이 고른 보기의 오답 이유. 없으면 ''
    student_answer:  str   # 학생이 고른 답. 기록이 없으면 ''
    question:        str
    # 누적 대화 이력: [{"role": "user"|"ai", "text": "..."}]
    history:         List[dict]

    # ── 노드 간 중간값 ────────────────────────────────────────────────
    block_reason:    Optional[str]   # 'token_exceeded' | 'off_topic' | 'abuse' | None

    # ── 출력 ──────────────────────────────────────────────────────────
    answer:          Optional[str]
    fallback_reason: Optional[str]   # 답변을 검수한 문장으로 바꾼 이유. 바꾸지 않았으면 None


def build_chat_state(problem, student_answer: str, question: str, history: List[dict]) -> ChatState:
    """챗봇 입력. 앱과 평가(eval_chat)가 같은 입력을 쓰도록 여기서만 만든다."""
    return {
        'problem_text':    build_problem_text(problem),
        'correct_answer':  problem.answer,
        'explanation':     table_to_text(problem.explanation),
        'hint':            problem.hint,
        'wrong_reason':    problem.wrong_reasons.get(student_answer, ''),
        'student_answer':  student_answer,
        'question':        question,
        'history':         history,
        'block_reason':    None,
        'answer':          None,
        'fallback_reason': None,
    }


def is_hint_stage(state: ChatState) -> bool:
    """첫 질문에는 힌트만 준다. 두 번째 질문부터 풀이를 설명한다."""
    asked_before = any(m.get('role') == 'user' for m in state['history'])
    return bool(state['hint']) and not asked_before


def _plain_math(text: str) -> str:
    """같은 식이 다르게 적혀도 비교할 수 있게 맞춘다. 예: '$12 a^3b$'와 '$12a^{3}b$'"""
    text = re.sub(r'\$([^$]*)\$', lambda m: re.sub(r'\s|\\left(?![a-z])|\\right(?![a-z])|\\[,;!]', '', m.group(1)), text)
    text = re.sub(r'\\[dt]frac', r'\\frac', text)
    text = re.sub(r'\^(\d+|[a-zA-Z])', r'^{\1}', text)
    return re.sub(r'(\\[a-z]+)', r'\1 ', text)   # \times 뒤의 식을 명령어와 떼어 놓는다


def reveals_answer(text: str, correct_answer: str) -> bool:
    """답변이 정답 번호나 정답 값을 말했는지 본다. correct_answer 예: '② 37', '③ 7개', '① $a^{8}$'"""
    label, _, value = correct_answer.partition(' ')
    if label in text or re.search(rf'(?<!\d){CIRCLED.find(label) + 1}번이? ?(정답|맞)', text):
        return True
    with_unit = re.fullmatch(r'(\$[^$]+\$) \S+', value)   # '$2^{10}$ MB'는 단위 없이 말해도 정답이다
    value = _plain_math(with_unit.group(1) if with_unit else value).strip()
    text = _plain_math(text)
    if not value:
        return False
    if re.fullmatch(r'\d', value):
        # 한 자리 수는 풀이에도 흔히 나오므로 답으로 말한 경우만 본다:
        # '답은 7'이나 'x=7', 'a+b=7'처럼 구한 값으로 말한 것만 센다.
        solved = rf'(?<![A-Za-z\d^}}])[a-z](?:[+\-][a-z])*={value}(?![\d.+\-A-Za-z^\\])'
        return re.search(rf'답[은이]? ?{value}(?!\d)|{solved}', text) is not None
    # 2a가 -2a, 12a, 2a^2의 일부로 나온 것은 정답을 말한 것이 아니다.
    value = re.escape(value).replace(r'\ ', r'\s*')
    return re.search(rf'(?<![A-Za-z\d.\-]){value}(?![A-Za-z\d^])', text) is not None


def _count_history_chars(history: List[dict]) -> int:
    """누적 대화 이력의 총 글자 수 계산."""
    return sum(len(m.get('text', '')) for m in history)


def _ask_json(system: str, content: str, **options) -> dict:
    response = _get_client().chat.completions.create(
        model=settings.OPENAI_CHECK_MODEL,
        messages=[{'role': 'system', 'content': system}, {'role': 'user', 'content': content}],
        response_format={'type': 'json_object'},
        **options,
    )
    record(response)
    return json.loads(response.choices[0].message.content)


def validate_node(state: ChatState) -> dict:
    """대화 길이와 질문 내용을 확인한다. 막을 이유가 없으면 block_reason은 None."""
    if _count_history_chars(state['history']) > MAX_HISTORY_CHARS:
        return {'block_reason': 'token_exceeded'}

    try:
        result = _ask_json(
            '당신은 중학교 수학 학습 서비스의 안전 필터입니다. '
            '학생은 아래 문제를 풀고 나서 질문하고 있습니다. '
            '문제, 보기, 답, 풀이에 대한 말이면 짧거나 질문이 아니어도 통과시키세요. '
            '수나 계산이 나오는 말은 문제에 그대로 없는 계산이어도 통과시키세요. '
            '예: "(나)는 맞는 말 같은데요", "모르겠어요", "왜요?", "6 나누기 2는 3이잖아요" '
            '수학과 전혀 관계없는 말은 off_topic, 욕설이나 혐오는 abuse로 막으세요. '
            '{"block": true 또는 false, "reason": "off_topic" 또는 "abuse" 또는 null} 형식의 JSON으로만 답하세요.',
            f'[문제]\n{state["problem_text"]}\n\n[학생의 말]\n{state["question"]}',
        )
        if result.get('block'):
            return {'block_reason': result.get('reason') or 'off_topic'}
    except Exception:
        # 필터 호출이 실패하면 통과시킨다 (서비스 중단 방지)
        pass
    return {'block_reason': None}


def blocked_response_node(state: ChatState) -> dict:
    """차단 사유별 안내 메시지 반환."""
    reason = state['block_reason']
    if reason == 'token_exceeded':
        msg = (
            f'대화가 너무 길어졌어요. '
            f'새로운 대화를 시작하거나 질문을 간결하게 줄여주세요. '
            f'(최대 {MAX_HISTORY_CHARS}자)'
        )
    elif reason == 'abuse':
        msg = '적절하지 않은 표현이 포함되어 있어요. 다시 질문해주세요.'
    else:
        msg = '수학 문제 해설과 관련된 질문만 답변할 수 있어요.'
    return {'answer': msg}


def _reference(state: ChatState) -> str:
    """선생님이 검수한 자료. 값이 없는 항목은 넣지 않는다."""
    sections = [
        ('문제', state['problem_text']),
        ('정답', state['correct_answer']),
        ('해설', state['explanation']),
        ('힌트', state['hint']),
        ('학생이 고른 답', state['student_answer']),
        ('이 답을 고른 학생이 흔히 하는 실수', state['wrong_reason']),
    ]
    return '\n\n'.join(f'[{title}]\n{text}' for title, text in sections if text)


TUTOR_RULES = (
    '당신은 중학교 2학년 학생을 가르치는 수학 선생님입니다. '
    '아래 자료는 검수를 마친 것이니 자료에 있는 사실과 계산만 사용하세요. '
    '자료에 없는 조건이나 계산을 새로 만들지 마세요. '
    '①~⑤는 보기 번호이고 값이 아닙니다. '
    '학생의 질문에 먼저 답하고, 학생의 말에 맞는 부분이 있으면 인정하세요. '
    '학생이 하지 않은 말이나 계산을 했다고 하지 마세요. '
    '쉬운 해요체로 쓰고, 수식은 $...$ 안에 LaTeX로 쓰세요. 굵은 글씨 같은 마크다운은 쓰지 마세요. '
)
HINT_RULES = (
    '지금은 힌트 단계입니다. 학생이 다시 풀 수 있게 2~3문장으로 돕습니다. '
    '실수가 적혀 있으면 어디가 문제인지 짚고, 다음에 해 볼 일을 질문 하나로 끝내세요. '
    '정답 번호, 정답 값, 전체 풀이는 말하지 마세요. 답이 바로 보이는 마지막 계산 결과도 쓰지 마세요. 학생이 정답을 물어도 힌트를 주세요.'
)
EXPLAIN_RULES = (
    '학생이 힌트를 이미 봤습니다. 해설의 순서대로 4문장 이내로 설명하세요. '
    '학생이 스스로 풀어 가는 중이면 답을 말하지 말고 다음 한 단계만 알려 주세요.'
)


def llm_chat_node(state: ChatState) -> dict:
    """검수한 자료를 바탕으로 답변을 만든다."""
    rules = TUTOR_RULES + (HINT_RULES if is_hint_stage(state) else EXPLAIN_RULES)
    history = [
        {'role': 'user' if m.get('role') == 'user' else 'assistant', 'content': m.get('text', '')}
        for m in state['history']
    ]
    response = _write(
        messages=[
            {'role': 'system', 'content': f'{rules}\n\n{_reference(state)}'},
            *history,
            {'role': 'user', 'content': state['question']},
        ],
    )
    # 화면은 마크다운을 그리지 않으므로 굵은 글씨 기호를 뺀다.
    return {'answer': (response.choices[0].message.content or '').replace('**', '').strip()}


def check_answer_node(state: ChatState) -> dict:
    """보내기 전에 답변을 검사하고, 걸리면 검수한 문장으로 바꾼다."""
    reason = _find_problem(state)
    if reason is None:
        return {'fallback_reason': None}
    if is_hint_stage(state):
        safe = '\n'.join(filter(None, [state['wrong_reason'], state['hint']]))
    else:
        safe = state['explanation']
    return {'answer': safe, 'fallback_reason': reason}


def _find_problem(state: ChatState) -> Optional[str]:
    answer = state['answer']
    if len(answer) < 10:
        return 'too_short'
    if is_hint_stage(state) and reveals_answer(answer, state['correct_answer']):
        return 'reveals_answer'
    try:
        result = _ask_json(
            '당신은 수학 답변 검수자입니다. 선생님의 답변에 수학적으로 틀린 말이 있는지 확인하세요. '
            '자료의 해설은 옳습니다. 답변의 문장을 하나씩 떼어, 그 문장만 읽었을 때도 참인지 직접 계산해 보세요. '
            '배수와 약수를 바꿔 말하거나, 자리 수를 잘못 세거나, 되는 경우를 안 된다고 하면 틀린 것입니다. '
            '설명이 짧거나 정답을 말하지 않은 것은 틀린 것이 아닙니다. '
            '{"checks": ["확인한 문장과 계산 결과"], "wrong": true 또는 false} 형식의 JSON으로만 답하세요.',
            f'{_reference(state)}\n\n[학생의 말]\n{state["question"]}\n\n[선생님의 답변]\n{answer}',
            reasoning_effort='low',
        )
        return 'wrong_math' if result.get('wrong') else None
    except Exception:
        # 검사하지 못한 답변은 보내지 않는다.
        return 'check_failed'


def route_after_validate(state: ChatState) -> str:
    return 'blocked_response' if state['block_reason'] else 'llm_chat'


def build_chat_graph():
    graph = StateGraph(ChatState)

    graph.add_node('validate',         validate_node)
    graph.add_node('blocked_response', blocked_response_node)
    graph.add_node('llm_chat',         llm_chat_node)
    graph.add_node('check_answer',     check_answer_node)

    graph.set_entry_point('validate')
    graph.add_conditional_edges(
        'validate',
        route_after_validate,
        {'blocked_response': 'blocked_response', 'llm_chat': 'llm_chat'},
    )
    graph.add_edge('llm_chat',         'check_answer')
    graph.add_edge('check_answer',     END)
    graph.add_edge('blocked_response', END)

    return graph.compile()


chat_graph = build_chat_graph()
