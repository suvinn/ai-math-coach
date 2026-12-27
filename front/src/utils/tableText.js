// 📄 src/utils/tableText.js
// 표가 있는 문제는 원본 데이터에 표가 HTML 코드로 들어 있다.
// 코드가 그대로 보이지 않게 "추의 무게(g) | 0 | 10" 같은 줄글로 바꾼다.
// (app/quiz/problem_text.py의 table_to_text와 같은 규칙)
const SUB_TABLE = /<div class="[^"]*sub-table[^"]*"[^>]*>[\s\S]*?<\/table>/g
const TAG = /<\/?(?:div|table|thead|tbody|tr|th|td|span)(?:\s[^>]*)?>/g

export function tableToText(text) {
  if (!text || !/<t[dh][\s>]/.test(text)) return text
  return text
    .replace(SUB_TABLE, (cell) => cell.replace(TAG, ' '))
    .replace(/<\/tr>/g, '\n')
    .replace(/<\/t[dh]>\s*<t[dh](?:\s[^>]*)?>/g, ' | ')
    .replace(TAG, '')
    .replace(/[^\S\n]+/g, ' ')
    .replace(/\s*\n\s*/g, '\n')
    .trim()
}
