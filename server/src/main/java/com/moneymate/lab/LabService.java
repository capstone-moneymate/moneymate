package com.moneymate.lab;

import com.moneymate.lab.LabDtos.Filing13f;
import com.moneymate.lab.LabDtos.Holding;
import java.util.List;
import org.springframework.stereotype.Service;

/**
 * 분석 자료 탭이 "실제 공시는 이렇게 생겼어요"를 보여 줄 때 쓰는 값.
 * 숫자는 DB 값을 그대로 내려 준다 (계산하지 않는다).
 */
@Service
public class LabService {

    /** 보여 줄 큰손 (holdings_13f.filer_key). 13F 를 가장 많이 들어 본 곳으로 고정한다 */
    static final String FILER_KEY = "buffett";
    /** 화면에 보여 줄 종목 수 */
    static final int TOP = 3;

    private final LabRepository repository;

    public LabService(LabRepository repository) {
        this.repository = repository;
    }

    /** 가장 최근 분기 13F 에서 보유 주식 수가 많은 순서로 TOP 건. 저장소가 준 순서 그대로다. */
    public Filing13f filing13f() {
        List<Filing13fRow> rows = repository.findTopHoldings(FILER_KEY, TOP);
        if (rows.isEmpty()) {
            return new Filing13f(null, null, null, List.of());
        }
        Filing13fRow first = rows.get(0);
        List<Holding> holdings = rows.stream()
                .map(r -> new Holding(r.ticker(), r.issuerName(), r.shares()))
                .toList();
        return new Filing13f(first.filerName(), first.periodEnd().toString(), first.filedAt().toString(), holdings);
    }
}
