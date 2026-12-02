"""대시보드에 들어갈 시리즈 정의. 여기만 고치면 항목을 추가/삭제할 수 있다."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MANUAL = ROOT / "manual"
OUT = ROOT / "dashboard.html"


def _load_env():
    """이 폴더의 .env → 상위 폴더의 .env 순으로 읽는다 (빈 값은 무시). MACRO_ENV 로 경로 지정 가능."""
    paths = [Path(os.environ["MACRO_ENV"])] if os.environ.get("MACRO_ENV") else []
    paths += [ROOT / ".env", ROOT.parent / ".env"]
    for env in paths:
        if env.exists():
            for line in env.read_text(encoding="utf-8-sig").splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    if v.strip() and not os.environ.get(k.strip()):
                        os.environ[k.strip()] = v.strip()


_load_env()
ECOS_KEY = os.environ.get("ECOS_API_KEY") or "sample"   # sample 키는 10건씩만 조회됨 (느림)
FRED_KEY = os.environ.get("FRED_API_KEY", "")           # 있으면 PCE, 미 2년물 추가

# ── Yahoo Finance (일간) ─────────────────────────────────────────────
INDICES = {
    "KOSPI": "^KS11", "KOSDAQ": "^KQ11", "S&P500": "^GSPC", "나스닥": "^IXIC",
    "다우": "^DJI", "닛케이225": "^N225", "항셍": "^HSI", "상해종합": "000001.SS",
    "대만가권": "^TWII", "유로스톡스50": "^STOXX50E", "독일 DAX": "^GDAXI", "인도 Sensex": "^BSESN",
}
FX = {  # 이름: (티커, 배수)
    "원/달러": ("KRW=X", 1), "원/100엔": ("JPYKRW=X", 100), "엔/달러": ("JPY=X", 1),
    "달러/유로": ("EURUSD=X", 1), "위안/달러": ("CNY=X", 1), "달러인덱스": ("DX-Y.NYB", 1),
}
COMMOD = {"WTI": "CL=F", "브렌트": "BZ=F", "금": "GC=F", "구리": "HG=F"}
UST = {"미 3개월": "^IRX", "미 5년": "^FVX", "미 10년": "^TNX", "미 30년": "^TYX"}

# ── 한국은행 ECOS ───────────────────────────────────────────────────
KTB = {"국고 3년": "010200000", "국고 10년": "010210000"}        # 817Y002 일간
EXPORT_ITEMS = {  # 403Y001 수출금액지수(달러 기준) 월간
    "총수출": "*AA", "반도체": "3091AA", "디스플레이": "3092AA", "컴퓨터": "3094AA",
    "통신·영상기기": "3095AA", "자동차·부품": "3121AA", "석유제품": "304AA",
    "화학제품": "305AA", "1차금속": "307AA", "기계·장비": "311AA",
    "전기장비": "310AA", "전지": "310131AA", "의약품": "3054AA", "화장품": "305622AA",
    "음식료품": "301AA",
}

# ── BIS 정책금리 ────────────────────────────────────────────────────
POLICY = {"US": "미국 연준", "KR": "한국은행", "XM": "ECB", "JP": "일본은행", "GB": "영란은행", "CN": "중국 LPR"}

# ── OECD (CPI 헤드라인·근원, GDP) ───────────────────────────────────
OECD_AREAS = {"USA": "미국", "KOR": "한국", "JPN": "일본", "DEU": "독일", "FRA": "프랑스",
              "GBR": "영국", "CHN": "중국", "EA20": "유로존", "CAN": "캐나다"}

# ── 미 노동통계국 BLS ───────────────────────────────────────────────
BLS = {"CUSR0000SA0": "CPI", "CUSR0000SA0L1E": "근원 CPI", "WPSFD4": "PPI(최종수요)",
       "WPSFD49104": "근원 PPI", "LNS14000000": "실업률", "CES0000000001": "비농업 고용"}

# ── FRED (키 있을 때만) ─────────────────────────────────────────────
FRED = {"PCEPI": "PCE", "PCEPILFE": "근원 PCE", "DGS2": "미 2년",
        "DFEDTARU": "연준 상단", "DFEDTARL": "연준 하단"}   # 연준 목표범위 (BIS 보다 빠름)

# ── 뉴스 ───────────────────────────────────────────────────────────
# 구글 뉴스(한국어) 검색어: 지역별 경제·금융·정책 뉴스. 검색어만 바꾸면 주제가 바뀐다.
NEWS_QUERIES = {
    "한국": '한국은행 OR 금통위 OR 기재부 OR "수출 증가" OR 코스피 OR 국고채 OR 원달러',
    "미국": '연준 OR 파월 OR "미국 국채" OR "미국 고용" OR "미국 물가" OR 뉴욕증시',
    "중국": '"중국 경제" OR 인민은행 OR "중국 부양책" OR 위안화 OR "중국 증시"',
    "일본": '일본은행 OR "일본 경제" OR 엔화 OR 닛케이 OR "일본 국채"',
    "유럽": 'ECB OR 유로존 OR 라가르드 OR "유럽 증시" OR 영란은행',
    "정책·지정학": '관세 OR 무역협상 OR 대중제재 OR 수출통제 OR "지정학 리스크"',
    "원자재": '국제유가 OR OPEC OR 금값 OR "구리 가격" OR 원자재',
}
NEWS_FEEDS = {  # 공식 발표·영문 매체 RSS
    "Fed 발표": "https://www.federalreserve.gov/feeds/press_all.xml",
    "ECB 발표": "https://www.ecb.europa.eu/rss/press.html",
    "한국은행 보도자료": "https://www.bok.or.kr/portal/bbs/B0000501/news.rss?menuNo=201264",
    "CNBC Economy": "https://www.cnbc.com/id/20910258/device/rss/rss.html",
    "SCMP China Economy": "https://www.scmp.com/rss/318421/feed",
}
NEWS_PER_SECTION = 12

# ── UN Comtrade 무역 흐름 (연간) ────────────────────────────────────
TRADE = {  # M49 코드: (이름, 위도, 경도)
    842: ("미국", 39.5, -98.4), 156: ("중국", 35.0, 104.0), 392: ("일본", 36.5, 138.5),
    410: ("한국", 36.4, 127.9), 276: ("독일", 51.2, 10.4), 484: ("멕시코", 23.6, -102.5),
    124: ("캐나다", 56.1, -106.3), 704: ("베트남", 14.1, 108.3), 699: ("인도", 21.0, 78.0),
    826: ("영국", 54.0, -2.0), 251: ("프랑스", 46.6, 2.2), 528: ("네덜란드", 52.1, 5.3),
    380: ("이탈리아", 42.8, 12.6), 682: ("사우디", 23.9, 45.1), 36: ("호주", -25.3, 133.8),
    76: ("브라질", -10.8, -52.9), 702: ("싱가포르", 1.35, 103.8), 490: ("대만", 23.7, 121.0),
}
TRADE_REPORTERS = [c for c in TRADE if c != 490]   # 대만은 Comtrade 보고국이 아님(상대국으로만)
