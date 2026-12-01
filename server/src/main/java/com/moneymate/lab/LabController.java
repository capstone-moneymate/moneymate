package com.moneymate.lab;

import com.moneymate.auth.AuthController;
import com.moneymate.auth.UserGuard;
import com.moneymate.lab.LabDtos.Filing13f;
import com.moneymate.lab.LabDtos.Progress;
import com.moneymate.lab.LabDtos.ProgressRequest;
import jakarta.validation.Valid;
import java.util.UUID;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.bind.annotation.SessionAttribute;

/** 분석 자료 탭 API. 실제 공시 보기(읽기)와 자료별 진행 기록(읽기·쓰기). */
@RestController
public class LabController {

    private final LabService service;
    private final UserGuard guard;

    public LabController(LabService service, UserGuard guard) {
        this.service = service;
        this.guard = guard;
    }

    /** 13F 실제 공시 보기: 큰손 한 곳의 가장 최근 분기, 보유 주식 수가 많은 종목 3개. */
    @GetMapping("/api/lab/13f")
    public Filing13f filing13f() {
        return service.filing13f();
    }

    /** 자료별 진행 기록 (시작함 / 다 풀었음). 기록이 없으면 빈 목록. */
    @GetMapping("/api/lab/progress")
    public Progress progress(@RequestParam UUID userId,
                             @SessionAttribute(name = AuthController.SESSION_USER_ID, required = false) String sessionUserId) {
        return service.progress(guard.check(userId, sessionUserId));
    }

    /** 자료 하나의 진행 기록을 남긴다. 모양이 틀리면 400, 남의 계정 UUID 면 401. */
    @PutMapping("/api/lab/progress")
    public void saveProgress(@Valid @RequestBody ProgressRequest request,
                             @SessionAttribute(name = AuthController.SESSION_USER_ID, required = false) String sessionUserId) {
        service.saveProgress(guard.check(request.userId(), sessionUserId), request);
    }
}
