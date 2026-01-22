import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import date

st.set_page_config(page_title="날씨 비교 대시보드", layout="wide")

# ---------- Helpers ----------
@st.cache_data(show_spinner=False)
def load_weather_csv(file_like=None) -> pd.DataFrame:
    """
    Load CSV with columns:
      날짜, 지점, 평균기온(℃), 최저기온(℃), 최고기온(℃)

    We try a few common encodings (no extra dependency needed).
    """
    encodings_to_try = ["utf-8-sig", "cp949", "euc-kr", "latin1"]
    last_err = None

    if file_like is None:
        for enc in encodings_to_try:
            try:
                return pd.read_csv("weather.csv", encoding=enc)
            except Exception as e:
                last_err = e
        raise last_err

    for enc in encodings_to_try:
        try:
            file_like.seek(0)
            return pd.read_csv(file_like, encoding=enc)
        except Exception as e:
            last_err = e
    raise last_err


def clean_weather_df(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [c.strip() for c in df.columns]

    required = ["날짜", "지점", "평균기온(℃)", "최저기온(℃)", "최고기온(℃)"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"필수 컬럼이 없습니다: {missing}\n현재 컬럼: {list(df.columns)}")

    # 탭/공백 제거 후 날짜 파싱
    df["날짜"] = df["날짜"].astype(str).str.strip()
    df["날짜_dt"] = pd.to_datetime(df["날짜"], errors="coerce")

    # 숫자형 변환
    for c in ["지점", "평균기온(℃)", "최저기온(℃)", "최고기온(℃)"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    df = df.dropna(subset=["날짜_dt"]).sort_values("날짜_dt")

    df["연도"] = df["날짜_dt"].dt.year
    df["MM-DD"] = df["날짜_dt"].dt.strftime("%m-%d")
    return df


def compare_to_same_day(df: pd.DataFrame, target_dt: pd.Timestamp, station: float | None = None):
    target_mmdd = target_dt.strftime("%m-%d")
    dff = df[df["MM-DD"] == target_mmdd].copy()

    if station is not None and pd.notna(station):
        dff = dff[dff["지점"] == station].copy()

    if dff.empty:
        return None, None, None

    target_rows = dff[dff["날짜_dt"] == target_dt].copy()
    baseline = dff[dff["연도"] != target_dt.year].copy()  # 같은 월-일의 다른 연도들

    return target_rows, baseline, dff


def metric_summary(target_value: float, baseline_series: pd.Series):
    s = baseline_series.dropna()
    if s.empty or pd.isna(target_value):
        return None

    mean = float(s.mean())
    median = float(s.median())
    p10 = float(s.quantile(0.10))
    p90 = float(s.quantile(0.90))
    pct = float((s < target_value).mean() * 100.0)  # 경험적 백분위

    return {
        "target": float(target_value),
        "mean": mean,
        "median": median,
        "p10": p10,
        "p90": p90,
        "diff_vs_mean": float(target_value - mean),
        "percentile": pct,
        "n": int(s.shape[0]),
    }


# ---------- UI ----------
st.title("📊 같은 날짜(월-일) 기준 온도 비교 (Plotly 인터랙티브)")

with st.sidebar:
    st.header("데이터")
    uploaded = st.file_uploader("같은 형식의 CSV 업로드 (선택)", type=["csv"])
    st.caption("업로드가 없으면 기본 탑재된 weather.csv를 사용합니다.")
    st.divider()
    st.header("비교 설정")

try:
    raw = load_weather_csv(uploaded)
    df = clean_weather_df(raw)
except Exception as e:
    st.error(f"데이터 로딩/정제 오류:\n\n{e}")
    st.stop()

stations = sorted([s for s in df["지점"].dropna().unique().tolist()])
station_choice = None

with st.sidebar:
    if len(stations) > 1:
        station_choice = st.selectbox("지점 선택", options=stations)
    elif len(stations) == 1:
        station_choice = stations[0]
        st.write(f"지점: **{station_choice}**")

dff_station = df[df["지점"] == station_choice].copy() if station_choice is not None else df
latest_dt = dff_station["날짜_dt"].max()

with st.sidebar:
    target_date = st.date_input(
        "기준 날짜 선택 (미지정 시 최근 데이터)",
        value=latest_dt.date() if pd.notna(latest_dt) else date.today(),
        min_value=dff_station["날짜_dt"].min().date(),
        max_value=dff_station["날짜_dt"].max().date(),
    )

target_dt = pd.to_datetime(target_date)

target_rows, baseline, same_day_all_years = compare_to_same_day(df, target_dt, station_choice)

if target_rows is None or target_rows.empty:
    st.warning("선택한 날짜의 데이터가 없습니다. 다른 날짜를 선택해 주세요.")
    st.stop()

if baseline is None or baseline.empty:
    st.info("같은 월-일의 과거(다른 연도) 데이터가 부족해서 비교 통계를 만들 수 없습니다.")
    st.stop()

# (여러 행일 수 있으므로 평균으로 대표값)
avg_t = float(target_rows["평균기온(℃)"].mean(skipna=True))
min_t = float(target_rows["최저기온(℃)"].mean(skipna=True))
max_t = float(target_rows["최고기온(℃)"].mean(skipna=True))

avg_sum = metric_summary(avg_t, baseline["평균기온(℃)"])
min_sum = metric_summary(min_t, baseline["최저기온(℃)"])
max_sum = metric_summary(max_t, baseline["최고기온(℃)"])

st.subheader(f"🗓️ {target_dt.date()}  |  비교 기준: {target_dt.strftime('%m-%d')} (같은 월-일의 다른 연도들과 비교)")

c1, c2, c3 = st.columns(3)

def kpi(col, title, summ):
    if summ is None:
        col.metric(title, "N/A", "N/A")
        return
    col.metric(title, f"{summ['target']:.1f}℃", f"{summ['diff_vs_mean']:+.1f}℃ (과거 평균 대비)")
    col.caption(f"기록 {summ['n']}개 기준 | 과거 평균 {summ['mean']:.1f}℃ | 백분위 {summ['percentile']:.0f}")

kpi(c1, "평균기온", avg_sum)
kpi(c2, "최저기온", min_sum)
kpi(c3, "최고기온", max_sum)

st.divider()

# ---------- Plotly charts ----------
plot_df = same_day_all_years.copy()
if station_choice is not None:
    plot_df = plot_df[plot_df["지점"] == station_choice].copy()

plot_df["선택여부"] = plot_df["날짜_dt"].dt.date == target_dt.date()

left, right = st.columns([1.2, 1])

with left:
    st.markdown("### 📈 같은 날짜의 연도별 변화")
    metric = st.selectbox("지표", ["평균기온(℃)", "최저기온(℃)", "최고기온(℃)"], index=0)

    fig = px.line(
        plot_df.sort_values("연도"),
        x="연도",
        y=metric,
        markers=True,
        hover_data=["날짜", "지점"],
        title=f"{target_dt.strftime('%m-%d')} 연도별 {metric}",
    )

    # 선택 연도 강조
    highlight = plot_df[plot_df["선택여부"]]
    if not highlight.empty:
        fig_h = px.scatter(highlight, x="연도", y=metric, hover_data=["날짜", "지점"])
        for tr in fig_h.data:
            fig.add_trace(tr)

    st.plotly_chart(fig, use_container_width=True)

with right:
    st.markdown("### 📊 과거 분포에서 위치")
    hist = px.histogram(
        baseline,
        x=metric,
        nbins=20,
        title=f"과거(다른 연도) {target_dt.strftime('%m-%d')} 분포",
    )

    target_val = avg_t if metric == "평균기온(℃)" else (min_t if metric == "최저기온(℃)" else max_t)
    hist.add_vline(x=target_val, line_width=2)
    st.plotly_chart(hist, use_container_width=True)

with st.expander("데이터 미리보기"):
    st.dataframe(dff_station[["날짜_dt", "지점", "평균기온(℃)", "최저기온(℃)", "최고기온(℃)"]].tail(200))