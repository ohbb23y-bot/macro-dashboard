"""모든 소스에서 데이터를 받아 data/ 폴더에 저장한다. 한 소스가 실패해도 나머지는 계속한다."""
import io
import json
import re
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

try:  # 사내망 SSL 검사(자체 서명 인증서) 대응: Windows 인증서 저장소 사용
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

import pandas as pd
import requests

import config as C

UA = {"User-Agent": "Mozilla/5.0 (macro-dashboard)"}
S = requests.Session()
S.headers.update(UA)
C.DATA.mkdir(exist_ok=True)
STATUS = {}


def get(url, **kw):
    for i in range(3):
        try:
            r = S.get(url, timeout=40, **kw)
            if r.status_code == 429:
                time.sleep(3 + 2 * i)
                continue
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == 2:
                raise
            time.sleep(2)


FETCHED = C.DATA / "fetched.json"   # 파일별 마지막 수집 시각 (git 체크아웃은 파일 시각을 바꾸므로 따로 기록)


def save(df, name):
    df.to_csv(C.DATA / f"{name}.csv", encoding="utf-8-sig")
    log = json.loads(FETCHED.read_text(encoding="utf-8")) if FETCHED.exists() else {}
    log[name] = time.time()
    FETCHED.write_text(json.dumps(log, indent=1), encoding="utf-8")


def fresh(name, days):
    log = json.loads(FETCHED.read_text(encoding="utf-8")) if FETCHED.exists() else {}
    if name not in log and (C.DATA / f"{name}.csv").exists():   # 기록 이전에 받은 파일
        log[name] = (C.DATA / f"{name}.csv").stat().st_mtime
    return (C.DATA / f"{name}.csv").exists() and (time.time() - log.get(name, 0)) < days * 86400


# ── Yahoo Finance ───────────────────────────────────────────────────
def yahoo(ticker, rng="10y"):
    j = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range={rng}&interval=1d").json()
    res = j["chart"]["result"][0]
    off = res["meta"].get("gmtoffset", 0)
    idx = pd.to_datetime([t + off for t in res["timestamp"]], unit="s").normalize()
    s = pd.Series(res["indicators"]["quote"][0]["close"], index=idx, dtype="float64")
    s = s[~s.index.duplicated(keep="last")].dropna()
    # Yahoo 일봉이 최근 며칠 비어 오는 경우가 있어 meta 의 최신 시세로 보충한다
    m = res["meta"]
    if m.get("regularMarketPrice") and m.get("regularMarketTime"):
        d = pd.to_datetime(m["regularMarketTime"] + off, unit="s").normalize()
        if s.empty or d > s.index[-1]:
            s.loc[d] = float(m["regularMarketPrice"])
    return s


def collect_market():
    jobs = {**{k: (v, 1) for k, v in C.INDICES.items()}, **C.FX,
            **{k: (v, 1) for k, v in C.COMMOD.items()}, **{k: (v, 1) for k, v in C.UST.items()}}
    with ThreadPoolExecutor(8) as ex:
        res = dict(zip(jobs, ex.map(lambda kv: yahoo(kv[0]) * kv[1], jobs.values())))
    df = pd.DataFrame(res).sort_index()
    df.index.name = "date"
    save(df, "market")
    return f"{df.shape[1]}개 시리즈, 최신 {df.index.max():%Y-%m-%d}"


# ── 한국은행 ECOS ───────────────────────────────────────────────────
def ecos(stat, cycle, start, end, item):
    base = f"https://ecos.bok.or.kr/api/StatisticSearch/{C.ECOS_KEY}/json/kr"
    tail = f"{stat}/{cycle}/{start}/{end}/{item}"
    step = 10 if C.ECOS_KEY == "sample" else 100000
    first = get(f"{base}/1/{step}/{tail}").json()
    if "StatisticSearch" not in first:
        raise RuntimeError(f"ECOS {stat}/{item}: {first.get('RESULT', first)}")
    n = first["StatisticSearch"]["list_total_count"]
    rows = first["StatisticSearch"]["row"]
    if n > step:
        def page(s):
            return get(f"{base}/{s}/{s + step - 1}/{tail}").json()["StatisticSearch"]["row"]
        with ThreadPoolExecutor(6) as ex:
            for r in ex.map(page, range(step + 1, n + 1, step)):
                rows += r
    fmt = {"D": "%Y%m%d", "M": "%Y%m"}[cycle]
    s = pd.Series({pd.to_datetime(r["TIME"], format=fmt): float(r["DATA_VALUE"]) for r in rows if r["DATA_VALUE"]})
    return s.sort_index()


def collect_ecos():
    today = date.today()
    d0 = (today - timedelta(days=365 * (2 if C.ECOS_KEY == "sample" else 5))).strftime("%Y%m%d")
    rates = {k: ecos("817Y002", "D", d0, today.strftime("%Y%m%d"), v) for k, v in C.KTB.items()}
    # 기준금리는 일별로 받아야 금통위 당일 변경이 바로 잡힌다 (sample 키는 느려서 월별)
    rates["한은 기준금리"] = (ecos("722Y001", "D", "20150101", today.strftime("%Y%m%d"), "0101000")
                          if C.ECOS_KEY != "sample" else ecos("722Y001", "M", "201501", today.strftime("%Y%m"), "0101000"))
    save(pd.DataFrame(rates).rename_axis("date"), "kr_rates")

    m0 = "201801"
    with ThreadPoolExecutor(4) as ex:
        ex_res = dict(zip(C.EXPORT_ITEMS, ex.map(
            lambda code: ecos("403Y001", "M", m0, today.strftime("%Y%m"), code), C.EXPORT_ITEMS.values())))
    exp = pd.DataFrame(ex_res).rename_axis("date")
    save(exp, "exports_index")
    return f"국고채·기준금리, 수출 {exp.shape[1]}개 품목(최신 {exp.index.max():%Y-%m})"


# ── BIS 정책금리 ────────────────────────────────────────────────────
def collect_policy():
    areas = "+".join(C.POLICY)
    r = get(f"https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/D.{areas}"
            f"?startPeriod=2015-01-01&format=csv")
    d = pd.read_csv(io.StringIO(r.text))
    df = d.pivot_table(index="TIME_PERIOD", columns="REF_AREA", values="OBS_VALUE")
    df.index = pd.to_datetime(df.index)
    df = df.rename(columns=C.POLICY).rename_axis("date")
    save(df, "policy_rates")
    return f"{df.shape[1]}개 중앙은행, 최신 {df.index.max():%Y-%m-%d}"


# ── Fed 점도표 (SEP) ────────────────────────────────────────────────
def sep_dots(stamp):
    html = get(f"https://www.federalreserve.gov/monetarypolicy/fomcprojtabl{stamp}.htm").text
    for t in pd.read_html(io.StringIO(html)):
        c0 = str(t.columns[0])
        if "Midpoint" in c0:
            t = t.rename(columns={t.columns[0]: "rate"}).set_index("rate").fillna(0)
            t.columns = [str(c).replace("Longer run", "장기") for c in t.columns]
            return t.astype(int)
    raise RuntimeError("점도표 표를 찾지 못함")


def collect_dots():
    cal = get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm").text
    stamps = sorted(set(re.findall(r"fomcprojtabl(\d{8})\.htm", cal)))
    out = {}
    for st in stamps[-2:]:
        t = sep_dots(st)
        out[st] = {"rates": [float(x) for x in t.index], "years": list(t.columns),
                   "counts": t.values.tolist()}
    (C.DATA / "fed_dots.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return f"SEP {', '.join(out)}"


# ── OECD CPI·GDP ────────────────────────────────────────────────────
def oecd(url):
    r = get(url)
    return pd.read_csv(io.StringIO(r.text))


def collect_oecd():
    areas = "+".join(C.OECD_AREAS)
    cpi = oecd(f"https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,1.0/"
               f"{areas}.M..CPI.PA._T+_TXCP01_NRG.N.GY?startPeriod=2018-01&dimensionAtObservation=AllDimensions&format=csvfile")
    cpi["pref"] = (cpi["METHODOLOGY"] != "N").astype(int)   # 국가 CPI 우선, 없으면 HICP
    cpi = cpi.sort_values("pref").drop_duplicates(["REF_AREA", "EXPENDITURE", "TIME_PERIOD"])
    cpi["kind"] = cpi["EXPENDITURE"].map({"_T": "헤드라인", "_TXCP01_NRG": "근원"})
    cpi["area"] = cpi["REF_AREA"].map(C.OECD_AREAS)
    cpi = cpi.pivot_table(index="TIME_PERIOD", columns=["area", "kind"], values="OBS_VALUE")
    cpi.columns = [f"{a}|{k}" for a, k in cpi.columns]
    # 유로존·프랑스: 2026년 ECOICOP 2 전환으로 OECD 갱신이 멈춰 Eurostat 신규 데이터셋으로 교체
    try:
        j = get("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr"
                "?geo=EA&geo=FR&unit=RCH_A&sinceTimePeriod=2018-01&coicop18=TOTAL&coicop18=TOT_X_NRG_FOOD").json()
        dims = j["id"]
        cats = {d: sorted(j["dimension"][d]["category"]["index"].items(), key=lambda x: x[1]) for d in dims}
        sizes = j["size"]
        names = {"EA": "유로존", "FR": "프랑스", "TOTAL": "헤드라인", "TOT_X_NRG_FOOD": "근원"}
        for k, v in j["value"].items():
            k, pos = int(k), {}
            for d, n in zip(reversed(dims), reversed(sizes)):
                pos[d] = cats[d][k % n][0]
                k //= n
            cpi.loc[pos["time"], f"{names[pos['geo']]}|{names[pos['coicop18']]}"] = v
    except Exception as e:
        print("Eurostat 실패:", e)
    # 일본: OECD 자료가 끊겨 ECOS 국제통계(902Y008, 지수)로 전년비 계산 (근원은 없음)
    try:
        jp = ecos("902Y008", "M", "201701", date.today().strftime("%Y%m"), "JP")
        jp = (jp.pct_change(12, fill_method=None) * 100).dropna()
        cpi = cpi.drop(columns=[c for c in cpi.columns if c.startswith("일본|")])
        for d, v in jp.items():
            cpi.loc[d.strftime("%Y-%m"), "일본|헤드라인"] = round(v, 2)
    except Exception as e:
        print("ECOS 일본 CPI 실패:", e)
    cpi = cpi.sort_index()
    save(cpi.rename_axis("date"), "cpi")
    time.sleep(2)
    gdp = oecd(f"https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,/"
               f"Q..{areas}.S1..B1GQ......G1+GY.?startPeriod=2018-Q1&dimensionAtObservation=AllDimensions&format=csvfile")
    gdp["kind"] = gdp["TRANSFORMATION"].map({"G1": "전기비", "GY": "전년비"})
    gdp["area"] = gdp["REF_AREA"].map(C.OECD_AREAS)
    gdp = gdp.pivot_table(index="TIME_PERIOD", columns=["area", "kind"], values="OBS_VALUE")
    gdp.columns = [f"{a}|{k}" for a, k in gdp.columns]
    save(gdp.rename_axis("date"), "gdp")
    return f"CPI 최신 {cpi.index.max()}, GDP 최신 {gdp.index.max()}"


# ── 미국 BLS ────────────────────────────────────────────────────────
def collect_bls():
    y1 = date.today().year
    r = S.post("https://api.bls.gov/publicAPI/v2/timeseries/data/",
               json={"seriesid": list(C.BLS), "startyear": str(y1 - 9), "endyear": str(y1)}, timeout=60).json()
    if r.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError(r.get("message"))
    cols = {}
    for s in r["Results"]["series"]:
        pts = {pd.Timestamp(int(p["year"]), int(p["period"][1:]), 1): float(p["value"])
               for p in s["data"] if p["period"].startswith("M") and p["period"] != "M13" and p["value"] != "-"}
        cols[C.BLS[s["seriesID"]]] = pd.Series(pts).sort_index()
    df = pd.DataFrame(cols).rename_axis("date")
    save(df, "us_bls")
    return f"최신 {df.index.max():%Y-%m}"


# ── FRED (선택) ─────────────────────────────────────────────────────
def collect_fred():
    if not C.FRED_KEY:
        return "건너뜀 (FRED_API_KEY 없음)"
    cols = {}
    for sid, name in C.FRED.items():
        j = get("https://api.stlouisfed.org/fred/series/observations",
                params={"series_id": sid, "api_key": C.FRED_KEY, "file_type": "json",
                        "observation_start": "2015-01-01"}).json()
        cols[name] = pd.Series({pd.Timestamp(o["date"]): float(o["value"])
                                for o in j["observations"] if o["value"] != "."})
    df = pd.DataFrame(cols).rename_axis("date")
    save(df, "us_fred")
    return f"{', '.join(cols)}"


# ── UN Comtrade (연간, 30일마다 갱신) ───────────────────────────────
def collect_trade():
    if fresh("trade_flows", 30):
        return "최근 30일 내 받은 자료 사용"
    keep = set(C.TRADE)
    rows = []
    year = date.today().year - 1
    for rep in C.TRADE_REPORTERS:
        for y in (year, year - 1, year - 2):
            j = get(f"https://comtradeapi.un.org/public/v1/preview/C/A/HS?reporterCode={rep}"
                    f"&period={y}&flowCode=X&cmdCode=TOTAL").json()
            time.sleep(1.5)
            data = [d for d in j.get("data", []) if d["partnerCode"] in keep and d["partnerCode"] != rep
                    and d.get("partner2Code", 0) == 0 and d.get("motCode", 0) == 0 and d.get("customsCode", "C00") == "C00"]
            if data:
                for d in data:
                    rows.append({"from": rep, "to": d["partnerCode"], "year": y, "usd": d["primaryValue"]})
                break
    df = pd.DataFrame(rows).drop_duplicates(["from", "to"])
    save(df.set_index("from"), "trade_flows")
    return f"{len(df)}개 흐름, 연도 {sorted(df['year'].unique().tolist())}"


# ── 뉴스 (구글 뉴스 RSS + 공식 RSS) ────────────────────────────────
def rss(url):
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    root = ET.fromstring(get(url).content)
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        src = (it.findtext("source") or "").strip()
        if src and title.endswith(" - " + src):
            title = title[: -len(src) - 3]
        try:
            ts = parsedate_to_datetime(it.findtext("pubDate")).astimezone().strftime("%Y-%m-%d %H:%M")
        except Exception:
            ts = ""
        out.append({"title": title, "link": (it.findtext("link") or "").strip(), "source": src, "time": ts})
    return out


def collect_news():
    from urllib.parse import quote
    sections = {}
    for name, q in C.NEWS_QUERIES.items():
        items = rss(f"https://news.google.com/rss/search?q={quote(q + ' when:1d')}&hl=ko&gl=KR&ceid=KR:ko")
        seen, keep = set(), []
        for it in sorted(items, key=lambda x: x["time"], reverse=True):
            key = re.sub(r"\W", "", it["title"])[:18]   # 비슷한 제목 중복 제거
            if key not in seen:
                seen.add(key)
                keep.append(it)
        sections[name] = keep[: C.NEWS_PER_SECTION]
    feeds = {}
    for name, url in C.NEWS_FEEDS.items():
        try:
            feeds[name] = sorted(rss(url), key=lambda x: x["time"], reverse=True)[:8]
        except Exception as e:
            feeds[name] = [{"title": f"(불러오기 실패: {type(e).__name__})", "link": url, "source": "", "time": ""}]
    (C.DATA / "news.json").write_text(json.dumps({"sections": sections, "feeds": feeds}, ensure_ascii=False),
                                      encoding="utf-8")
    return f"{sum(map(len, sections.values()))}건 + 공식 {len(feeds)}개 피드"


SOURCES = {
    "뉴스 (구글 뉴스·중앙은행 RSS)": collect_news,
    "Yahoo Finance (지수·환율·원자재·미국채)": collect_market,
    "한국은행 ECOS (국고채·기준금리·수출)": collect_ecos,
    "BIS (주요국 정책금리)": collect_policy,
    "Fed SEP (점도표)": collect_dots,
    "OECD (CPI·GDP)": collect_oecd,
    "미 노동통계국 BLS (CPI·PPI·고용)": collect_bls,
    "FRED (PCE·미 2년)": collect_fred,
    "UN Comtrade (국가 간 수출)": collect_trade,
}


def redact(text):
    """오류 메시지·로그에 섞인 API 키를 가린다 (공개 저장소·웹페이지에 남지 않게)."""
    for k in (C.ECOS_KEY, C.FRED_KEY):
        if k and k != "sample":
            text = text.replace(k, "***")
    return re.sub(r"(api_key=)[^&\s'\"]+", r"\1***", text)


def main():
    for name, fn in SOURCES.items():
        t = time.time()
        try:
            msg = fn()
            STATUS[name] = {"ok": True, "msg": msg}
        except Exception as e:
            print(redact(traceback.format_exc()))
            STATUS[name] = {"ok": False, "msg": redact(f"{type(e).__name__}: {e}")[:300]}
        print(f"[{'OK' if STATUS[name]['ok'] else '실패'}] {name} - {STATUS[name]['msg']} ({time.time() - t:.0f}s)")
    STATUS["_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    (C.DATA / "status.json").write_text(json.dumps(STATUS, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
