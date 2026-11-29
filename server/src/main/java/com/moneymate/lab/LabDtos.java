package com.moneymate.lab;

import java.util.List;

/** 분석 자료 탭 API 응답. 모양은 web/src/types/lab.ts 와 같다. 날짜는 YYYY-MM-DD. */
public final class LabDtos {

    private LabDtos() {
    }

    /** 13F 의 한 종목. ticker 는 못 찾았으면 null. */
    public record Holding(String ticker, String issuerName, long shares) {
    }

    /**
     * GET /api/lab/13f. 큰손 한 곳의 가장 최근 분기 13F 일부.
     * 기록이 없으면 filerName·periodEnd·filedAt 은 null 이고 holdings 는 빈 목록이다.
     */
    public record Filing13f(String filerName, String periodEnd, String filedAt, List<Holding> holdings) {
    }
}
