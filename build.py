"""data/ 의 CSV·JSON 으로 dashboard.html 을 만든다 (서버 없이 브라우저로 연다)."""
import html
import json
import math
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)

import numpy as np
import pandas as pd
import plotly
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import config as C

INK, MUTE, GRID, LINE = "#14181f", "#6b7280", "#edf0f4", "#cfd5dd"
ACC = "#1f4fd1"                       # 주 강조색
UP, DN = "#d6332f", "#1f5fd1"         # 한국식: 상승 빨강, 하락 파랑
PAL = ["#1f4fd1", "#e4572e", "#17a398", "#f2a516", "#7b5ea7", "#8a8f98",
       "#d1495b", "#2e86ab", "#6a994e", "#ff8c42", "#3d405b", "#9c6644"]
FONT = "Pretendard, 'Noto Sans KR', 'Malgun Gothic', sans-serif"
CFG = {"displaylogo": False, "responsive": True,
       "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"]}
RANGE_BTNS = dict(buttons=[dict(count=3, label="3M", step="month", stepmode="backward"),
                           dict(count=1, label="YTD", step="year", stepmode="todate"),
                           dict(count=1, label="1Y", step="year", stepmode="backward"),
                           dict(count=3, label="3Y", step="year", stepmode="backward"),
                           dict(step="all", label="전체")],
                  bgcolor="#f3f5f8", activecolor="#dfe5ef", font=dict(size=12), x=0, y=1.02, yanchor="bottom")


def load(name, parse=True):
    p = C.DATA / f"{name}.csv"
    if not p.exists():
        return None
    d = pd.read_csv(p, index_col=0, encoding="utf-8-sig")
    if parse:
        d.index = pd.to_datetime(d.index)
    return d


def style(fig, h=360, legend=True, unified=True):
    fig.update_layout(
        height=h, font=dict(family=FONT, size=13, color=INK), paper_bgcolor="white", plot_bgcolor="white",
        margin=dict(l=8, r=12, t=40 if legend else 16, b=8), hovermode="x unified" if unified else "closest",
        showlegend=legend, legend=dict(orientation="h", y=1.0, yanchor="bottom", x=0, font=dict(size=12)),
        hoverlabel=dict(font=dict(family=FONT)))
    fig.update_xaxes(showgrid=False, linecolor=LINE, ticks="outside", tickcolor=LINE, automargin=True)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, automargin=True, ticks="")
    return fig


def legend_bottom(fig):
    fig.update_layout(legend=dict(orientation="h", y=-0.12, yanchor="top", x=0), margin=dict(t=44, b=8))
    return fig


def fresh_cols(df, months=9):
    """마지막 관측이 오래된(갱신 끊긴) 열은 뺀다."""
    idx = pd.PeriodIndex(df.index.astype(str), freq="M" if "-Q" not in str(df.index[-1]) else "Q").to_timestamp()
    end = idx.max()
    keep = [c for c in df.columns if df[c].notna().any() and idx[df[c].notna().values].max() >= end - pd.DateOffset(months=months)]
    return df[keep]


_n = [0]


def div(fig):
    _n[0] += 1
    return fig.to_html(full_html=False, include_plotlyjs=False, config=CFG, div_id=f"g{_n[0]}")


def card(title, body, note="", wide=False):
    n = f'<p class="note">{note}</p>' if note else ""
    return f'<section class="card{" wide" if wide else ""}"><h3>{title}</h3>{body}{n}</section>'


def empty(msg):
    return f'<div class="empty">{msg}</div>'


def chg_cls(v):
    return "up" if v > 0 else "dn" if v < 0 else ""


def fmt(v, d=2):
    return "–" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:,.{d}f}"


# ── 수익률 계산 ─────────────────────────────────────────────────────
def perf(s):
    s = s.dropna()
    last_d, last = s.index[-1], s.iloc[-1]

    def back(off):
        prev = s[s.index <= last_d - off]
        return prev.iloc[-1] if len(prev) else np.nan
    prev_year = s[s.index.year < last_d.year]
    return {"date": last_d, "last": last, "1D": s.iloc[-2] if len(s) > 1 else np.nan,
            "1W": back(pd.Timedelta(days=7)), "1M": back(pd.DateOffset(months=1)),
            "3M": back(pd.DateOffset(months=3)), "YTD": prev_year.iloc[-1] if len(prev_year) else np.nan,
            "1Y": back(pd.DateOffset(years=1))}


def perf_table(df, cols, rate=False, dec=2):
    heads = ["1D", "1W", "1M", "3M", "YTD", "1Y"]
    rows = []
    for c in cols:
        if c not in df or df[c].dropna().empty:
            continue
        p = perf(df[c])
        cells = []
        for h in heads:
            if rate:
                v = (p["last"] - p[h]) * 100
                cells.append(f'<td class="{chg_cls(v)}">{fmt(v, 0)}bp</td>')
            else:
                v = (p["last"] / p[h] - 1) * 100
                cells.append(f'<td class="{chg_cls(v)}">{fmt(v, 1)}%</td>')
        rows.append(f'<tr><th>{html.escape(c)}</th><td class="num">{fmt(p["last"], dec)}</td>'
                    f'<td class="dt">{p["date"]:%m/%d}</td>{"".join(cells)}</tr>')
    head = "".join(f"<th>{h}</th>" for h in heads)
    return (f'<div class="scroll"><table class="perf"><thead><tr><th></th><th>현재</th><th>기준일</th>{head}'
            f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


# ── KPI 띠 ─────────────────────────────────────────────────────────
def kpis(mkt, kr, pol):
    items = []

    def add(name, s, dec=2, rate=False):
        s = s.dropna() if s is not None else None
        if s is None or len(s) < 2:
            return
        last, prev = s.iloc[-1], s.iloc[-2]
        if rate:
            ch, txt = (last - prev) * 100, f"{(last - prev) * 100:+.0f}bp"
        else:
            ch, txt = last / prev - 1, f"{(last / prev - 1) * 100:+.2f}%"
        items.append(f'<div class="kpi"><span>{name}</span><b>{fmt(last, dec)}</b>'
                     f'<em class="{chg_cls(ch)}">{txt}</em></div>')
    for n in ["KOSPI", "S&P500", "닛케이225", "항셍"]:
        add(n, mkt.get(n))
    add("원/달러", mkt.get("원/달러"), 1)
    add("엔/달러", mkt.get("엔/달러"))
    add("WTI", mkt.get("WTI"))
    add("미 10년", mkt.get("미 10년"), 3, True)
    if kr is not None:
        add("국고 3년", kr.get("국고 3년"), 3, True)
    if pol is not None:
        for n, lab in [("미국 연준", "연준 정책금리"), ("한국은행", "한은 기준금리")]:
            s = pol.get(n)
            if s is not None:
                s = s.dropna()
                items.append(f'<div class="kpi"><span>{lab}</span><b>{s.iloc[-1]:.2f}%</b>'
                             f'<em>{s.index[-1]:%m/%d}</em></div>')
    return f'<div class="kpis">{"".join(items)}</div>'


# ── 1. 증시 ─────────────────────────────────────────────────────────
def tab_equity(mkt):
    names = [n for n in C.INDICES if n in mkt]
    out = [card("주요국 지수 등락률", perf_table(mkt, names), "현지 통화 기준 종가. 빨강 상승, 파랑 하락.", wide=True)]
    # 기간별 리베이스 성과
    fig = go.Figure()
    last = mkt.index.max()
    periods = {"YTD": pd.Timestamp(last.year - 1, 12, 31), "1Y": last - pd.DateOffset(years=1),
               "3Y": last - pd.DateOffset(years=3)}
    for pi, (lab, start) in enumerate(periods.items()):
        for i, n in enumerate(names):
            s = mkt[n].dropna()
            base = s[s.index <= start]
            s = s[s.index >= start]
            if s.empty:
                continue
            b = base.iloc[-1] if len(base) else s.iloc[0]
            fig.add_trace(go.Scatter(x=s.index, y=s / b * 100, name=n, visible=pi == 0, legendgroup=n,
                                     line=dict(width=2.6 if n == "KOSPI" else 1.4, color=PAL[i % len(PAL)]),
                                     hovertemplate="%{y:.1f}"))
    n_tr = [sum(1 for t in fig.data if t.visible is not None) for _ in periods]
    per = len(fig.data) // len(periods)
    btns = [dict(label=lab, method="update",
                 args=[{"visible": [j // per == k for j in range(len(fig.data))]}])
            for k, lab in enumerate(periods)]
    fig.update_layout(updatemenus=[dict(type="buttons", direction="right", buttons=btns, x=1, xanchor="right",
                                        y=1.18, yanchor="bottom", bgcolor="#f3f5f8", font=dict(size=12))])
    fig.add_hline(y=100, line=dict(color=LINE, width=1))
    out.append(card("상대 성과 (시작점 = 100)", div(style(fig, 420)), "범례를 클릭하면 지수를 끄고 켤 수 있다.", wide=True))
    # 소형 다중 차트 (1년)
    cols = 4
    rows = math.ceil(len(names) / cols)
    sm = make_subplots(rows=rows, cols=cols, subplot_titles=names, vertical_spacing=0.16, horizontal_spacing=0.05)
    for i, n in enumerate(names):
        s = mkt[n].dropna()
        s = s[s.index >= last - pd.DateOffset(years=1)]
        up = s.iloc[-1] >= s.iloc[0]
        sm.add_trace(go.Scatter(x=s.index, y=s, line=dict(width=1.5, color=UP if up else DN), name=n,
                                hovertemplate="%{x|%Y-%m-%d} %{y:,.1f}<extra>" + n + "</extra>"),
                     row=i // cols + 1, col=i % cols + 1)
    style(sm, 200 * rows, legend=False, unified=False)
    sm.update_xaxes(tickformat="%y.%m", nticks=4)
    sm.update_annotations(font=dict(size=13))
    out.append(card("지수별 1년 추이", div(sm), wide=True))
    return "".join(out)


# ── 2. 금리·점도표 ──────────────────────────────────────────────────
def tab_rates(mkt, kr, pol, fred):
    out = []
    if pol is not None:
        fig = go.Figure()
        p = pol[pol.index >= "2019-01-01"].ffill()
        for i, c in enumerate(p.columns):
            fig.add_trace(go.Scatter(x=p.index, y=p[c], name=c, line=dict(shape="hv", width=2, color=PAL[i]),
                                     hovertemplate="%{y:.2f}%"))
        fig.update_yaxes(ticksuffix="%")
        out.append(card("주요국 정책금리", div(style(fig, 380)),
                        "BIS 집계(몇 주 늦게 갱신). 한은은 ECOS 일별, 연준은 FRED 목표범위 중간값으로 최신화. 중국은 1년 LPR."))
    # 미국채
    ust = mkt[[c for c in C.UST if c in mkt]].copy()
    if fred is not None and "미 2년" in fred:
        ust["미 2년"] = fred["미 2년"]
    ust = ust[ust.index >= ust.index.max() - pd.DateOffset(years=5)]
    fig = go.Figure()
    for i, c in enumerate(ust.columns):
        fig.add_trace(go.Scatter(x=ust.index, y=ust[c], name=c, connectgaps=True,
                                 line=dict(width=2.2 if c == "미 10년" else 1.3, color=PAL[i]), hovertemplate="%{y:.3f}%"))
    fig.update_layout(xaxis=dict(rangeselector=RANGE_BTNS))
    fig.update_yaxes(ticksuffix="%")
    legend_bottom(fig)
    note = "Yahoo Finance 기준." + ("" if "미 2년" in ust else " 미 2년물은 FRED 키를 넣으면 추가된다.")
    out.append(card("미국 국채 수익률", div(legend_bottom(style(fig, 380))), note))
    # 한국
    if kr is not None:
        k = kr.copy()
        fig = go.Figure()
        for i, c in enumerate(["국고 3년", "국고 10년"]):
            s = k[c].dropna()
            fig.add_trace(go.Scatter(x=s.index, y=s, name=c, line=dict(width=1.8, color=PAL[i]), hovertemplate="%{y:.3f}%"))
        b = k["한은 기준금리"].dropna()
        b = b[b.index >= k["국고 3년"].dropna().index.min() - pd.DateOffset(months=1)]
        fig.add_trace(go.Scatter(x=b.index, y=b, name="기준금리", line=dict(shape="hv", width=2, color=INK, dash="dot"),
                                 hovertemplate="%{y:.2f}%"))
        us10 = mkt["미 10년"].dropna()
        kt10 = k["국고 10년"].dropna()
        j = pd.concat([kt10, us10], axis=1, keys=["kr", "us"]).ffill().dropna()
        j = j[j.index.isin(kt10.index)]
        fig.add_trace(go.Bar(x=j.index, y=(j.kr - j.us) * 100, name="한-미 10년 금리차(bp, 우)", yaxis="y2",
                             marker_color="rgba(214,51,47,.28)", hovertemplate="%{y:.0f}bp"))
        fig.update_layout(yaxis=dict(ticksuffix="%"), yaxis2=dict(overlaying="y", side="right", showgrid=False,
                                                                 ticksuffix="bp", zeroline=True, zerolinecolor=LINE),
                          bargap=0)
        out.append(card("한국 국고채와 기준금리", div(style(fig, 380)), "한국은행 ECOS. 막대는 국고 10년 − 미 10년."))
    # 점도표
    out.append(dots_card())
    out.append(bok_card(kr))
    return "".join(out)


def wmedian(rates, counts):
    pts = sorted(r for r, c in zip(rates, counts) for _ in range(int(c)))
    if not pts:
        return None
    n = len(pts)
    return pts[n // 2] if n % 2 else (pts[n // 2 - 1] + pts[n // 2]) / 2


def dots_card():
    p = C.DATA / "fed_dots.json"
    if not p.exists():
        return card("FOMC 점도표", empty("점도표 자료 없음"))
    d = json.loads(p.read_text(encoding="utf-8"))
    keys = sorted(d)
    cur = d[keys[-1]]
    prev = d[keys[-2]] if len(keys) > 1 else None
    years = cur["years"]
    fig = go.Figure()
    xs, ys, tx = [], [], []
    for yi, y in enumerate(years):
        for ri, r in enumerate(cur["rates"]):
            n = cur["counts"][ri][yi]
            for k in range(n):
                xs.append(yi + (k - (n - 1) / 2) * 0.055)
                ys.append(r)
                tx.append(f"{y}: {r:.3f}% · {n}명")
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="markers", name=f"{keys[-1][:4]}.{keys[-1][4:6]} 전망",
                             marker=dict(size=8, color=ACC), text=tx, hovertemplate="%{text}<extra></extra>"))
    med = [wmedian(cur["rates"], [row[yi] for row in cur["counts"]]) for yi in range(len(years))]
    fig.add_trace(go.Scatter(x=list(range(len(years))), y=med, mode="markers+lines", name="중간값",
                             line=dict(color=UP, width=1.5), marker=dict(symbol="line-ew-open", size=34, line=dict(width=3, color=UP)),
                             hovertemplate="중간값 %{y:.3f}%<extra></extra>"))
    if prev:
        pm = []
        for y in years:
            if y in prev["years"]:
                yi = prev["years"].index(y)
                pm.append(wmedian(prev["rates"], [row[yi] for row in prev["counts"]]))
            else:
                pm.append(None)
        fig.add_trace(go.Scatter(x=list(range(len(years))), y=pm, mode="markers", name=f"직전({keys[-2][:4]}.{keys[-2][4:6]}) 중간값",
                                 marker=dict(symbol="diamond-open", size=11, color=MUTE, line=dict(width=2)),
                                 hovertemplate="직전 중간값 %{y:.3f}%<extra></extra>"))
    fig.update_xaxes(tickvals=list(range(len(years))), ticktext=years, range=[-0.6, len(years) - 0.4])
    fig.update_yaxes(ticksuffix="%", dtick=0.25)
    style(fig, 460, unified=False)
    tbl = "".join(f"<td>{fmt(m, 3)}%</td>" for m in med)
    head = "".join(f"<th>{y}</th>" for y in years)
    body = div(fig) + f'<div class="scroll"><table class="mini"><tr><th></th>{head}</tr><tr><th>중간값</th>{tbl}</tr></table></div>'
    return card(f"FOMC 점도표 ({keys[-1][:4]}년 {int(keys[-1][4:6])}월 SEP)", body,
                "연준 SEP 원문 표에서 자동 추출. 점 1개 = 위원 1명, 연말 정책금리 목표범위 중간값.")


def bok_card(kr):
    g = pd.read_csv(C.MANUAL / "bok_guidance.csv", encoding="utf-8-sig") if (C.MANUAL / "bok_guidance.csv").exists() else None
    parts = []
    if g is not None and len(g):
        fig = go.Figure()
        for c, col in [("3개월후_인하", DN), ("3개월후_동결", "#9aa3af"), ("3개월후_인상", UP)]:
            fig.add_trace(go.Bar(x=g["회의일"].astype(str), y=g[c], name=c.replace("3개월후_", ""), marker_color=col))
        fig.update_layout(barmode="stack")
        fig.update_yaxes(title="위원 수(명)")
        parts.append(div(style(fig, 300)))
        rows = "".join("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in r) + "</tr>"
                       for r in g.fillna("").values[::-1])
        parts.append('<div class="scroll"><table class="mini"><tr>' + "".join(f"<th>{c}</th>" for c in g.columns)
                     + f"</tr>{rows}</table></div>")
    else:
        parts.append(empty("한국은행은 점도표를 내지 않는다. 대신 총재 기자간담회에서 금통위원들의 "
                           "<b>3개월 후 조건부 금리 전망</b>(인하·동결·인상 의견 수)을 공개한다.<br>"
                           "회의 후 <code>manual/bok_guidance.csv</code> 에 한 줄씩 적으면 여기 그래프로 그려진다."))
    return card("금통위 3개월 조건부 금리 전망", "".join(parts), "수동 입력 항목 (공식 API 없음).")


# ── 3. 환율·원자재 ──────────────────────────────────────────────────
def small_multiples(df, names, years=2, dec=2, cols=3):
    last = df.index.max()
    rows = math.ceil(len(names) / cols)
    fig = make_subplots(rows=rows, cols=cols, subplot_titles=names, vertical_spacing=0.2 if rows > 1 else 0.1, horizontal_spacing=0.06)
    for i, n in enumerate(names):
        s = df[n].dropna()
        s = s[s.index >= last - pd.DateOffset(years=years)]
        fig.add_trace(go.Scatter(x=s.index, y=s, line=dict(width=1.6, color=ACC), name=n,
                                 hovertemplate="%{x|%Y-%m-%d} %{y:,." + str(dec) + "f}<extra>" + n + "</extra>"),
                      row=i // cols + 1, col=i % cols + 1)
    style(fig, 220 * rows, legend=False, unified=False)
    fig.update_xaxes(tickformat="%y.%m", nticks=5)
    fig.update_annotations(font=dict(size=13))
    return div(fig)


def tab_fx(mkt):
    fxn = [n for n in C.FX if n in mkt]
    cm = [n for n in C.COMMOD if n in mkt]
    out = [card("환율 등락률", perf_table(mkt, fxn), "원/100엔 = 엔/원 × 100. 엔/달러 상승은 엔 약세.", wide=True),
           card("환율 2년 추이", small_multiples(mkt, fxn), wide=True),
           card("원자재 등락률", perf_table(mkt, cm), "WTI·브렌트 $/배럴, 금 $/온스, 구리 $/파운드 (근월물 선물). 만기 교체일에는 하루 등락이 왜곡될 수 있다.", wide=True)]
    fig = go.Figure()
    for i, n in enumerate(["WTI", "브렌트"]):
        s = mkt[n].dropna()
        fig.add_trace(go.Scatter(x=s.index, y=s, name=n, line=dict(width=1.8, color=PAL[i]), hovertemplate="$%{y:.2f}"))
    fig.update_layout(xaxis=dict(rangeselector=RANGE_BTNS, range=[mkt.index.max() - pd.DateOffset(years=3), mkt.index.max()]))
    fig.update_yaxes(tickprefix="$")
    out.append(card("국제유가", div(legend_bottom(style(fig, 380)))))
    out.append(card("금·구리 2년 추이", small_multiples(mkt, ["금", "구리"], cols=2)))
    return "".join(out)


# ── 4. 수출 ─────────────────────────────────────────────────────────
def tab_exports():
    ex = load("exports_index")
    if ex is None:
        return card("수출", empty("수출 자료 없음"))
    yoy = ex.pct_change(12, fill_method=None) * 100
    last = yoy.dropna(how="all").index.max()
    y24 = yoy[yoy.index > last - pd.DateOffset(months=24)]
    items = [c for c in ex.columns]
    z = y24[items].T
    hm = go.Figure(go.Heatmap(z=z.values, x=[d.strftime("%y.%m") for d in z.columns], y=items,
                              colorscale=[[0, DN], [0.5, "#ffffff"], [1, UP]], zmid=0, zmin=-40, zmax=40,
                              text=np.round(z.values, 0), texttemplate="%{text}", textfont=dict(size=10),
                              hovertemplate="%{y} %{x}: %{z:.1f}%<extra></extra>", colorbar=dict(ticksuffix="%", len=0.8)))
    hm.update_yaxes(autorange="reversed")
    style(hm, 40 + 30 * len(items), legend=False, unified=False)
    out = [card(f"품목별 수출 증가율 히트맵 (전년동월비, 최근 24개월 · 최신 {last:%Y년 %m월})", div(hm),
                "한국은행 무역지수 중 수출금액지수(달러 기준). 통관 수출액 증가율과 거의 같게 움직인다. ±40% 넘는 칸은 진한 색으로 고정.",
                wide=True)]
    lv = yoy.loc[last, items].drop("총수출").sort_values()
    bar = go.Figure(go.Bar(x=lv.values, y=lv.index, orientation="h", marker_color=[UP if v > 0 else DN for v in lv.values],
                           text=[f"{v:+.1f}%" for v in lv.values], textposition="outside", cliponaxis=False,
                           hovertemplate="%{y}: %{x:.1f}%<extra></extra>"))
    bar.add_vline(x=yoy.loc[last, "총수출"], line=dict(color=INK, dash="dot", width=1),
                  annotation_text=f"총수출 {yoy.loc[last, '총수출']:+.1f}%", annotation_position="top")
    style(bar, 460, legend=False, unified=False)
    bar.update_layout(margin=dict(r=64))
    bar.update_xaxes(ticksuffix="%")
    out.append(card(f"{last:%Y년 %m월} 품목별 증가율", div(bar)))
    fig = go.Figure()
    for i, n in enumerate(["총수출", "반도체", "자동차·부품", "석유제품", "화학제품"]):
        s = yoy[n].dropna()
        s = s[s.index >= "2019-01-01"]
        fig.add_trace(go.Scatter(x=s.index, y=s, name=n, line=dict(width=2.6 if n == "총수출" else 1.5, color=INK if n == "총수출" else PAL[i]),
                                 hovertemplate="%{y:.1f}%"))
    fig.add_hline(y=0, line=dict(color=LINE))
    fig.update_yaxes(ticksuffix="%")
    out.append(card("주력 품목 수출 증가율 추이", div(style(fig, 460))))
    return "".join(out)


# ── 5. 세계 무역 지도 ───────────────────────────────────────────────
def tab_trade():
    p = C.DATA / "trade_flows.csv"
    if not p.exists():
        return card("세계 무역", empty("무역 자료 없음"))
    t = pd.read_csv(p, encoding="utf-8-sig")
    t = t[t["from"].isin(C.TRADE) & t["to"].isin(C.TRADE)]
    vmax = t.usd.max()
    fig = go.Figure()
    views = {"주요 교역로 Top 25": t.nlargest(25, "usd")}
    for code in [410, 842, 156, 392, 276, 704, 484, 699]:
        views[f"{C.TRADE[code][0]}의 수출"] = t[t["from"] == code].nlargest(12, "usd")
    groups = []
    for vi, (lab, sub) in enumerate(views.items()):
        idx = []
        for _, r in sub.iterrows():
            a, b = C.TRADE[r["from"]], C.TRADE[r["to"]]
            w = 0.8 + 8 * math.sqrt(r.usd / vmax)
            txt = f"{a[0]} → {b[0]}<br>{r.usd / 1e8:,.0f}억 달러 ({int(r.year)})"
            fig.add_trace(go.Scattergeo(lon=[a[2], b[2]], lat=[a[1], b[1]], mode="lines+markers", visible=vi == 0,
                                        line=dict(width=w, color="rgba(31,79,209,.45)"),
                                        marker=dict(symbol="arrow", angleref="previous", size=[0, 8 + w * 1.3],
                                                    color="rgba(31,79,209,.9)"),
                                        text=[txt, txt], hovertemplate="%{text}<extra></extra>", showlegend=False))
            idx.append(len(fig.data) - 1)
        groups.append(idx)
    names = [v[0] for v in C.TRADE.values()]
    fig.add_trace(go.Scattergeo(lon=[v[2] for v in C.TRADE.values()], lat=[v[1] for v in C.TRADE.values()],
                                mode="markers+text", text=names, textposition="top center",
                                marker=dict(size=6, color=INK), textfont=dict(size=11, color=INK),
                                hoverinfo="skip", showlegend=False))
    n = len(fig.data)
    btns = []
    for vi, lab in enumerate(views):
        vis = [False] * n
        for i in groups[vi]:
            vis[i] = True
        vis[-1] = True
        btns.append(dict(label=lab, method="update", args=[{"visible": vis}]))
    fig.update_layout(updatemenus=[dict(buttons=btns, x=0, y=1.0, xanchor="left", yanchor="top",
                                        bgcolor="white", bordercolor=LINE, font=dict(size=13))])
    fig.update_geos(projection_type="natural earth", showland=True, landcolor="#eef1f5", showcountries=True,
                    countrycolor="white", showcoastlines=False, showframe=False, lataxis_range=[-45, 72],
                    bgcolor="white")
    style(fig, 560, legend=False, unified=False)
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0))
    yrs = sorted(t.year.unique())
    out = [card("국가 간 수출 흐름", div(fig),
                f"UN Comtrade 연간 상품 수출(보고국 기준, {', '.join(map(str, yrs))}년). 화살표 굵기 = 금액. "
                "왼쪽 위 메뉴로 국가를 고른다. 대만은 보고국이 아니라 상대국으로만 나온다. 30일마다 갱신.", wide=True)]
    kr = t[t["from"] == 410].nlargest(10, "usd")
    tot = kr.usd.sum()
    rows = "".join(f'<tr><th>{C.TRADE[r["to"]][0]}</th><td class="num">{r.usd / 1e8:,.0f}</td>'
                   f'<td><div class="hbar" style="width:{r.usd / kr.usd.max() * 100:.0f}%"></div></td></tr>'
                   for _, r in kr.iterrows())
    out.append(card("한국의 주요 수출 상대국 (억 달러)",
                    f'<div class="scroll"><table class="mini bars">{rows}</table></div>',
                    "위 지도에 포함된 18개국 기준."))
    imp = t[t["to"] == 410].nlargest(10, "usd")
    rows = "".join(f'<tr><th>{C.TRADE[r["from"]][0]}</th><td class="num">{r.usd / 1e8:,.0f}</td>'
                   f'<td><div class="hbar alt" style="width:{r.usd / imp.usd.max() * 100:.0f}%"></div></td></tr>'
                   for _, r in imp.iterrows())
    out.append(card("한국으로의 수출이 큰 나라 (억 달러)",
                    f'<div class="scroll"><table class="mini bars">{rows}</table></div>',
                    "상대국이 보고한 대한국 수출 = 사실상 한국의 수입."))
    return "".join(out)


# ── 6. 경제지표 ─────────────────────────────────────────────────────
def tab_macro(bls, fred):
    cpi = load("cpi", parse=False)
    gdp = load("gdp", parse=False)
    out = []
    if cpi is not None:
        if bls is not None:   # 미국은 BLS 가 OECD 보다 빠르다
            for k, n in [("헤드라인", "CPI"), ("근원", "근원 CPI")]:
                yoy = (bls[n].pct_change(12, fill_method=None) * 100).dropna()
                for d, v in yoy.items():
                    cpi.loc[d.strftime("%Y-%m"), f"미국|{k}"] = v
            cpi = cpi.sort_index()
        cpi = fresh_cols(cpi)
    if gdp is not None:
        gdp = fresh_cols(gdp)
        gdp.index = pd.PeriodIndex(gdp.index.str.replace("-", ""), freq="Q").to_timestamp(how="end").normalize()
    if cpi is not None and gdp is not None:
        areas = list(C.OECD_AREAS.values())
        rows = []
        for a in areas:
            def lastv(df, col):
                if col not in df:
                    return "–", ""
                s = df[col].dropna()
                return (f"{s.iloc[-1]:.1f}%", s.index[-1]) if len(s) else ("–", "")
            g1, gq = lastv(gdp, f"{a}|전기비")
            gq = f"{gq.year}Q{gq.quarter}" if gq != "" else ""
            gy, _ = lastv(gdp, f"{a}|전년비")
            ch, cm = lastv(cpi, f"{a}|헤드라인")
            cc, _ = lastv(cpi, f"{a}|근원")
            rows.append(f"<tr><th>{a}</th><td>{g1}</td><td>{gy}</td><td class='dt'>{gq}</td>"
                        f"<td>{ch}</td><td>{cc}</td><td class='dt'>{cm}</td></tr>")
        out.append(card("주요국 성장·물가 한눈에",
                        '<div class="scroll"><table class="perf"><thead><tr><th></th><th>GDP 전기비</th><th>GDP 전년비</th>'
                        '<th>분기</th><th>CPI 헤드라인</th><th>CPI 근원</th><th>월</th></tr></thead><tbody>'
                        + "".join(rows) + "</tbody></table></div>",
                        "OECD 집계. GDP 실질·계절조정, 전기비는 연율 아님. 근원 = 식품·에너지 제외. 유로존은 HICP.", wide=True))
        for kind in ["헤드라인", "근원"]:
            fig = go.Figure()
            for i, a in enumerate(areas):
                col = f"{a}|{kind}"
                if col in cpi:
                    s = cpi[col].dropna()
                    s = s[s.index >= "2019-01"]
                    fig.add_trace(go.Scatter(x=pd.to_datetime(s.index), y=s, name=a, hovertemplate="%{y:.1f}%",
                                             line=dict(width=2.6 if a in ("미국", "한국") else 1.3, color=PAL[i])))
            fig.add_hline(y=2, line=dict(color=MUTE, dash="dot", width=1))
            fig.update_yaxes(ticksuffix="%")
            out.append(card(f"CPI {kind} (전년동월비)", div(style(fig, 400))))
        fig = go.Figure()
        for i, a in enumerate(areas):
            col = f"{a}|전년비"
            if col in gdp:
                s = gdp[col].dropna()
                s = s[s.index >= "2022-01-01"]
                fig.add_trace(go.Scatter(x=s.index, y=s, name=a, mode="lines+markers", hovertemplate="%{y:.1f}%",
                                         marker=dict(size=4), line=dict(width=2.6 if a in ("미국", "한국") else 1.3, color=PAL[i])))
        fig.update_yaxes(ticksuffix="%")
        out.append(card("실질 GDP 성장률 (전년동기비)", div(style(fig, 400))))
        fig = go.Figure()
        lastq = [c for c in gdp.columns if c.endswith("|전기비")]
        lq = gdp[lastq].dropna(how="all").tail(4)
        for qi, (q, r) in enumerate(lq.iterrows()):
            fig.add_trace(go.Bar(x=[c.split("|")[0] for c in lastq], y=r.values, name=f"{q.year}Q{q.quarter}",
                                 marker_color=["#c9d3ea", "#9db0dd", "#6584cf", ACC][qi], hovertemplate="%{y:.2f}%"))
        fig.update_yaxes(ticksuffix="%")
        out.append(card("최근 4개 분기 GDP 전기비", div(style(fig, 400))))
    if bls is not None:
        b = bls.copy()
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        for i, n in enumerate(["CPI", "근원 CPI"]):
            fig.add_trace(go.Bar(x=b.index, y=b[n].pct_change(fill_method=None) * 100, name=f"{n} 전월비(우)",
                                 marker_color=["rgba(31,79,209,.35)", "rgba(228,87,46,.35)"][i], hovertemplate="%{y:.2f}%"),
                          secondary_y=True)
        for i, n in enumerate(["CPI", "근원 CPI"]):
            fig.add_trace(go.Scatter(x=b.index, y=b[n].pct_change(12, fill_method=None) * 100, name=f"{n} 전년비",
                                     line=dict(width=2.4, color=PAL[i]), hovertemplate="%{y:.2f}%"))
        fig.update_layout(xaxis=dict(range=["2021-01-01", b.index.max() + pd.Timedelta(days=20)]), barmode="group")
        fig.update_yaxes(ticksuffix="%")
        fig.update_yaxes(showgrid=False, secondary_y=True)
        out.append(card("미국 CPI", div(style(fig, 400)), "BLS, 계절조정."))
        fig = go.Figure()
        for i, n in enumerate(["PPI(최종수요)", "근원 PPI"]):
            fig.add_trace(go.Scatter(x=b.index, y=b[n].pct_change(12, fill_method=None) * 100, name=f"{n} 전년비",
                                     line=dict(width=2.2, color=PAL[i]), hovertemplate="%{y:.2f}%"))
        if fred is not None and "PCE" in fred:
            for i, n in enumerate(["PCE", "근원 PCE"]):
                s = fred[n].dropna()
                fig.add_trace(go.Scatter(x=s.index, y=s.pct_change(12, fill_method=None) * 100, name=f"{n} 전년비",
                                         line=dict(width=2.2, color=PAL[i + 2], dash="dot"), hovertemplate="%{y:.2f}%"))
        fig.update_layout(xaxis=dict(range=["2021-01-01", b.index.max() + pd.Timedelta(days=20)]))
        fig.update_yaxes(ticksuffix="%")
        note = "PPI: BLS 최종수요, 근원은 식품·에너지 제외."
        note += " PCE: FRED." if fred is not None and "PCE" in fred else " PCE는 FRED 키를 넣으면 같이 그려진다."
        out.append(card("미국 PPI · PCE", div(style(fig, 400)), note))
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        nfp = b["비농업 고용"].diff()
        nfp = nfp[nfp.index >= "2022-01-01"]
        fig.add_trace(go.Bar(x=nfp.index, y=nfp, name="비농업 고용 증감(천명)", marker_color="rgba(31,79,209,.55)",
                             hovertemplate="%{y:,.0f}천명"))
        u = b["실업률"][b.index >= "2022-01-01"]
        fig.add_trace(go.Scatter(x=u.index, y=u, name="실업률(우)", line=dict(color=UP, width=2.2), hovertemplate="%{y:.1f}%"),
                      secondary_y=True)
        fig.update_yaxes(ticksuffix="%", secondary_y=True, showgrid=False)
        out.append(card("미국 고용", div(style(fig, 400)), "BLS. 막대 = 전월 대비 취업자 증감."))
    ism = pd.read_csv(C.MANUAL / "ism.csv", encoding="utf-8-sig") if (C.MANUAL / "ism.csv").exists() else None
    if ism is not None and len(ism):
        ism["date"] = pd.to_datetime(ism["date"])
        fig = go.Figure()
        for i, n in enumerate(["제조업", "서비스업"]):
            fig.add_trace(go.Scatter(x=ism["date"], y=ism[n], name=n, mode="lines+markers", line=dict(color=PAL[i])))
        fig.add_hline(y=50, line=dict(color=MUTE, dash="dot"))
        out.append(card("미국 ISM PMI", div(style(fig, 400)), "수동 입력 (manual/ism.csv)."))
    else:
        out.append(card("미국 ISM PMI", empty("ISM 은 무료 API 가 없고 사이트가 자동 접근을 막는다.<br>"
                                              "매월 1영업일 발표 후 <code>manual/ism.csv</code> 에 "
                                              "<code>2026-11-01,48.4,52.0</code> 처럼 한 줄 추가하면 그려진다.")))
    return "".join(out)


# ── 7. 뉴스 ─────────────────────────────────────────────────────────
def news_list(items, n=12):
    lis = []
    for it in items[:n]:
        meta = " · ".join(x for x in [it.get("source", ""), it.get("time", "")[5:]] if x)
        lis.append(f'<li><a href="{html.escape(it["link"], quote=True)}" target="_blank" rel="noopener">'
                   f'{html.escape(it["title"])}</a><span>{html.escape(meta)}</span></li>')
    return f'<ul class="news">{"".join(lis)}</ul>'


def tab_news():
    p = C.DATA / "news.json"
    if not p.exists():
        return card("뉴스", empty("뉴스 자료 없음"))
    d = json.loads(p.read_text(encoding="utf-8"))
    out = [card(k, news_list(v)) for k, v in d["sections"].items()]
    out += [card(k, news_list(v, 8), "공식 발표·영문 매체") for k, v in d["feeds"].items()]
    return "".join(out)


def tab_status():
    p = C.DATA / "status.json"
    st = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    rows = "".join(f'<tr><td class="{"ok" if v["ok"] else "bad"}">{"정상" if v["ok"] else "실패"}</td>'
                   f'<th>{html.escape(k)}</th><td>{html.escape(v["msg"])}</td></tr>'
                   for k, v in st.items() if not k.startswith("_"))
    keys = ("<p>ECOS 키: " + ("등록됨" if C.ECOS_KEY != "sample" else "<b>sample 사용 중</b> (10건씩만 조회, 국고채는 최근 2년만)")
            + " · FRED 키: " + ("등록됨" if C.FRED_KEY else "<b>없음</b> (PCE, 미 2년물 빠짐)") + "</p>")
    return card("데이터 소스 상태", f'<div class="scroll"><table class="mini status">{rows}</table></div>' + keys,
                "실패한 소스는 이전에 받아 둔 파일로 그려진다.", wide=True)


CSS = """
:root{--ink:#14181f;--mute:#6b7280;--line:#e3e7ed;--acc:#1f4fd1;--up:#d6332f;--dn:#1f5fd1}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:#fff;color:var(--ink);font:15px/1.5 Pretendard,'Noto Sans KR','Malgun Gothic',sans-serif;overflow-x:clip}
header{padding:28px max(4vw,16px) 8px;display:flex;flex-wrap:wrap;gap:8px 24px;align-items:end;justify-content:space-between}
h1{font-size:34px;line-height:1.1;letter-spacing:-.02em;margin:0}
.upd{color:var(--mute);font-size:13px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:0;margin:16px max(4vw,16px) 0;border-top:2px solid var(--ink);border-bottom:1px solid var(--line)}
.kpi{padding:10px 12px;border-right:1px solid var(--line);display:flex;flex-direction:column}
.kpi span{font-size:12.5px;color:var(--mute)}.kpi b{font-size:20px;font-variant-numeric:tabular-nums;letter-spacing:-.01em}.kpi em{font-style:normal;font-size:13px;font-variant-numeric:tabular-nums}
nav{position:sticky;top:0;z-index:5;background:#fff;border-bottom:1px solid var(--line);padding:0 max(4vw,16px);display:flex;gap:4px;overflow-x:auto}
nav button{font:inherit;font-size:15px;background:none;border:0;border-bottom:3px solid transparent;padding:13px 12px 10px;cursor:pointer;color:var(--mute);white-space:nowrap}
nav button:hover{color:var(--ink)}nav button.on{color:var(--ink);border-color:var(--acc);font-weight:700}
main{padding:20px max(4vw,16px) 48px}
.tab{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
.tab[hidden]{display:none!important}
.card{border-top:1px solid var(--ink);padding-top:10px}
.card.wide{grid-column:1/-1}
.card h3{font-size:17px;margin:0 0 6px;letter-spacing:-.01em}
.note{color:var(--mute);font-size:12.5px;margin:6px 0 0}
.empty{background:#f6f7f9;padding:22px;color:#3b4250;font-size:14px;line-height:1.7}
code{background:#eef1f5;padding:1px 5px;font-size:12.5px}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
.perf th,.perf td{padding:7px 10px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
.perf thead th{font-size:12.5px;color:var(--mute);font-weight:500;border-bottom:1px solid var(--ink)}
.perf tbody th{text-align:left;font-weight:600}
.num{font-weight:600}.dt{color:var(--mute);font-size:12.5px}
.up{color:var(--up)}.dn{color:var(--dn)}
.mini th,.mini td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right;font-size:13.5px;white-space:nowrap}
.mini th{text-align:left;font-weight:600}
.bars td:last-child{width:60%}.hbar{height:12px;background:var(--acc)}.hbar.alt{background:#e4572e}
.status td,.status th{text-align:left;white-space:normal}.ok{color:#17803d;font-weight:700}.bad{color:var(--up);font-weight:700}
.news{list-style:none;margin:0;padding:0}
.news li{padding:8px 0;border-bottom:1px solid var(--line);display:flex;flex-direction:column;gap:2px}
.news a{color:var(--ink);text-decoration:none;font-size:14.5px;line-height:1.4}.news a:hover{color:var(--acc);text-decoration:underline}
.news span{color:var(--mute);font-size:12px}
#tab-news{grid-template-columns:repeat(3,minmax(0,1fr))}
@media(max-width:1100px){#tab-news{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:760px){.tab,#tab-news{grid-template-columns:minmax(0,1fr)}h1{font-size:28px}}
"""

JS = """
const btns=[...document.querySelectorAll('nav button')];
function show(id){btns.forEach(b=>b.classList.toggle('on',b.dataset.t===id));
 document.querySelectorAll('.tab').forEach(t=>t.hidden=t.id!=='tab-'+id);
 document.querySelectorAll('#tab-'+id+' .js-plotly-plot').forEach(g=>Plotly.Plots.resize(g));
 history.replaceState(null,'','#'+id);}
btns.forEach(b=>b.onclick=()=>show(b.dataset.t));
show(btns.some(b=>'#'+b.dataset.t===location.hash)?location.hash.slice(1):btns[0].dataset.t);
"""


def timely_policy(pol, kr, fred):
    """BIS 정책금리는 몇 주 늦게 갱신된다. 한은은 ECOS 일별, 연준은 FRED 목표범위 중간값으로 덮어쓴다."""
    if pol is None:
        return pol
    pol = pol.copy()
    over = {}
    if kr is not None and "한은 기준금리" in kr:
        over["한국은행"] = kr["한은 기준금리"].dropna()
    if fred is not None and {"연준 상단", "연준 하단"} <= set(fred.columns):
        f = fred[["연준 상단", "연준 하단"]].dropna()
        over["미국 연준"] = f.mean(axis=1)
    for col, s in over.items():
        if len(s):
            idx = pol.index.union(s.index)
            base = pol[col].reindex(idx).ffill() if col in pol else pd.Series(index=idx, dtype=float)
            newer = s.reindex(idx).ffill()
            pol = pol.reindex(idx)
            pol[col] = newer.where(idx >= s.index.min(), base)   # 겹치는 구간부터는 더 빠른 출처를 쓴다
    return pol


def main():
    mkt = load("market")
    kr = load("kr_rates")
    pol = load("policy_rates")
    bls = load("us_bls")
    fred = load("us_fred")
    pol = timely_policy(pol, kr, fred)
    st = json.loads((C.DATA / "status.json").read_text(encoding="utf-8")) if (C.DATA / "status.json").exists() else {}
    tabs = [("news", "뉴스", tab_news()), ("eq", "증시", tab_equity(mkt)), ("rates", "금리·점도표", tab_rates(mkt, kr, pol, fred)),
            ("fx", "환율·원자재", tab_fx(mkt)), ("exp", "한국 수출", tab_exports()), ("trade", "세계 무역", tab_trade()),
            ("macro", "경제지표", tab_macro(bls, fred)), ("status", "데이터 상태", tab_status())]
    bad = sum(1 for k, v in st.items() if not k.startswith("_") and not v["ok"])
    nav = "".join(f'<button data-t="{k}">{n}{" ⚠" if k == "status" and bad else ""}</button>' for k, n, _ in tabs)
    body = "".join(f'<div class="tab" id="tab-{k}" hidden>{b}</div>' for k, _, b in tabs)
    js_path = C.ROOT / "assets" / "plotly.min.js"
    js_path.parent.mkdir(exist_ok=True)
    if not js_path.exists() or plotly.__version__ not in js_path.read_text(encoding="utf-8")[:400]:
        js_path.write_text(plotly.offline.get_plotlyjs(), encoding="utf-8")
    page = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>매크로 대시보드</title>
<link rel="preconnect" href="https://cdn.jsdelivr.net">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css">
<style>{CSS}</style><script src="assets/plotly.min.js"></script></head><body>
<header><h1>매크로 대시보드</h1><div class="upd">마지막 갱신 {st.get("_updated", "-")} · 소스 {len(st) - 1}개 중 {len(st) - 1 - bad}개 정상</div></header>
{kpis(mkt, kr, pol)}
<nav>{nav}</nav><main>{body}</main><script>{JS}</script></body></html>"""
    C.OUT.write_text(page, encoding="utf-8")
    print(f"저장: {C.OUT} ({C.OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
