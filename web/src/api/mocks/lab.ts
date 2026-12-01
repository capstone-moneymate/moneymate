import type { Filing13f } from '@/types/lab'

/** 13F 실제 공시 보기의 목 데이터. 법인명·날짜·수량 모두 화면 확인용 예시이고 실제 공시 값이 아니다. API 연결 후 삭제한다 */
export const filing13fMock: Filing13f = {
  filerName: '목 데이터 운용사',
  periodEnd: '2026-09-30',
  filedAt: '2026-11-14',
  holdings: [
    { ticker: 'AAA', issuerName: 'EXAMPLE A INC', shares: 1200000 },
    { ticker: 'BBB', issuerName: 'EXAMPLE B CORP', shares: 850000 },
    { ticker: null, issuerName: 'EXAMPLE C CO', shares: 300000 },
  ],
}
