"""문제 본문 합치기.

question_text와 question_with_options는 데이터마다 담긴 내용이 다르다.
  - 문제 전체 + ①~⑤ 보기 (question_text를 그대로 포함)
  - 식, <보기>, 그림 설명만 (question_text에는 없는 내용)
  - 문제의 일부 (question_text에 이미 있는 내용)
question_text만 쓰면 "다음 부등식의 해를 구하시오."처럼 식이 빠지므로,
챗봇·임베딩·추천 질의는 모두 build_problem_text()의 결과를 쓴다.
"""
import re


# 표가 있는 문제는 원본 데이터에 표가 HTML 코드로 들어 있다.
# (front/src/utils/tableText.js와 같은 규칙)
_SUB_TABLE = re.compile(r'<div class="[^"]*sub-table[^"]*"[^>]*>[\s\S]*?</table>')
_TAG = re.compile(r'</?(?:div|table|thead|tbody|tr|th|td|span)(?:\s[^>]*)?>')


def table_to_text(text):
    """HTML 표를 "추의 무게(g) | 0 | 10" 같은 줄글로 바꾼다. 표가 없으면 그대로 둔다."""
    if not re.search(r'<t[dh][\s>]', text):
        return text
    text = _SUB_TABLE.sub(lambda m: _TAG.sub(' ', m.group()), text)
    text = text.replace('</tr>', '\n')
    text = re.sub(r'</t[dh]>\s*<t[dh](?:\s[^>]*)?>', ' | ', text)
    text = _TAG.sub('', text)
    text = re.sub(r'[^\S\n]+', ' ', text)
    return re.sub(r'\s*\n\s*', '\n', text).strip()


def _without_spaces(text):
    return re.sub(r'\s+', '', text)


def build_problem_text(problem):
    """question_text와 question_with_options를 겹치지 않게 합친 본문을 돌려준다."""
    question = (problem.question_text or '').strip()
    detail   = table_to_text(problem.question_with_options or '').strip()

    # 같은 문장도 띄어쓰기가 다를 수 있어 공백을 빼고 포함 여부를 본다.
    question_key = _without_spaces(question)
    detail_key   = _without_spaces(detail)

    if question_key in detail_key:
        return detail
    if detail_key in question_key:
        return question
    return f'{question}\n{detail}'
