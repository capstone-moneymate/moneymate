/** 분석 자료 탭 API 응답 타입. 서버 com.moneymate.lab.LabDtos 와 같은 모양이다 */

/** 13F 의 한 종목 ← holdings_13f */
export interface Holding13f {
  /** 미국 티커. 못 찾았으면 null */
  ticker: string | null
  issuerName: string | null
  /** 보유 주식 수 */
  shares: number
}

/**
 * GET /api/lab/13f: 큰손 한 곳의 가장 최근 분기 13F 에서 보유 주식 수가 많은 종목 3개.
 * 기록이 없으면 filerName·periodEnd·filedAt 은 null, holdings 는 빈 배열
 */
export interface Filing13f {
  /** 13F 제출 법인명 */
  filerName: string | null
  /** 분기 말 (YYYY-MM-DD) */
  periodEnd: string | null
  /** 공시일 (YYYY-MM-DD) */
  filedAt: string | null
  holdings: Holding13f[]
}
