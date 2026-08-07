"""
utils.py  v4
────────────
変更点:
  ・monthly_bar の cornerradius を正しいプロパティに修正
  ・ph_line_chart の X軸を「日付」単位（MM/DD）に統一
  ・dpd_line_chart の X軸も同様に修正
  ・product_search_select / exponent_input はそのまま継続
"""

import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
import pandas as pd
from datetime import date, timedelta


# ============================================================
#  CSS
# ============================================================
def inject_custom_css() -> None:
    st.markdown("""
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@300;400;500;700&family=JetBrains+Mono:wght@400;600&display=swap');
      html,body,[class*="css"]{font-family:'Noto Sans JP',sans-serif!important;}
      /* ログイン画面で隠したサイドバーを確実に復元する */
      [data-testid="stSidebar"] {
          width: unset !important;
          min-width: unset !important;
          overflow: unset !important;
          visibility: visible !important;
          display: block !important;
      }
      [data-testid="stSidebar"] { background:#fff!important; border-right:1px solid #e5e7eb; }

      .stButton>button{
        width:100%;padding:11px 18px;font-size:13.5px;font-weight:600;
        border-radius:8px;transition:all .15s;
        font-family:'Noto Sans JP',sans-serif!important;
      }
      .stButton>button:hover{transform:translateY(-1px);box-shadow:0 4px 14px rgba(0,0,0,.12);}
      .stButton>button[kind="primary"]{background:#1a6ef5!important;color:#fff!important;border:none!important;}
      .stButton>button[kind="primary"]:hover{background:#1254c0!important;}

      [data-testid="metric-container"]{
        background:#fff;border:1px solid #e5e7eb;border-radius:12px;
        padding:16px!important;box-shadow:0 1px 4px rgba(0,0,0,.06);
      }

      .stTabs [data-baseweb="tab-list"]{gap:2px;border-bottom:2px solid #e5e7eb;background:transparent;}
      .stTabs [data-baseweb="tab"]{
        background:transparent!important;border-radius:8px 8px 0 0;
        padding:9px 20px;font-size:13.5px;font-weight:500;color:#6b7280;
        border-bottom:2px solid transparent;margin-bottom:-2px;
      }
      .stTabs [aria-selected="true"]{
        color:#1a6ef5!important;border-bottom:2px solid #1a6ef5!important;
        font-weight:700;background:transparent!important;
      }

      .stTextInput>div>input,.stNumberInput>div>input,
      .stDateInput>div>input,.stTimeInput>div>input{
        border-radius:8px!important;border:1.5px solid #d1d5db!important;
        font-size:14px!important;padding:10px 14px!important;
      }
      .stSelectbox [data-baseweb="select"]>div:first-child{
        border-radius:8px!important;border:1.5px solid #d1d5db!important;font-size:14px!important;
      }
      .stTextArea>div>textarea{
        border-radius:8px!important;border:1.5px solid #d1d5db!important;font-size:14px!important;
      }

      .deviation-warning{
        background:#fdecea;border:2px solid #e53935;border-radius:10px;
        padding:14px 18px;margin:8px 0;
        animation:blink-b 2s ease-in-out infinite;
      }
      @keyframes blink-b{
        0%,100%{border-color:#e53935;}50%{border-color:#ff8a80;}
      }
      .ok-box{background:#e6f7f2;border:1.5px solid #0d9e6e;border-radius:10px;padding:14px 18px;margin:8px 0;}
      .info-card{
        background:#fff;border:1px solid #e5e7eb;border-radius:12px;
        padding:20px;box-shadow:0 1px 4px rgba(0,0,0,.06);margin-bottom:16px;
      }
      .section-header{
        font-size:15px;font-weight:700;color:#111827;margin:20px 0 12px;
        padding-bottom:6px;border-bottom:2px solid #e5e7eb;
      }
      .stDownloadButton>button{
        background:#0d9e6e!important;color:#fff!important;border:none!important;font-weight:600!important;
      }
    </style>
    """, unsafe_allow_html=True)


# ============================================================
#  製品インクリメンタルサーチ
# ============================================================
def product_search_select(products: list[dict], key: str,
                           label: str = "製品名") -> dict | None:
    from database import get_product_display_names, find_product_by_display

    search = st.text_input(
        f"🔍 {label}検索",
        placeholder="例: つきこん、ダイス、しらたき",
        key=f"{key}_search"
    )
    filtered = products
    if search.strip():
        kw = search.strip().lower()
        filtered = [p for p in products
                    if kw in p["name"].lower() or kw in (p.get("weight","") or "")]
    if not filtered:
        st.warning("⚠️ 一致する製品が見つかりません")
        return None

    opts = ["── 選択してください ──"] + get_product_display_names(filtered)
    n    = len(filtered)
    hint = f"{n}件" if not search.strip() else f"{n}件ヒット"
    sel  = st.selectbox(f"製品を選択（{hint}）", opts, key=f"{key}_select")
    if sel == "── 選択してください ──":
        return None
    return find_product_by_display(sel, filtered)


# ============================================================
#  指数表記入力
# ============================================================
def exponent_input(label: str, key: str, default: str = "",
                   hint: str = "例: 10² / 3.0×10³ / ND / 陰性 / 検査なし") -> str:
    val = st.text_input(
        label, value=default, placeholder=hint, key=key,
        help="10² / 10³ / ND / <100 / 検査なし などが入力できます"
    )
    return val


# ============================================================
#  バリデーション
# ============================================================
def validate_not_empty(value: str, field: str) -> str | None:
    if not value or not str(value).strip():
        return f"「{field}」を入力してください"
    return None


def validate_ph(value: float) -> str | None:
    try:
        if not (0.0 <= float(value) <= 14.0):
            return "PH値は 0.0 〜 14.0 の範囲で入力してください"
    except (TypeError, ValueError):
        return "PH値は数値で入力してください"
    return None


def show_errors(errors: list[str]) -> None:
    for e in errors:
        st.error(f"❌ {e}")


# ============================================================
#  判定チェック
# ============================================================
def check_ph(val: float, ph_min: float = 10.5,
             ph_max: float = 12.5) -> tuple[bool, str]:
    if val < ph_min:
        return True,  f"⚠️ 下限（{ph_min}）を下回っています（{val:.1f}）"
    if val > ph_max:
        return True,  f"⚠️ 上限（{ph_max}）を超えています（{val:.1f}）"
    return False, f"✅ 基準範囲内（{ph_min} ≤ {val:.1f} ≤ {ph_max}）"


def check_dpd(val: float, dpd_min: float = 0.1) -> tuple[bool, str]:
    if val < dpd_min:
        return True,  f"⚠️ 下限（{dpd_min} mg/L）を下回っています（{val:.2f}）"
    return False, f"✅ 基準以上（{val:.2f} ≥ {dpd_min} mg/L）"


# ============================================================
#  日付フィルター
# ============================================================
def date_range_filter(key: str, default_days: int = 30) -> tuple[str, str]:
    c1, c2 = st.columns(2)
    with c1:
        d_from = st.date_input("📅 開始日",
                               value=date.today() - timedelta(days=default_days),
                               key=f"{key}_from")
    with c2:
        d_to = st.date_input("📅 終了日", value=date.today(), key=f"{key}_to")
    if d_from > d_to:
        st.warning("⚠️ 開始日が終了日より後になっています")
    return str(d_from), str(d_to)


# ============================================================
#  グラフ共通レイアウト
# ============================================================
def _base_layout(fig, height: int = 300, y_range=None,
                 x_dtick: str = None) -> None:
    kw = dict(
        height=height,
        margin=dict(l=10, r=10, t=20, b=10),
        plot_bgcolor="white",
        paper_bgcolor="white",
        font=dict(family="Noto Sans JP,sans-serif", size=11),
        xaxis=dict(
            showgrid=False,
            linecolor="#e5e7eb",
            # ★ X軸を日付単位に統一（時間軸の細かすぎる問題を修正）
            type="date",
            tickformat="%m/%d",       # "01/15" 形式で表示
            dtick="D1",               # 1日単位
        ),
        yaxis=dict(showgrid=True, gridcolor="#f3f4f6", linecolor="#e5e7eb"),
        showlegend=False,
        hovermode="x unified",
    )
    if y_range:
        kw["yaxis"]["range"] = y_range
    fig.update_layout(**kw)


# ============================================================
#  PH 推移グラフ
# ============================================================
def ph_line_chart(data: list, ph_min: float = 10.5,
                  ph_max: float = 12.5, height: int = 300) -> None:
    if not data:
        st.info("📊 データが蓄積されるとグラフが表示されます")
        return
    df = pd.DataFrame(data).dropna(subset=["avg_ph"])
    if df.empty:
        return

    fig = go.Figure()

    # 合格帯
    fig.add_hrect(y0=ph_min, y1=ph_max,
                  fillcolor="rgba(13,158,110,.06)", line_width=0,
                  annotation_text="合格範囲",
                  annotation_font_size=10, annotation_font_color="#0d9e6e")

    colors = ["#e53935" if (v < ph_min or v > ph_max) else "#1a6ef5"
              for v in df["avg_ph"]]
    fig.add_trace(go.Scatter(
        x=df["record_date"],
        y=df["avg_ph"],
        mode="lines+markers",
        line=dict(color="#1a6ef5", width=2.5, shape="spline"),
        marker=dict(color=colors, size=8,
                    line=dict(color="white", width=1.5)),
        hovertemplate="日付: %{x|%Y-%m-%d}<br>PH: %{y:.2f}<extra></extra>",
    ))
    fig.add_hline(y=ph_max, line_dash="dash",
                  line_color="rgba(229,57,53,.5)", line_width=1.5,
                  annotation_text=f"上限 {ph_max}", annotation_font_size=9)
    fig.add_hline(y=ph_min, line_dash="dash",
                  line_color="rgba(229,57,53,.5)", line_width=1.5,
                  annotation_text=f"下限 {ph_min}", annotation_font_size=9)

    _base_layout(fig, height=height,
                 y_range=[max(0, ph_min - 2), min(14, ph_max + 2)])
    st.plotly_chart(fig, width='stretch')


# ============================================================
#  DPD 推移グラフ
# ============================================================
def dpd_line_chart(data: list, dpd_min: float = 0.1,
                   height: int = 280) -> None:
    if not data:
        st.info("📊 データが蓄積されるとグラフが表示されます")
        return
    df = pd.DataFrame(data).dropna(subset=["avg_dpd"])
    if df.empty:
        return

    max_v  = df["avg_dpd"].max()
    colors = ["#e53935" if v < dpd_min else "#0d9e6e" for v in df["avg_dpd"]]

    fig = go.Figure()
    fig.add_hrect(y0=dpd_min, y1=max(max_v * 1.2, dpd_min + 0.5),
                  fillcolor="rgba(13,158,110,.05)", line_width=0)
    fig.add_trace(go.Scatter(
        x=df["record_date"], y=df["avg_dpd"],
        mode="lines+markers",
        line=dict(color="#1a6ef5", width=2.5, shape="spline"),
        marker=dict(color=colors, size=8,
                    line=dict(color="white", width=1.5)),
        hovertemplate="日付: %{x|%Y-%m-%d}<br>DPD: %{y:.2f} mg/L<extra></extra>",
    ))
    fig.add_hline(y=dpd_min, line_dash="dash",
                  line_color="rgba(229,57,53,.5)", line_width=1.5,
                  annotation_text=f"下限 {dpd_min} mg/L", annotation_font_size=9)

    _base_layout(fig, height=height,
                 y_range=[0, max(max_v * 1.3, 1.0)])
    st.plotly_chart(fig, width='stretch')


# ============================================================
#  クレーム円グラフ
# ============================================================
def complaint_pie(data: list, height: int = 280) -> None:
    if not data:
        st.info("📊 データがありません")
        return
    df = pd.DataFrame(data)
    fig = px.pie(df, values="cnt", names="category", hole=0.5,
                 color_discrete_sequence=["#e53935","#f59e0b","#1a6ef5",
                                           "#0d9e6e","#a855f7","#9ca3af"])
    fig.update_traces(textinfo="label+percent",
                      marker=dict(line=dict(color="white", width=2)))
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=20, b=0),
                      showlegend=True,
                      legend=dict(orientation="h", yanchor="bottom",
                                  y=-0.35, font_size=11))
    st.plotly_chart(fig, width='stretch')


# ============================================================
#  月別棒グラフ
# ■ 修正: marker_corner_radius → marker=dict(cornerradius=5)
# ============================================================
def monthly_bar(data: list, value_col: str, label: str,
                color: str = "#1a6ef5", height: int = 260) -> None:
    if not data:
        st.info("📊 データがありません")
        return
    df = pd.DataFrame(data)
    if value_col not in df.columns:
        return
    fig = px.bar(df, x="month", y=value_col,
                 labels={"month": "月", value_col: label},
                 color_discrete_sequence=[color])

    # ★ 修正：正しい cornerradius の設定方法
    fig.update_traces(
        marker=dict(cornerradius=5),
        marker_line_width=0
    )

    layout = dict(
        height=height,
        margin=dict(l=10, r=10, t=20, b=10),
        plot_bgcolor="white",
        paper_bgcolor="white",
        font=dict(family="Noto Sans JP,sans-serif", size=11),
        xaxis=dict(showgrid=False, linecolor="#e5e7eb"),
        yaxis=dict(showgrid=True, gridcolor="#f3f4f6", linecolor="#e5e7eb"),
        showlegend=False,
    )
    fig.update_layout(**layout)
    st.plotly_chart(fig, width='stretch')


# ============================================================
#  フォーマット
# ============================================================
def deviation_badge(v) -> str:
    return "⚠️ 逸脱" if v else "✅ 合格"


def status_label(s: str) -> str:
    return {"open": "🔴 未対応", "in_progress": "🟡 対応中",
            "closed": "🟢 完了"}.get(s, s)


def safe_rate(num, den) -> str:
    try:
        return f"{num/den*100:.1f}%" if den else "N/A"
    except Exception:
        return "N/A"


# ============================================================
#  重量検査グラフ
# ============================================================
def weight_line_chart(data: list, nominal_g: float = None) -> None:
    """重量推移折れ線グラフ (daily avg_measured)"""
    import plotly.graph_objects as go
    if not data:
        st.info("グラフ表示に必要なデータがありません")
        return
    dates   = [r["record_date"] for r in data]
    vals    = [r.get("avg_measured") or 0 for r in data]
    fig     = go.Figure()
    fig.add_trace(go.Scatter(
        x=dates, y=vals, mode="lines+markers",
        line=dict(color="#8b5cf6", width=2),
        marker=dict(size=6, color="#8b5cf6"),
        name="実測平均(g)"
    ))
    if nominal_g:
        upper, lower = _weight_limits_for_chart(nominal_g)
        fig.add_hline(y=nominal_g, line_dash="dash", line_color="#6b7280",
                      annotation_text=f"表示量 {nominal_g}g")
        fig.add_hline(y=upper, line_dash="dot", line_color="#e53935",
                      annotation_text=f"上限 {upper:.1f}g")
        fig.add_hline(y=lower, line_dash="dot", line_color="#1a6ef5",
                      annotation_text=f"下限 {lower:.1f}g")
    _base_layout(fig, height=280)


def _weight_limits_for_chart(nominal_g):
    n = nominal_g
    upper_tol = n*0.10 if n<=300 else (30.0 if n<=1000 else n*0.03)
    lower_tol = n*0.04 if n<=500 else (20.0 if n<=1000 else n*0.02)
    return n + upper_tol, n - lower_tol
