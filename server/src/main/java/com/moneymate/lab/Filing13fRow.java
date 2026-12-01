package com.moneymate.lab;

import java.time.LocalDate;

/**
 * holdings_13f 한 줄 (분석 자료 탭의 13F 실제 공시 보기용).
 *
 * @param filerName  holdings_13f.filer_name (실제 제출 법인명)
 * @param periodEnd  holdings_13f.period_end (분기 말)
 * @param filedAt    holdings_13f.filed_at (공시일)
 * @param ticker     holdings_13f.ticker (못 찾았으면 null)
 * @param issuerName holdings_13f.issuer_name
 * @param shares     holdings_13f.shares (보유 주식 수)
 */
public record Filing13fRow(
        String filerName,
        LocalDate periodEnd,
        LocalDate filedAt,
        String ticker,
        String issuerName,
        long shares) {
}
