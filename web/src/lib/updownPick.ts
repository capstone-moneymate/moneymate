/** 홈 O/X 퀴즈에서 고른 답. up = O 오른다, down = X 내린다 */
export type UpDownPick = 'up' | 'down'

/**
 * 고른 답을 이 기기에 저장한다 (localStorage). 서버 API 가 없어서 기기에만 남는다.
 * 키는 종목과 퀴즈가 묻는 날짜로 만든다: 같은 날 같은 종목은 한 번만 고른다.
 */
const key = (ticker: string, date: string) => `mm:updown:${ticker}:${date}`

export const loadPick = (ticker: string, date: string): UpDownPick | null => {
  try {
    const v = localStorage.getItem(key(ticker, date))
    return v === 'up' || v === 'down' ? v : null
  } catch {
    return null // 사생활 보호 모드 등에서는 저장을 못 한다
  }
}

export const savePick = (ticker: string, date: string, value: UpDownPick): void => {
  try {
    localStorage.setItem(key(ticker, date), value)
  } catch {
    // 저장 못 해도 화면에서는 고른 상태로 보인다
  }
}
