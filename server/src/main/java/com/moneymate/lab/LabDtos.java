package com.moneymate.lab;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.PositiveOrZero;
import java.util.List;
import java.util.UUID;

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

    /** 자료 하나의 진행 기록. status 는 started 또는 done, right·total 은 done 일 때만 있다. */
    public record ProgressItem(String topicId, String status, Integer right, Integer total) {
    }

    /** GET /api/lab/progress. 기록이 없으면 items 는 빈 목록이다. */
    public record Progress(List<ProgressItem> items) {
    }

    /**
     * PUT /api/lab/progress. 자료와 문제는 화면에 들어 있는 고정 내용이라 서버는 채점하지 않고 결과만 받아 둔다.
     *
     * @param topicId 자료 id (영문 소문자·숫자 1~20자)
     * @param status  started 또는 done
     * @param right   done 일 때 맞힌 문제 수
     * @param total   done 일 때 푼 문제 수 (1 이상)
     */
    public record ProgressRequest(
            @NotNull UUID userId,
            @NotNull @Pattern(regexp = "[a-z0-9]{1,20}") String topicId,
            @NotNull @Pattern(regexp = "started|done") String status,
            @PositiveOrZero @Max(50) Integer right,
            @PositiveOrZero @Max(50) Integer total) {
    }
}
