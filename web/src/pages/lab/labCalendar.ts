/**
 * 금리 결정 회의 일정 (분석 자료 탭의 "경제 지표 일정" 실제 자료 보기).
 * worker/collectors/macro_calendar.csv 에서 확인 표시(verified = Y)가 있는 줄만 옮긴 것이다.
 * 서버에 이 일정표를 내려 주는 API 가 없어서 화면에 넣어 두었다. CSV 를 고치면 여기도 같이 고친다.
 * date 는 그 나라 날짜(YYYY-MM-DD)이고 날짜순이다.
 */
export interface MacroEvent {
  id: string
  market: 'US' | 'KR'
  date: string
  title: string
}

export const MACRO_SOURCE = '출처 미국 연준 · 한국은행 발표 일정'

export const MACRO_EVENTS: MacroEvent[] = [
  { id: 'bok_2026_01', market: 'KR', date: '2026-01-15', title: '한국은행 기준금리 결정' },
  { id: 'fomc_2026_01', market: 'US', date: '2026-01-28', title: 'FOMC 정책금리 결정' },
  { id: 'bok_2026_02', market: 'KR', date: '2026-02-26', title: '한국은행 기준금리 결정' },
  { id: 'fomc_2026_03', market: 'US', date: '2026-03-18', title: 'FOMC 정책금리 결정' },
  { id: 'bok_2026_04', market: 'KR', date: '2026-04-10', title: '한국은행 기준금리 결정' },
  { id: 'fomc_2026_04', market: 'US', date: '2026-04-29', title: 'FOMC 정책금리 결정' },
  { id: 'bok_2026_05', market: 'KR', date: '2026-05-28', title: '한국은행 기준금리 결정' },
  { id: 'fomc_2026_06', market: 'US', date: '2026-06-17', title: 'FOMC 정책금리 결정' },
  { id: 'bok_2026_07', market: 'KR', date: '2026-07-16', title: '한국은행 기준금리 결정' },
  { id: 'fomc_2026_07', market: 'US', date: '2026-07-29', title: 'FOMC 정책금리 결정' },
  { id: 'bok_2026_08', market: 'KR', date: '2026-08-27', title: '한국은행 기준금리 결정' },
  { id: 'fomc_2026_09', market: 'US', date: '2026-09-16', title: 'FOMC 정책금리 결정' },
  { id: 'bok_2026_10', market: 'KR', date: '2026-10-22', title: '한국은행 기준금리 결정' },
  { id: 'fomc_2026_10', market: 'US', date: '2026-10-28', title: 'FOMC 정책금리 결정' },
  { id: 'bok_2026_11', market: 'KR', date: '2026-11-26', title: '한국은행 기준금리 결정' },
  { id: 'fomc_2026_12', market: 'US', date: '2026-12-09', title: 'FOMC 정책금리 결정' },
]
