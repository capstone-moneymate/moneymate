package com.moneymate.lab;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import com.moneymate.lab.LabDtos.Filing13f;
import java.time.LocalDate;
import java.util.List;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/** LabService 테스트. DB(LabRepository)는 가짜로 바꾼다. */
class LabServiceTest {

    static final LocalDate PERIOD = LocalDate.of(2026, 9, 30);
    static final LocalDate FILED = LocalDate.of(2026, 11, 14);

    LabRepository repo;
    LabService service;

    static Filing13fRow row(String ticker, String issuer, long shares) {
        return new Filing13fRow("Berkshire Hathaway Inc", PERIOD, FILED, ticker, issuer, shares);
    }

    @BeforeEach
    void setUp() {
        repo = mock(LabRepository.class);
        service = new LabService(repo);
    }

    @Test
    void filingKeepsRepositoryOrderAndValues() {
        when(repo.findTopHoldings(LabService.FILER_KEY, LabService.TOP)).thenReturn(List.of(
                row("AAA", "AAA INC", 300L), row(null, "BBB CORP", 200L), row("CCC", "CCC CO", 100L)));

        Filing13f f = service.filing13f();

        assertThat(f.filerName()).isEqualTo("Berkshire Hathaway Inc");
        assertThat(f.periodEnd()).isEqualTo("2026-09-30");
        assertThat(f.filedAt()).isEqualTo("2026-11-14");
        // 저장소가 준 순서(주식 수 많은 순) 그대로, 숫자도 그대로
        assertThat(f.holdings()).extracting(h -> h.shares()).containsExactly(300L, 200L, 100L);
        assertThat(f.holdings().get(0).ticker()).isEqualTo("AAA");
        // 티커를 못 찾은 종목은 null 로 두고 이름만 내려 준다
        assertThat(f.holdings().get(1).ticker()).isNull();
        assertThat(f.holdings().get(1).issuerName()).isEqualTo("BBB CORP");
    }

    @Test
    void emptyWhenNoFiling() {
        when(repo.findTopHoldings(LabService.FILER_KEY, LabService.TOP)).thenReturn(List.of());

        Filing13f f = service.filing13f();

        assertThat(f.filerName()).isNull();
        assertThat(f.periodEnd()).isNull();
        assertThat(f.holdings()).isEmpty();
    }

    static final String USER = "11111111-1111-1111-1111-111111111111";

    static LabDtos.ProgressRequest request(String status, Integer right, Integer total) {
        return new LabDtos.ProgressRequest(java.util.UUID.fromString(USER), "a13f", status, right, total);
    }

    @Test
    void progressKeepsRepositoryOrderAndValues() {
        when(repo.findProgress(USER)).thenReturn(List.of(
                new LabProgressRow("a13f", "done", 2, 3), new LabProgressRow("aetf", "started", null, null)));

        LabDtos.Progress p = service.progress(USER);

        assertThat(p.items()).containsExactly(
                new LabDtos.ProgressItem("a13f", "done", 2, 3), new LabDtos.ProgressItem("aetf", "started", null, null));
        when(repo.findProgress(USER)).thenReturn(List.of());
        assertThat(service.progress(USER).items()).isEmpty();
    }

    @Test
    void saveDoneStoresScoreAndMakesUser() {
        service.saveProgress(USER, request("done", 2, 3));

        org.mockito.Mockito.verify(repo).ensureUser(USER);
        org.mockito.Mockito.verify(repo).upsertProgress(USER, "a13f", "done", 2, 3);
    }

    @Test
    void saveStartedDropsScore() {
        service.saveProgress(USER, request("started", 2, 3));

        org.mockito.Mockito.verify(repo).upsertProgress(USER, "a13f", "started", null, null);
    }

    @Test
    void saveDoneRejectsBadScore() {
        for (LabDtos.ProgressRequest bad : List.of(
                request("done", null, 3), request("done", 2, null), request("done", 4, 3), request("done", 0, 0))) {
            org.assertj.core.api.Assertions.assertThatThrownBy(() -> service.saveProgress(USER, bad))
                    .isInstanceOf(org.springframework.web.server.ResponseStatusException.class);
        }
        org.mockito.Mockito.verify(repo, org.mockito.Mockito.never())
                .upsertProgress(org.mockito.ArgumentMatchers.any(), org.mockito.ArgumentMatchers.any(),
                        org.mockito.ArgumentMatchers.any(), org.mockito.ArgumentMatchers.any(), org.mockito.ArgumentMatchers.any());
    }
}
