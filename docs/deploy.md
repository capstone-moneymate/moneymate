> 초안 (Claude 작성, 2026-11-20). 담당자 C가 읽고 고쳐서 확정한다.

# 배포 (AWS EC2 + Docker Compose)

**한 줄 설명**: EC2 한 대에서 `docker-compose.yml` + `docker-compose.prod.yml` 로 db·judge·server·web·scheduler 5개 컨테이너를 띄운다.

**구성**

| 컨테이너 | 하는 일 | 밖에 열림 |
| --- | --- | --- |
| web (nginx) | web 빌드(dist)를 보내고 `/api` 를 server:8080 으로 넘긴다 (web/nginx.conf) | 80 |
| server (Spring) | API. `DB_HOST=db`, `JUDGE_API_URL=http://judge:8000` | X |
| judge (FastAPI) | 판단 채점. 인증이 없어서 절대 밖에 열지 않는다 | X |
| db (PostgreSQL 16) | 데이터. 첫 실행 때 db/migrations 자동 적용 | X |
| scheduler (worker) | `run_daily.py --schedule`, 매일 08:00 KST + 평일 15:40(16:10·17:10 재시도) 그날 국내 가격 | X |

**현재 환경**: AWS 무료 플랜(크레딧, 리전은 시드니 ap-southeast-2로 고정), t3.small(2GB) + 스왑 2GB, Ubuntu 24.04, gp3 30GB. 보안 그룹은 22(관리자 IP만)·80. 예산 알림 월 $15.

**처음 배포**
1. EC2에 Docker 설치(`curl -fsSL https://get.docker.com | sudo sh`), 스왑 2GB, `timedatectl set-timezone Asia/Seoul`
2. `git clone -b develop https://github.com/capstone-moneymate/moneymate.git`, `.env` 는 scp 로 복사 (git 에 없음)
3. `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`
4. 데이터 옮기기: 로컬 `pg_dump -Fc` → EC2 db 컨테이너에서 `pg_restore --clean --if-exists --no-owner`

**코드 업데이트**: EC2에서 `git pull` 후 3번 명령을 다시 실행한다.

**스키마가 바뀐 배포 (마이그레이션이 있을 때)**: db 컨테이너는 첫 실행 때만 db/migrations 를 자동 적용한다. 이미 띄운 운영 DB에는 직접 적용해야 한다.
- 순서: ① 운영 DB에 마이그레이션 적용 → ② 코드 배포(`git pull` + 3번 명령) → ③ 필요한 채우기 실행.
- 013(개념 퀴즈 문제 은행): ① `docker compose exec -T db psql -U moneymate -d moneymate < db/migrations/013_quiz_bank.sql` ② 코드 배포 ③ `docker compose exec scheduler python -m tutor.bank fill --dry-run` 으로 개수와 예상 비용을 본 뒤 `--dry-run` 을 빼고 실행. ②가 ①보다 먼저면 튜터 답 기록(`concept_answers.bank_quiz_id`)이 실패한다. ①은 표와 칸을 더하기만 해서 예전 코드에는 영향이 없으므로 먼저 해도 안전하다.
- 014(분석 자료 탭 진행 기록): ① `docker compose exec -T db psql -U moneymate -d moneymate < db/migrations/014_lab_progress.sql` ② 코드 배포. ②가 먼저면 분석 자료 탭의 기록 읽기·쓰기가 500 이 된다(화면은 기기 저장으로 계속 동작한다). 채울 것은 없다.
- 고스트 문구("개념 퀴즈는 풀 때마다 새 문제가 나와요")를 바꾸는 PR 은 013 코드가 배포된 뒤에 머지한다.

**주의할 점**
- `NEWS_INCLUDE_PENDING=true`(기본값): 검수 전 pending 카드도 보인다. 검수 후 `.env` 에 `NEWS_INCLUDE_PENDING=false`.
- HTTP(IP 주소)로 시연하므로 `SESSION_COOKIE_SECURE=false`. HTTPS 를 붙이면 true.
- scheduler 는 매일 Claude 를 부른다. 비용 상한은 `.env` 의 `LLM_MONTHLY_LIMIT_USD`.
- 기술확정안의 S3 + CloudFront, Secrets Manager, GitHub Actions 자동 배포는 하지 않았다 (시간 부족).

**확인 순서**: `docker compose ... ps` 가 모두 Up → `curl http://<IP>/` 200 → `curl http://<IP>/api/news/home?userId=<UUID>` 200 → 다음 날 08:00 뒤 `docker logs moneymate-scheduler`.
