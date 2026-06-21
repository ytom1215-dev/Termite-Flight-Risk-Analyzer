import streamlit as st
import pandas as pd
import requests
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# ページ設定
st.set_page_config(page_title="Termite Swarm Predictor", layout="wide", initial_sidebar_state="expanded")

st.title("🐜 Termite Swarm Predictor (気象＆シロアリ群飛予測)")
st.markdown("""
過去の気象データと予報から、羽アリ（イエシロアリ等）が一斉に飛び立つ気象条件を満たした日時を特定します。
左側のサイドバーで条件を微調整し、過去の「大発生日」の気象傾向を分析しましょう。
""")

# ==========================
# サイドバー（設定・しきい値チューニング）
# ==========================
with st.sidebar:
    st.header("⚙️ 検索・条件設定")
    
    st.subheader("1. 地点設定")
    st.caption("デフォルトは西之表市の中心部です")
    lat = st.number_input("緯度 (Latitude)", value=30.7333, format="%.4f")
    lon = st.number_input("経度 (Longitude)", value=131.0000, format="%.4f")

    st.subheader("2. 期間設定")
    past_days = st.slider("過去の取得日数", min_value=1, max_value=60, value=30, step=1, help="Open-Meteoは最大92日前まで取得可能です")
    forecast_days = st.slider("予報の取得日数", min_value=1, max_value=14, value=3, step=1)

    st.subheader("3. 警戒条件チューニング")
    st.caption("群飛アラートを出すしきい値を設定します")
    threshold_temp = st.slider("最低気温 (℃)", min_value=20.0, max_value=35.0, value=25.0, step=0.5)
    threshold_hum = st.slider("最低湿度 (%)", min_value=50, max_value=100, value=80, step=1)
    threshold_wind = st.slider("最大風速 (m/s)", min_value=1.0, max_value=10.0, value=5.0, step=0.5)
    threshold_rain = st.slider("最大降水量 (mm)", min_value=0.0, max_value=10.0, value=0.0, step=0.5, help="雨が降っていると飛べないため、通常は0.0mmを指定します")

# ==========================
# データ取得関数
# ==========================
@st.cache_data(ttl=3600)
def fetch_weather_data(latitude, longitude, past, forecast):
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation",
        "timezone": "Asia/Tokyo",
        "past_days": past,
        "forecast_days": forecast,
        "wind_speed_unit": "ms"
    }
    
    response = requests.get(url, params=params)
    response.raise_for_status()
    data = response.json()
    
    df = pd.DataFrame(data["hourly"])
    df["time"] = pd.to_datetime(df["time"])
    df = df.rename(columns={
        "temperature_2m": "気温(℃)",
        "relative_humidity_2m": "湿度(%)",
        "wind_speed_10m": "風速(m/s)",
        "precipitation": "降水量(mm)"
    })
    return df

# ==========================
# メイン処理・UI描画
# ==========================
try:
    with st.spinner("気象データを取得・解析中..."):
        df = fetch_weather_data(lat, lon, past_days, forecast_days)

    # ユーザーが設定したしきい値で判定（降水量の条件を追加）
    df["警戒アラート"] = (
        (df["気温(℃)"] >= threshold_temp) & 
        (df["湿度(%)"] >= threshold_hum) & 
        (df["風速(m/s)"] <= threshold_wind) & 
        (df["降水量(mm)"] <= threshold_rain)
    )
    
    # 日付列を追加
    df['日付'] = df['time'].dt.date

    # --- セクション1: サマリーと日別ヒートマップ ---
    st.header("📊 リスクのあった日を特定する (日別集計)")
    
    # 日付ごとの警戒時間数をカウント
    daily_summary = df.groupby('日付')['警戒アラート'].sum().reset_index()
    daily_summary = daily_summary.rename(columns={'警戒アラート': '条件合致回数(時間)'})
    
    col_sum1, col_sum2 = st.columns([1, 2])
    
    with col_sum1:
        total_alerts = daily_summary['条件合致回数(時間)'].sum()
        st.metric(label="期間内の総警戒時間数", value=f"{total_alerts} 時間")
        
        # リスクのあった日を抽出
        high_risk_days = daily_summary[daily_summary['条件合致回数(時間)'] > 0].sort_values(by='条件合致回数(時間)', ascending=False)
        
        if not high_risk_days.empty:
            st.write("▼ リスクが高かった日（ワースト5）")
            st.dataframe(high_risk_days.head(5), hide_index=True)
        else:
            st.success("指定期間内・指定条件での群飛リスクはありませんでした。")

    with col_sum2:
        # 日別の棒グラフ
        fig_bar = go.Figure(data=[
            go.Bar(
                x=daily_summary['日付'], 
                y=daily_summary['条件合致回数(時間)'],
                marker_color='tomato'
            )
        ])
        fig_bar.update_layout(
            title="日別の群飛リスク度（条件を満たした時間数）",
            xaxis_title="日付",
            yaxis_title="合致時間数",
            height=300,
            margin=dict(l=20, r=20, t=40, b=20)
        )
        st.plotly_chart(fig_bar, use_container_width=True)

    st.markdown("---")

    # --- セクション2: 特定日の詳細分析 ---
    st.header("🔍 特定日の詳細グラフ (時間単位)")
    st.markdown("上の日別グラフでアタリをつけた「大発生日」を選択し、その日の気象推移を確認します。")

    # 日付選択のドロップダウン
    available_dates = sorted(list(df['日付'].unique()))
    
    # デフォルトの日付を選択（もし6/8が含まれていればそれを、なければ直近の日付）
    default_date_idx = len(available_dates) - 1 
    target_date_str = pd.to_datetime("2026-06-08").date()
    if target_date_str in available_dates:
        default_date_idx = available_dates.index(target_date_str)

    selected_date = st.selectbox("詳細を表示する日付を選択してください", available_dates, index=default_date_idx)
    
    # 選択された日だけのデータに絞り込む
    detail_df = df[df['日付'] == selected_date].copy()
    alert_df_detail = detail_df[detail_df["警戒アラート"]]

    # 2軸グラフの作成
    fig_detail = make_subplots(specs=[[{"secondary_y": True}]])

    # 気温
    fig_detail.add_trace(
        go.Scatter(x=detail_df["time"], y=detail_df["気温(℃)"], name="気温(℃)", line=dict(color="orange", width=3)),
        secondary_y=False,
    )
    # 湿度
    fig_detail.add_trace(
        go.Scatter(x=detail_df["time"], y=detail_df["湿度(%)"], name="湿度(%)", line=dict(color="royalblue", width=2)),
        secondary_y=False,
    )
    # 風速（右軸）
    fig_detail.add_trace(
        go.Scatter(x=detail_df["time"], y=detail_df["風速(m/s)"], name="風速(m/s)", line=dict(color="gray", dash="dot")),
        secondary_y=True,
    )
    # 降水量（右軸に薄い棒グラフで表示）
    fig_detail.add_trace(
        go.Bar(x=detail_df["time"], y=detail_df["降水量(mm)"], name="降水量(mm)", marker_color="aqua", opacity=0.4),
        secondary_y=True,
    )

    # アラートのハイライト
    if not alert_df_detail.empty:
        fig_detail.add_trace(
            go.Scatter(
                x=alert_df_detail["time"], 
                y=alert_df_detail["気温(℃)"], 
                mode="markers", 
                name="⚠️ 警戒時間帯",
                marker=dict(color="red", size=14, symbol="circle-open", line=dict(width=3))
            ),
            secondary_y=False,
        )

    # グラフのレイアウト調整
    fig_detail.update_layout(
        title=f"{selected_date} の気象推移 (24時間)",
        height=500,
        hovermode="x unified",
        xaxis_title="時刻",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
    )
    fig_detail.update_yaxes(title_text="気温(℃) / 湿度(%)", secondary_y=False)
    
    # 右軸のスケール調整（風速と降水量があるため、最大値を少し余裕を持たせる）
    max_wind_or_rain = max(detail_df["風速(m/s)"].max(), detail_df["降水量(mm)"].max())
    fig_detail.update_yaxes(title_text="風速(m/s) / 降水量(mm)", secondary_y=True, range=[0, max(10, max_wind_or_rain + 2)])

    st.plotly_chart(fig_detail, use_container_width=True)

    # 生データ表示
    with st.expander("📝 この日の詳細データテーブルを表示"):
        # 降水量も含めて表示
        display_df = detail_df[['time', '気温(℃)', '湿度(%)', '風速(m/s)', '降水量(mm)', '警戒アラート']].copy()
        display_df['time'] = display_df['time'].dt.strftime('%H:%M')
        display_df = display_df.set_index('time')
        st.dataframe(display_df.style.apply(lambda x: ['background: #ffcccc' if v else '' for v in x], subset=['警戒アラート']), use_container_width=True)

except Exception as e:
    st.error(f"データの取得または処理中にエラーが発生しました: {e}")
