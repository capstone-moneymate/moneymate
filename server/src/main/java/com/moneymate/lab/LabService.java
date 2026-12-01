package com.moneymate.lab;

import com.moneymate.lab.LabDtos.Filing13f;
import com.moneymate.lab.LabDtos.Holding;
import com.moneymate.lab.LabDtos.Progress;
import com.moneymate.lab.LabDtos.ProgressItem;
import com.moneymate.lab.LabDtos.ProgressRequest;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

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

    /** 그 사용자의 자료별 진행 기록. 저장소가 준 순서 그대로다. */
    public Progress progress(String userId) {
        List<ProgressItem> items = repository.findProgress(userId).stream()
                .map(r -> new ProgressItem(r.topicId(), r.status(), r.right(), r.total()))
                .toList();
        return new Progress(items);
    }

    /**
     * 자료 하나의 진행 기록을 남긴다. started 는 점수를 버리고, done 은 푼 문제 수(1 이상)와 맞힌 수(푼 수 이하)가 있어야 한다.
     * 모양이 틀리면 400. 이미 done 인 줄을 started 로 되돌리지 않는 것은 SQL 이 한다.
     */
    public void saveProgress(String userId, ProgressRequest request) {
        boolean done = "done".equals(request.status());
        Integer right = done ? request.right() : null;
        Integer total = done ? request.total() : null;
        if (done && (right == null || total == null || total < 1 || right > total)) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "맞힌 수와 푼 문제 수를 확인해 주세요.");
        }
        repository.ensureUser(userId);
        repository.upsertProgress(userId, request.topicId(), request.status(), right, total);
    }
}
