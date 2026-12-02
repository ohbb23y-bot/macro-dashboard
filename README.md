# 매크로 대시보드

`update.py` 하나로 데이터를 받아 `dashboard.html` 을 만든다. 서버 없이 브라우저로 연다 (`open_dashboard.bat`).

## 처음 한 번
```
pip install -r requirements.txt
copy .env.example .env      # ECOS·FRED 키 입력 (없어도 동작, 아래 참고)
python update.py            # 1~3분 (무역 자료는 30일에 한 번만 받음)
.\register_task.ps1         # 평일 07:30·18:30 자동 갱신 등록
```

## 탭과 출처
| 탭 | 내용 | 출처 | 키 |
|---|---|---|---|
| 뉴스 | 한국·미국·중국·일본·유럽·정책지정학·원자재 헤드라인 + Fed/ECB/한은 발표 | 구글 뉴스 RSS, 각 기관 RSS | 불필요 |
| 증시 | 12개 지수 등락률, 상대성과, 1년 추이 | Yahoo Finance | 불필요 |
| 금리·점도표 | 6개 중앙은행 정책금리, 미국채, 국고채·한미 금리차, FOMC 점도표, 금통위 3개월 전망 | BIS, Yahoo, ECOS, 연준 SEP | ECOS 권장 |
| 환율·원자재 | 원/달러, 원/100엔, 엔/달러, 달러/유로, 위안/달러, DXY, WTI·브렌트·금·구리 | Yahoo Finance | 불필요 |
| 한국 수출 | 품목별 수출금액지수 전년비 히트맵·순위·추이 | 한국은행 무역지수 | ECOS 권장 |
| 세계 무역 | 18개국 간 수출 흐름 지도 (화살표) | UN Comtrade | 불필요 |
| 경제지표 | 주요국 GDP·CPI(헤드라인·근원), 미국 CPI·PPI·PCE·고용·ISM | OECD, Eurostat, ECOS, BLS, FRED | FRED(PCE) |

## 수동 입력 2개
- `manual/bok_guidance.csv` : 한은은 점도표가 없다. 금통위 후 총재가 밝히는 **3개월 조건부 금리전망**(인하·동결·인상 의견 수)을 한 줄씩 적는다.
- `manual/ism.csv` : ISM 은 무료 API 가 없고 사이트가 자동 접근을 막는다. 발표 후 `2026-11-01,48.4,52.0` 형식으로 추가.

## 항목 바꾸기
`config.py` 에서 지수·환율 티커, 수출 품목 코드, 뉴스 검색어, 무역 국가를 고친다.

## 참고
- 사내망 SSL 검사 환경이라 `truststore` 로 Windows 인증서 저장소를 쓴다.
- 소스 하나가 실패해도 나머지는 갱신되고, 실패 소스는 이전 파일로 그린다. 상태는 `데이터 상태` 탭과 `update.log`.
- ECOS 키가 없으면 `sample` 키(10건씩)로 받아 느리고 국고채는 최근 2년만 받는다.

## GitHub 에서 자동 갱신 (이 PC 없이)
`.github/workflows/update.yml` 이 평일 07:30·18:30(KST)에 GitHub 서버에서 `update.py` 를 돌리고,
결과를 GitHub Pages 로 띄운다. `data/` 는 다음 실행의 예비 자료로 저장소에 커밋된다.

1. GitHub 에서 새 저장소를 만든다 (무료 계정에서 Pages 를 쓰려면 Public).
2. 이 폴더를 올린다: `git remote add origin <주소>` → `git push -u origin main`
3. 저장소 Settings → Secrets and variables → Actions → `ECOS_API_KEY`, `FRED_API_KEY` 추가
4. Settings → Pages → Source 를 **GitHub Actions** 로
5. Actions 탭 → `대시보드 갱신` → Run workflow. 끝나면 `https://<아이디>.github.io/<저장소>/` 에서 열린다.

`manual/*.csv` 를 GitHub 웹에서 고치면 그 즉시 다시 실행된다. 키는 `.env` 가 아니라 Secrets 에만 둔다 (`.gitignore` 로 `.env` 제외).
