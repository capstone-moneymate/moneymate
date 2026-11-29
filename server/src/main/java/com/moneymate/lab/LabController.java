package com.moneymate.lab;

import com.moneymate.lab.LabDtos.Filing13f;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/** 분석 자료 탭 API. 읽기 전용이다. */
@RestController
public class LabController {

    private final LabService service;

    public LabController(LabService service) {
        this.service = service;
    }

    /** 13F 실제 공시 보기: 큰손 한 곳의 가장 최근 분기, 보유 주식 수가 많은 종목 3개. */
    @GetMapping("/api/lab/13f")
    public Filing13f filing13f() {
        return service.filing13f();
    }
}
