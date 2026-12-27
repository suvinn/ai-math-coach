// '1. 유리수와 순환소수' → '유리수와 순환소수'
export function chapterName(name) {
  return (name || '').replace(/^\d+\.\s*/, '')
}
