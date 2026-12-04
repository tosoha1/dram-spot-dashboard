# DRAM·NAND 현물가 트래커

DRAMeXchange 메인 페이지(https://www.dramexchange.com/)의 현물가 표를 매일 자동으로 읽어
`data/prices.csv`에 쌓고, GitHub Pages 대시보드(`index.html`)에 반영합니다.
구조는 `tw-revenue-dashboard`와 같습니다: **GitHub Actions가 수집 → `data.js` 갱신 → 커밋 → Pages 자동 배포**.

```
.
├── index.html                  대시보드 (Chart.js, data.js를 읽음)
├── data.js                     대시보드용 데이터 (자동 생성, 직접 수정 X)
├── data/prices.csv             누적 원장: 공시일·품목당 1행 (2025-12-01부터 엑셀 이력 포함)
├── scripts/update.py           수집·누적·data.js 생성
├── requirements.txt
└── .github/workflows/update.yml  평일 19:40 / 22:30 KST 자동 실행
```

## 처음 설정 (10분)

1. GitHub에서 새 저장소를 만듭니다 (예: `dram-spot-dashboard`).
2. 이 폴더의 파일을 전부 올립니다. `.github` 폴더도 꼭 포함해야 합니다.
   ```bash
   cd dram-spot-dashboard
   git init && git add . && git commit -m "init"
   git branch -M main
   git remote add origin https://github.com/<아이디>/dram-spot-dashboard.git
   git push -u origin main
   ```
3. 저장소 **Settings → Pages** → Source: *Deploy from a branch*, Branch: `main` / `(root)` → Save.
   몇 분 뒤 `https://<아이디>.github.io/dram-spot-dashboard/` 에서 열립니다.
4. **Settings → Actions → General → Workflow permissions** 를 *Read and write permissions* 로 바꿉니다.
   (Actions가 갱신된 데이터를 커밋하려면 필요합니다.)
5. **Actions 탭 → "DRAMeXchange 현물가 업데이트" → Run workflow** 로 한 번 수동 실행해 봅니다.
   초록색이면 끝입니다. 이후 평일 저녁마다 자동으로 돕니다.

## 동작 방식

- **수집 대상**: 메인 페이지의 DRAM Spot / Module Spot / Flash Spot / Wafer Spot 4개 표.
  각 표의 `Last Update` 날짜·시각을 공시일로 씁니다.
- **누적 규칙**: (공시일, 구분, 품목)마다 1행. DRAM 칩은 하루에 세션이 여러 번(예: 11:00, 18:10) 나오므로
  **더 늦은 세션 값으로 덮어써** 하루 마지막 세션만 남깁니다(엑셀과 같은 기준).
  모듈·NAND는 주 1회 공시라 같은 값이 일주일 내내 보여도 중복 저장되지 않습니다.
- **새 공시가 없으면**(휴장일 등) 파일을 건드리지 않아 커밋도 생기지 않습니다.
- 사이트에 새 품목이 생기면(예: DDR5 16Gb eTT) 자동으로 추가되고, 그날부터 이력이 쌓입니다.
  오늘 이후 수집분에는 고가·저가·등락률도 함께 저장됩니다(엑셀 이력은 평균가만).

## 실행 시각 바꾸기

`.github/workflows/update.yml`의 `cron`은 **UTC** 기준입니다. KST = UTC + 9시간.
GitHub 예약 실행은 부하에 따라 10~30분 늦게 시작될 수 있어 두 번 돌도록 해 두었습니다.

## 로컬에서 실행

```bash
pip install -r requirements.txt
python scripts/update.py              # 수집 + data.js 생성
python scripts/update.py --build-only # data.js만 다시 생성
```
`index.html`을 브라우저로 열면 바로 확인할 수 있습니다.

## 문제가 생기면

- **Actions가 빨간색(실패)**: 로그에 `DRAM 현물가 표를 찾지 못했습니다`가 보이면 사이트 구조가 바뀌었거나
  GitHub 서버 IP가 차단된 경우입니다. GitHub는 실패 시 저장소 소유자에게 메일을 보냅니다.
- **GitHub 서버에서 접속이 막히는 경우**: 회사/집 PC에서 Windows 작업 스케줄러(또는 macOS cron)로
  `python scripts/update.py && git add -A && git commit -m data && git push` 를 매일 돌리면 같은 결과가 됩니다.
- 저장소에 60일간 활동이 없으면 GitHub가 예약 실행을 멈출 수 있습니다. 데이터 커밋이 계속 생기면 보통 문제없지만,
  멈췄다면 Actions 탭에서 다시 Enable 하면 됩니다.

## 데이터 이용 시 유의

가격 데이터의 권리는 TrendForce/DRAMeXchange에 있습니다. 공개 저장소·공개 Pages로 올리면 누구나 볼 수 있으니,
사내 참고용이라면 비공개 저장소(Pages는 유료 플랜 필요)나 사내 공유 범위를 검토하세요.
