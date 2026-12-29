// 숙제와 진도 목표에 쓰는 계산
import { isoDay } from './date'

export const MAX_COUNT = 50           // 한 숙제의 진도 문제 수. 서버의 MAX_PROGRESS와 같다
export const MISSED_COUNT = 2   // 시험에서 틀린 유형에 내는 보충 문제 수(하 1, 중 1). app/quiz/teaching.py의 SUPPORT_LEVELS와 개수가 같다
export const HOMEWORKS_PER_WEEK = 2   // 수업이 주 2회라 숙제도 주 2번 낸다

export const LEVELS = ['하', '중', '상']

/** 난이도를 고르면 섞는 비율(%). 매쓰플랫과 같은 회사의 3단계 비율을 따랐다 */
export const DEFAULT_RATIOS = {
  하: { 하: 50, 중: 40, 상: 10 },
  중: { 하: 30, 중: 50, 상: 20 },
  상: { 하: 10, 중: 40, 상: 50 },
}
export const ratioSum = (ratio) => LEVELS.reduce((sum, d) => sum + ratio[d], 0)

const RATIO_KEY = 'mathcoach.ratios'

/** 선생님이 이 기기에서 바꿔 둔 비율. 없거나 잘못된 것은 기본 비율을 쓴다 */
export function loadRatios() {
  let saved = {}
  try {
    saved = JSON.parse(localStorage.getItem(RATIO_KEY)) || {}
  } catch { /* 저장된 것이 없는 것과 같다 */ }
  return Object.fromEntries(LEVELS.map((level) => {
    const ratio = saved[level]
    const good = ratio && LEVELS.every((d) => Number.isInteger(ratio[d]) && ratio[d] >= 0) && ratioSum(ratio) === 100
    return [level, { ...(good ? ratio : DEFAULT_RATIOS[level]) }]
  }))
}

export function saveRatios(ratios) {
  try {
    localStorage.setItem(RATIO_KEY, JSON.stringify(ratios))
  } catch { /* 저장하지 못해도 이번 숙제에는 쓸 수 있다 */ }
}

/** 아직 한 문제도 내지 않은 유형 */
export const newSubtypes = (unit) => unit.subtypes.filter((s) => !s.given)

/** 지금 맞춰 나갈 목표: 아직 마치지 않았고 안 낸 유형이 남은 것 중 날짜가 가장 이른 것.
 *  남은 날에 내는 숙제 수로 나누어 숙제마다 유형을 몇 개씩 내면 되는지 센다. */
export function currentGoal(goals, units) {
  const [goal] = goals.filter((g) => !g.finished_on).sort((a, b) => a.due_date.localeCompare(b.due_date))
    .map((g) => ({ ...g, unit: units.find((u) => u.chapter_major === g.chapter_major && u.chapter_middle === g.chapter_middle) }))
    .filter((g) => g.unit && newSubtypes(g.unit).length)
  if (!goal) return null
  const days = Math.round((new Date(goal.due_date) - new Date(isoDay())) / 86400000)
  const homeworks = Math.max(1, Math.ceil((days * HOMEWORKS_PER_WEEK) / 7))
  return { ...goal, late: days < 0, homeworks, perHomework: Math.ceil(newSubtypes(goal.unit).length / homeworks) }
}

/** 새 숙제 알림의 결과. 알림을 보냈어도 학생이 봤는지는 알 수 없다 */
export const NOTICE = {
  sent:   '숙제 알림을 보냈어요.',
  failed: '숙제 알림을 보내지 못했어요. 카톡으로 알려 주세요.',
  off:    '학생이 숙제 알림을 켜지 않았어요. 카톡으로 알려 주세요.',
}

/** 틀린 문제를 다시 푼 결과 */
export const RETRY_LABEL = { wrong: '아직 틀림', none: '안 풀어 봄', solved: '다시 맞힘' }
export const retryState = (p) => (p.retry ? (p.retry.solved ? 'solved' : 'wrong') : 'none')

/** 제출한 숙제의 유형을 선생님이 할 일로 나눈 것. 위에 있는 것부터 본다 */
export const TYPE_GROUPS = [
  { key: 'wrong',  title: '수업에서 같이 볼 유형',   hint: '다시 풀어도 틀렸어요. 혼자 해결하지 못한 유형이에요.' },
  { key: 'none',   title: '다시 풀게 할 유형',       hint: '설명하기 전에 오답 노트에서 먼저 다시 풀게 해 주세요.' },
  { key: 'solved', title: '새 문제로 확인할 유형',   hint: '같은 문제를 맞힌 거라 답을 외웠을 수도 있어요.' },
  { key: 'done',   title: '보충까지 끝난 유형',      hint: '틀린 뒤에 새 문제로 보충해서 맞혔어요.' },
]

/** 숙제의 문제를 유형으로 묶는다. group은 TYPE_GROUPS의 key이고, 틀린 문제가 없으면 'right'.
 *  틀린 문제가 여럿이면 가장 급한 것을 따르고, 많이 틀린 유형이 먼저 나온다. */
export function groupByType(homework) {
  return homework.subtypes.map((s) => {
    const problems = homework.problems.filter(
      (p) => p.chapter_middle === s.chapter_middle && p.problem_subtype === s.problem_subtype)
    const states = problems.filter((p) => p.is_correct === false).map(retryState)
    const group = !states.length ? 'right' : s.state === 'done' ? 'done' : ['wrong', 'none', 'solved'].find((g) => states.includes(g))
    return { ...s, key: `${s.chapter_middle}/${s.problem_subtype}`, problems, group }
  }).sort((a, b) => b.wrong - a.wrong)
}
