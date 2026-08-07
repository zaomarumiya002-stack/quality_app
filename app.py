"""
app.py  v8  ―  食品工場品質管理システム
────────────────────────────────
変更点:
  ・サイドバーを完全固定化（閉じられない仕様）→ 操作不能バグを根本解消
  ・重量検査ページ追加（新規入力・一覧・編集・削除・統計）
  ・保存通知を _flash/_show_flash でボタン直下に確実表示
  ・重量合否判定は計量法準拠（表示量ごとに許容範囲が異なる）
  ・菌検査項目を一般生菌数・大腸菌群のみに絞り込み
  ・官能評価を5段階評価に統一
  ・Plotly cornerradius バグ修正済み
"""

import streamlit as st
import pandas as pd
from datetime import date, datetime, timedelta

st.set_page_config(
    page_title="食品工場品質管理システム",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded",
)

from database import (
    init_database,
    get_all_products, get_product_display_names, find_product_by_display,
    get_bacteria_items, SENSORY_OPTIONS, SENSORY_LABELS,
    # PH
    save_ph_record, get_ph_records, get_ph_stats, get_ph_daily_avg,
    get_ph_record_by_id, update_ph_record, delete_ph_record,
    # 菌検査
    save_bacteria_session, get_bacteria_records,
    get_bacteria_detail_by_date_product, delete_bacteria_by_date_product,
    # 水質
    save_water_record, get_water_records, get_water_daily_avg, get_water_stats,
    get_water_record_by_id, update_water_record, delete_water_record,
    # 重量検査
    save_weight_record, get_weight_records, get_weight_daily_avg, get_weight_stats,
    get_weight_record_by_id, update_weight_record, delete_weight_record,
    judge_weight, calc_weight_limits,
    # クレーム
    save_complaint, get_complaints, update_complaint, delete_complaint,
    update_complaint_status, get_complaint_stats, get_monthly_complaint_counts,
    get_complaint_by_id,
    # ユーザー
    get_all_users,
    # 日報
    save_daily_report, get_daily_reports,
    get_daily_report_by_date, get_daily_report_by_id, delete_daily_report,
    # 社内共有
    save_shared_post, update_shared_post, get_shared_posts,
    get_shared_post_by_id, delete_shared_post,
    get_share_members, save_share_member, delete_share_member,
)
from auth import (
    require_login, is_admin,
    current_uid, current_display_name, logout,
)
from utils import (
    inject_custom_css,
    check_ph, check_dpd,
    ph_line_chart, dpd_line_chart, complaint_pie, monthly_bar,
    deviation_badge, status_label, safe_rate,
    date_range_filter, product_search_select, exponent_input,
    validate_not_empty, show_errors,
    weight_line_chart,
)
from master import render_master_page
from report import render_report_page

# ── DB 初期化 ──────────────────────────────────────────────
try:
    init_database()
except Exception as e:
    st.error(f"❌ DB 初期化に失敗: {e}")
    st.stop()

inject_custom_css()
require_login()

# ── サイドバー固定: 閉じるボタンのみ非表示にしてサイドバーを常時表示 ──
# stSidebarCollapseButton = 「閉じる（‹）」ボタン → display:none
# collapsedControl は「開く（›）」ボタンなので絶対に操作しない
st.markdown("""
<style>
[data-testid="stSidebarCollapseButton"] { display: none !important; }
[data-testid="stSidebarHeader"] button  { display: none !important; }
section[data-testid="stSidebar"] > div:first-child > div > button:first-child {
    display: none !important;
}
</style>
""", unsafe_allow_html=True)


# ============================================================
#  フラッシュメッセージ（rerun後もボタン直下に表示）
# ============================================================
def _flash(key: str, msg: str, kind: str = "success") -> None:
    st.session_state[f"_flash_{key}"] = (msg, kind)


def _show_flash(key: str) -> None:
    fk = f"_flash_{key}"
    if fk in st.session_state:
        msg, kind = st.session_state.pop(fk)
        if kind == "success":  st.success(msg)
        elif kind == "warning": st.warning(msg)
        else:                  st.error(msg)


# ============================================================
#  サイドバー（固定・閉じるボタンなし）
# ============================================================
def render_sidebar() -> None:
    with st.sidebar:
        st.markdown("""
        <div style="text-align:center;padding:18px 0 10px;">
            <div style="font-size:34px;">🏭</div>
            <div style="font-size:13px;font-weight:800;color:#1a6ef5;margin-top:6px;">
                食品工場品質管理システム
            </div>
            <div style="font-size:9px;color:#9ca3af;letter-spacing:.1em;margin-top:2px;">
                FOOD FACTORY QC  v8.0
            </div>
        </div>
        """, unsafe_allow_html=True)
        st.divider()

        if "page" not in st.session_state:
            st.session_state.page = "dashboard"

        nav = [
            ("📊", "ダッシュボード",  "dashboard"),
            ("🧪", "PH記録",          "ph"),
            ("🦠", "菌検査",          "bacteria"),
            ("💧", "水質検査",        "water"),
            ("⚖️", "重量検査",        "weight"),
            ("🛒", "発注管理",       "purchase"),
            ("🌡️", "殺菌工程記録",   "sterilization"),
            ("📋", "クレーム管理",    "complaints"),
            ("📘", "日報・環境記録",  "daily"),
            ("📢", "社内共有",        "shared"),
            ("📄", "レポート出力",    "reports"),
            ("📅", "月次レポート",    "monthly"),
        ]

        for icon, label, key in nav:
            cur  = st.session_state.page == key
            kind = "primary" if cur else "secondary"
            if st.button(f"{icon}  {label}", key=f"nav_{key}", width="stretch", type=kind):
                st.session_state.page = key
                st.rerun()

        if is_admin():
            st.divider()
            st.markdown(
                '<div style="font-size:10px;color:#9ca3af;padding:4px 8px;">ADMIN</div>',
                unsafe_allow_html=True
            )
            if st.button("⚙️  マスタ管理", key="nav_master", width="stretch",
                          type="primary" if st.session_state.page == "master" else "secondary"):
                st.session_state.page = "master"
                st.rerun()

        st.divider()
        role = "👑 管理者" if is_admin() else "🔧 作業者"
        st.markdown(f"""
        <div style="background:#f9fafb;border-radius:10px;padding:12px 14px;margin-bottom:10px;">
            <div style="font-size:13px;font-weight:700;color:#111827;">
                {current_display_name()}
            </div>
            <div style="font-size:11px;color:#6b7280;margin-top:2px;">{role}</div>
        </div>
        """, unsafe_allow_html=True)
        if st.button("🚪  ログアウト", width="stretch"):
            logout()


# ============================================================
#  ダッシュボード
# ============================================================
def page_dashboard() -> None:
    st.title("📊 ダッシュボード")
    today       = str(date.today())
    month_start = date.today().replace(day=1).isoformat()

    ph_devs = get_ph_records(date_from=today, date_to=today, deviation_only=True)
    w_devs  = [r for r in get_water_records(date_from=today, date_to=today)
               if r.get("is_deviation")]
    wt_devs = [r for r in get_weight_records(date_from=today, date_to=today)
               if r.get("is_deviation")]
    open_c  = get_complaints(status="open")

    alerts = []
    if ph_devs: alerts.append(f"🧪 PH逸脱 <b>{len(ph_devs)}件</b>")
    if w_devs:  alerts.append(f"💧 DPD逸脱 <b>{len(w_devs)}件</b>")
    if wt_devs: alerts.append(f"⚖️ 重量逸脱 <b>{len(wt_devs)}件</b>")
    if open_c:  alerts.append(f"📋 未対応クレーム <b>{len(open_c)}件</b>")
    if alerts:
        st.markdown(
            f'<div class="deviation-warning">🚨 <b>本日のアラート</b>：'
            f'{"　／　".join(alerts)}</div>',
            unsafe_allow_html=True
        )

    from database import get_daily_reports
    ph_today = get_ph_records(date_from=today, date_to=today)
    ph_m     = get_ph_stats(date_from=month_start, date_to=today)
    w_today  = get_water_records(date_from=today, date_to=today)
    wt_m     = get_weight_stats(date_from=month_start, date_to=today)

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        d = sum(1 for r in ph_today if r.get("is_deviation"))
        st.metric("🧪 本日PH記録", f"{len(ph_today)}件",
                  delta=f"逸脱{d}件" if d else "逸脱なし",
                  delta_color="inverse" if d else "off")
    with c2:
        tot = ph_m.get("total") or 0
        pas = ph_m.get("pass_count") or 0
        st.metric("📈 今月PH合格率", safe_rate(pas, tot), delta=f"測定{tot}件")
    with c3:
        wd = sum(1 for r in w_today if r.get("is_deviation"))
        st.metric("💧 本日DPD", f"{len(w_today)}件",
                  delta=f"逸脱{wd}件" if wd else "逸脱なし",
                  delta_color="inverse" if wd else "off")
    with c4:
        wtot = wt_m.get("total") or 0
        wpas = wt_m.get("pass_count") or 0
        st.metric("⚖️ 今月重量合格率", safe_rate(wpas, wtot), delta=f"測定{wtot}件")
    with c5:
        st.metric("📋 未対応クレーム", f"{len(open_c)}件",
                  delta_color="inverse" if open_c else "off")

    c_l, c_r = st.columns(2)
    with c_l:
        st.markdown("#### 📈 PH値推移（直近30日）")
        ph_line_chart(get_ph_daily_avg(30))
    with c_r:
        st.markdown("#### 📊 クレーム分類（今月）")
        complaint_pie(get_complaint_stats(date_from=month_start, date_to=today))

    st.markdown("#### 📋 本日のPH記録（直近10件）")
    recs = get_ph_records(date_from=today, date_to=today, limit=10)
    if recs:
        df = pd.DataFrame(recs)
        df["判定"] = df["is_deviation"].apply(deviation_badge)
        show_cols = ["record_date","record_time","product_name","ph_value","判定","worker_name"]
        show_cols = [c for c in show_cols if c in df.columns]
        st.dataframe(df[show_cols].rename(columns={
            "record_date":"日付","record_time":"時刻","product_name":"製品名",
            "ph_value":"PH値","worker_name":"記録者"
        }), width="stretch", hide_index=True)
    else:
        st.info("本日のPH記録はありません")


# ============================================================
#  PH 記録
# ============================================================
def _bulk_edit_section(
    page_key: str,
    recs: list,
    display_cols: list,     # [(df_col, label, type, kwargs), ...]
    id_col: str,
    update_fn,              # fn(row_dict) -> (bool, str)
    date_range_key: str = None,
    get_fn = None,
    get_fn_kwargs: dict = None,
):
    """
    st.data_editor を使った一括編集共通UI。
    display_cols: [(col_key, display_name, dtype, column_config_kwargs), ...]
    update_fn: 1行のdictを受け取り (ok, msg) を返す関数
    """
    import pandas as pd

    st.markdown("#### ✏️ 一括編集")
    st.caption("セルをクリックして直接編集できます。編集後「💾 変更を一括保存」ボタンを押してください。")

    if not recs:
        st.info("表示するデータがありません")
        return

    # DataFrame構築
    df = pd.DataFrame(recs)
    # 表示列のみ抽出
    col_keys = [id_col] + [c[0] for c in display_cols]
    col_keys = [c for c in col_keys if c in df.columns]
    df_edit  = df[col_keys].copy()

    # ★ date型列を文字列→datetime.date に変換（StreamlitのDateColumn要件）
    import datetime as _dt
    for col_key, label, dtype, kwargs in display_cols:
        if dtype == "date" and col_key in df_edit.columns:
            def _to_date(v):
                if isinstance(v, _dt.date):
                    return v
                try:
                    return _dt.date.fromisoformat(str(v))
                except Exception:
                    return None
            df_edit[col_key] = df_edit[col_key].apply(_to_date)

    # カラム表示名
    rename = {id_col: "ID"}
    rename.update({c[0]: c[1] for c in display_cols})
    df_edit = df_edit.rename(columns=rename)

    # column_config 構築
    col_cfg = {"ID": st.column_config.NumberColumn("ID", disabled=True, width="small")}
    for col_key, label, dtype, kwargs in display_cols:
        disp = rename.get(col_key, label)
        if dtype == "date":
            col_cfg[disp] = st.column_config.DateColumn(disp, **kwargs)
        elif dtype == "number":
            col_cfg[disp] = st.column_config.NumberColumn(disp, **kwargs)
        elif dtype == "text":
            col_cfg[disp] = st.column_config.TextColumn(disp, **kwargs)
        elif dtype == "select":
            col_cfg[disp] = st.column_config.SelectboxColumn(disp, **kwargs)

    edited = st.data_editor(
        df_edit,
        column_config=col_cfg, width="stretch",
        hide_index=True,
        num_rows="fixed",
        key=f"bulk_{page_key}",
    )

    # 比較前に型を揃える（date列はstr化）
    _df_cmp = df_edit.copy()
    _ed_cmp = edited.copy()
    import datetime as _dt2
    for col in _df_cmp.columns:
        if _df_cmp[col].dtype == "object" or str(_df_cmp[col].dtype).startswith("datetime"):
            _df_cmp[col] = _df_cmp[col].apply(
                lambda v: v.isoformat() if hasattr(v, 'isoformat') else str(v) if v is not None else ""
            )
            _ed_cmp[col] = _ed_cmp[col].apply(
                lambda v: v.isoformat() if hasattr(v, 'isoformat') else str(v) if v is not None else ""
            )
    changed = edited[_ed_cmp.ne(_df_cmp).any(axis=1)]
    if len(changed) == 0:
        st.caption("変更はありません")
        return

    st.markdown(f"**{len(changed)} 件の変更があります**")

    if st.button("💾 変更を一括保存", key=f"bulk_save_{page_key}",
                  type="primary", width="stretch"):
        ok_cnt, err_cnt = 0, 0
        msgs = []
        for _, row in changed.iterrows():
            # ID を元のdf から取得
            row_id = int(row["ID"])
            # 元レコードも参照
            orig = next((r for r in recs if r.get(id_col) == row_id), {})
            # 更新用dict構築（rename逆引き）
            rev_rename = {v: k for k, v in rename.items()}
            update_dict = {"id": row_id}
            for col_lbl in edited.columns:
                orig_key = rev_rename.get(col_lbl, col_lbl)
                if orig_key != id_col:
                    v = row[col_lbl]
                    # datetime.date → ISO文字列に変換
                    if hasattr(v, 'isoformat'):
                        v = v.isoformat()
                    elif v is None or (hasattr(v, '__class__') and v.__class__.__name__ == 'NaT'):
                        v = orig.get(orig_key, "")
                    update_dict[orig_key] = v
            ok, msg = update_fn(update_dict, orig)
            if ok:
                ok_cnt += 1
            else:
                err_cnt += 1
                msgs.append(msg)
        if ok_cnt:
            st.success(f"✅ {ok_cnt} 件を保存しました")
        if err_cnt:
            st.error(f"❌ {err_cnt} 件でエラー: {'; '.join(msgs[:3])}")
        st.rerun()


def page_ph() -> None:
    st.title("🧪 PH 記録")
    t_in, t_list, t_bulk, t_st = st.tabs(["📝 新規入力", "📋 一覧・編集・削除", "✏️ 一括編集", "📊 統計"])
    products = get_all_products()

    with t_in:
        c_form, c_prev = st.columns([1.2, 1])
        with c_form:
            rec_date = st.date_input("📅 検査日", value=date.today(), key="ph_d")
            rec_time = st.time_input("⏰ 時刻", value=datetime.now().time(), key="ph_t")
            prod     = product_search_select(products, "ph_prod")
            ph_min   = float(prod["ph_min"]) if prod else 10.5
            ph_max   = float(prod["ph_max"]) if prod else 12.5
            ph_val   = st.number_input("🔢 PH値 *", min_value=0.0, max_value=14.0,
                                        step=0.1, format="%.1f", value=11.5, key="ph_v")
            workers  = [u["display_name"] for u in get_all_users()]
            worker   = st.selectbox("👤 記録者", workers, key="ph_w") if workers else ""
            note     = st.text_input("📝 備考", key="ph_n")

            _show_flash("ph_save")
            if st.button("💾 保存する", type="primary", key="ph_save"):
                if not prod:
                    st.error("❌ 製品名を選択してください")
                else:
                    pname = f"{prod['name']} {prod.get('weight','') or ''}".strip()
                    ok, is_dev = save_ph_record(
                        str(rec_date), str(rec_time),
                        prod["id"], pname, ph_val, ph_min, ph_max,
                        worker, note, current_uid()
                    )
                    if ok:
                        if is_dev:
                            _flash("ph_save", f"⚠️ 保存しました（逸脱：PH {ph_val:.1f}）", "warning")
                        else:
                            _flash("ph_save", f"✅ 保存しました（PH {ph_val:.1f} 合格）", "success")
                        st.rerun()
                    else:
                        st.error("❌ 保存に失敗しました")

        with c_prev:
            st.markdown("##### リアルタイム判定")
            if prod and ph_val > 0:
                is_dev_p, msg_p = check_ph(ph_val, ph_min, ph_max)
                c   = "#e53935" if is_dev_p else "#0d9e6e"
                bg  = "#fdecea" if is_dev_p else "#e6f7f2"
                st.markdown(f"""
                <div style="background:{bg};border:2px solid {c};
                     border-radius:14px;padding:24px;text-align:center;">
                    <div style="font-size:54px;font-weight:800;
                         color:{c};">{ph_val:.1f}</div>
                    <div style="font-size:16px;font-weight:700;color:{c};">{msg_p}</div>
                    <div style="font-size:11px;color:#6b7280;margin-top:8px;">
                        基準: {ph_min:.1f} ～ {ph_max:.1f}
                    </div>
                </div>""", unsafe_allow_html=True)

    with t_list:
        _show_flash("ph_list")
        _show_flash("ph_edit")
        c1, c2 = st.columns(2)
        with c1: d_from, d_to = date_range_filter("ph_list")
        with c2:
            fp = st.selectbox("判定", ["全て","合格のみ","逸脱のみ"], key="ph_fp")
        recs = get_ph_records(date_from=d_from, date_to=d_to,
                               deviation_only=(fp == "逸脱のみ"))
        if fp == "合格のみ":
            recs = [r for r in recs if not r.get("is_deviation")]

        if recs:
            from report import ph_to_excel
            st.download_button("📥 Excel",
                                ph_to_excel(recs),
                                file_name=f"PH_{d_from}_{d_to}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="ph_xl_dl")
            df = pd.DataFrame(recs)
            df["判定"] = df["is_deviation"].apply(deviation_badge)
            show_cols = ["id","record_date","record_time","product_name","ph_value","判定","worker_name","note"]
            show_cols = [c for c in show_cols if c in df.columns]
            st.dataframe(
                df[show_cols].rename(columns={
                    "id":"ID","record_date":"日付","record_time":"時刻","product_name":"製品名",
                    "ph_value":"PH値","worker_name":"記録者","note":"備考"
                }), width="stretch", hide_index=True, height=260
            )

            st.markdown("---")
            st.markdown("##### ✏️ 記録の編集・削除")
            rec_opts = {f"ID:{r['id']}  {r['record_date']}  {r['product_name']}  PH:{r['ph_value']}": r["id"]
                        for r in recs}
            sel_key  = st.selectbox("編集する記録を選択", ["── 選択 ──"] + list(rec_opts.keys()),
                                     key="ph_edit_sel")
            if sel_key != "── 選択 ──":
                rid    = rec_opts[sel_key]
                target = get_ph_record_by_id(rid)
                if target:
                    with st.form(f"edit_ph_{rid}"):
                        c1, c2 = st.columns(2)
                        with c1:
                            e_date   = st.date_input("日付", value=date.fromisoformat(target["record_date"]), key=f"ph_edate_{rid}")
                            e_pname  = st.text_input("製品名", value=target["product_name"])
                        with c2:
                            e_ph     = st.number_input("PH値", value=float(target["ph_value"]),
                                                        step=0.1, format="%.1f")
                            e_worker = st.text_input("記録者", value=target.get("worker_name",""))
                        e_note = st.text_input("備考", value=target.get("note",""))
                        c_s, c_d = st.columns(2)
                        with c_s: upd  = st.form_submit_button("💾 更新", type="primary", width="stretch")
                        with c_d: del_ = st.form_submit_button("🗑️ 削除", width="stretch")

                    if upd:
                        prods = get_all_products()
                        pm    = find_product_by_display(e_pname, prods)
                        pmin  = float(pm["ph_min"]) if pm else 10.5
                        pmax  = float(pm["ph_max"]) if pm else 12.5
                        ok, msg = update_ph_record(rid, str(e_date), str(target["record_time"]),
                                                    e_pname, e_ph, pmin, pmax, e_worker, e_note)
                        if ok: _flash("ph_edit", f"✅ {msg}", "success"); st.rerun()
                        else:  st.error(f"❌ {msg}")
                    if del_:
                        ok, msg = delete_ph_record(rid)
                        if ok: _flash("ph_list", f"✅ {msg}", "success"); st.rerun()
                        else:  st.error(f"❌ {msg}")
        else:
            st.info("該当するデータがありません")


    with t_bulk:
        _ph_range_b, _ph_to_b = date_range_filter("ph_bulk", 30)
        _ph_recs_b = get_ph_records(date_from=_ph_range_b, date_to=_ph_to_b)
        _prods_ph  = [""] + [p["name"] for p in get_all_products()]

        def _ph_update(row, orig):
            from database import update_ph_record
            try:
                return update_ph_record(
                    int(row["id"]),
                    str(row.get("record_date", orig.get("record_date",""))),
                    str(orig.get("record_time","00:00")),
                    str(row.get("product_name", orig.get("product_name",""))),
                    float(row.get("ph_value", orig.get("ph_value",0))),
                    float(orig.get("ph_min", 0)),
                    float(orig.get("ph_max", 14)),
                    str(row.get("worker_name", orig.get("worker_name",""))),
                    str(row.get("note", orig.get("note",""))),
                )
            except Exception as ex:
                return False, str(ex)

        _bulk_edit_section(
            "ph", _ph_recs_b,
            [
                ("record_date",  "検査日",  "date",   {"format": "YYYY-MM-DD"}),
                ("product_name", "製品名",  "select", {"options": _prods_ph}),
                ("ph_value",     "PH値",    "number", {"step": 0.1, "format": "%.1f"}),
                ("worker_name",  "記録者",  "text",   {}),
                ("note",         "備考",    "text",   {}),
            ],
            id_col="id", update_fn=_ph_update,
        )

    with t_st:
        d_from2, d_to2 = date_range_filter("ph_st")
        pname_f = st.selectbox("製品フィルタ", ["全製品"] + get_product_display_names(products),
                                key="ph_st_prod")
        pname_q = None if pname_f == "全製品" else pname_f
        stats   = get_ph_stats(date_from=d_from2, date_to=d_to2, product_name=pname_q)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("測定件数",  f"{stats.get('total') or 0}件")
        c2.metric("合格率",    safe_rate(stats.get("pass_count") or 0, stats.get("total") or 0))
        c3.metric("平均PH",   f"{stats.get('avg_ph') or 0:.2f}")
        c4.metric("逸脱件数",  f"{stats.get('fail_count') or 0}件")
        ph_line_chart(get_ph_daily_avg(30, product_name=pname_q))


# ============================================================
#  菌検査（2項目・5段階官能評価）
# ============================================================
def page_bacteria() -> None:
    st.title("🦠 菌検査")
    t_in, t_list, t_bulk = st.tabs(["📝 新規入力", "📋 記録一覧・削除", "✏️ 一括編集"])
    products = get_all_products()

    def _sv(v): return "" if v == "（未選択）" else v

    with t_in:
        rec_date = st.date_input("📅 検査日", value=date.today(), key="bac_d")
        prod     = product_search_select(products, "bac_prod")
        workers  = [u["display_name"] for u in get_all_users()]
        worker   = st.selectbox("👤 記録者", workers, key="bac_w") if workers else ""

        st.markdown("---")
        st.markdown("##### 🔬 菌検査項目")

        # ── 一般生菌数 ─────────────────────────────────────
        st.markdown("**一般生菌数** "
                    "<span style='font-size:10px;color:#9ca3af;'>基準: 3.0×10³以下</span>",
                    unsafe_allow_html=True)
        bac_skip_1 = st.checkbox("検査なし", key="bac_skip_1")
        if bac_skip_1:
            bac_val_1, bac_dev_1 = "", False
        else:
            bac_val_1 = exponent_input("一般生菌数の値", key="bac_val_1",
                                        hint="例: 10² / 3.0×10³ / ND / 300")
            bac_dev_1 = _check_exponent_deviation(bac_val_1, "3.0×10³以下")
            if bac_dev_1: st.error("⚠️ 一般生菌数：基準値（3.0×10³以下）を超えています！")

        st.markdown("---")

        # ── 大腸菌群 ────────────────────────────────────────
        st.markdown("**大腸菌群** "
                    "<span style='font-size:10px;color:#9ca3af;'>基準: 陰性</span>",
                    unsafe_allow_html=True)
        bac_skip_2 = st.checkbox("検査なし", key="bac_skip_2")
        if bac_skip_2:
            bac_val_2, bac_dev_2 = "", False
        else:
            bac_sel_2 = st.selectbox("大腸菌群 結果",
                                      ["陰性（－）✅","陽性（＋）⚠️"], key="bac_val_2")
            bac_dev_2 = bac_sel_2.startswith("陽性")
            bac_val_2 = "陽性" if bac_dev_2 else "陰性"
            if bac_dev_2: st.error("⚠️ 大腸菌群：陽性検出！")

        # ── 官能評価（5段階） ──────────────────────────────
        st.markdown("---")
        st.markdown("##### 👃 官能評価（5段階）")
        st.caption("1=非常に良い ／ 2=良い ／ 3=普通 ／ 4=やや悪い ／ 5=悪い")
        scale_opts = SENSORY_OPTIONS["color"]
        sc1, sc2 = st.columns(2)
        with sc1:
            s_color  = st.selectbox("🎨 色味",  scale_opts, key="s_color")
            s_smell  = st.selectbox("👃 におい", scale_opts, key="s_smell")
            s_bounce = st.selectbox("💪 弾力",  scale_opts, key="s_bounce")
        with sc2:
            s_taste   = st.selectbox("👅 食味",  scale_opts, key="s_taste")
            s_texture = st.selectbox("😋 食感",  scale_opts, key="s_texture")

        sensory = {
            "color": _sv(s_color), "taste": _sv(s_taste),
            "smell": _sv(s_smell), "bounce": _sv(s_bounce), "texture": _sv(s_texture),
        }
        all_pass = not (bac_dev_1 or bac_dev_2)

        _show_flash("bac_save")
        if st.button("💾 保存する", type="primary", key="bac_save", width="stretch"):
            if not prod:
                st.error("❌ 製品名を選択してください")
            else:
                pname   = f"{prod['name']} {prod.get('weight','') or ''}".strip()
                results = [
                    {"item_id":1,"item_name":"一般生菌数",
                     "result_value":bac_val_1,"is_deviation":1 if bac_dev_1 else 0},
                    {"item_id":2,"item_name":"大腸菌群",
                     "result_value":bac_val_2,"is_deviation":1 if bac_dev_2 else 0},
                ]
                ok, msg = save_bacteria_session(
                    str(rec_date), prod["id"], pname,
                    results, sensory, worker, current_uid()
                )
                if ok:
                    _flash("bac_save",
                           "✅ 保存しました（全項目合格）" if all_pass else "⚠️ 保存しました（逸脱あり）",
                           "success" if all_pass else "warning")
                    st.rerun()
                else:
                    st.error(f"❌ {msg}")

        # サマリー表示
        st.markdown("---")
        st.markdown("##### 📊 入力サマリー")
        col_a, col_b = st.columns(2)
        with col_a:
            _bac_badge("一般生菌数", bac_val_1 or "検査なし", bac_dev_1)
            _bac_badge("大腸菌群",   bac_val_2 or "検査なし", bac_dev_2)
        with col_b:
            for key, lbl in SENSORY_LABELS.items():
                val = sensory.get(key,"") or "（未選択）"
                st.markdown(f"**{lbl}：** {val}")

    with t_list:
        c1, c2 = st.columns(2)
        with c1: d_from, d_to = date_range_filter("bac_list")
        with c2:
            fp = st.selectbox("判定", ["全て","合格のみ","逸脱のみ"], key="bac_fp")
        recs = get_bacteria_records(date_from=d_from, date_to=d_to)
        if fp == "合格のみ":  recs = [r for r in recs if not r.get("any_deviation")]
        elif fp == "逸脱のみ": recs = [r for r in recs if r.get("any_deviation")]

        if recs:
            from report import bac_to_excel, bac_customer_excel

            # ── 記録一覧（チェックボックス選択） ────────────
            st.markdown("##### 📋 記録一覧（顧客提出用に選択）")
            st.caption("チェックした記録を顧客提出用Excelに出力できます")

            # チェックボックスつき一覧
            sel_keys = []
            for i, r in enumerate(recs):
                key = f"bac_sel_{i}"
                label = (
                    f"{'⚠️' if r.get('any_deviation') else '✅'}  "
                    f"{r['record_date']}　{r['product_name']}　"
                    f"【{r.get('results','')[:40]}】"
                )
                if st.checkbox(label, key=key):
                    sel_keys.append(i)

            selected_recs = [recs[i] for i in sel_keys]

            # ── 出力ボタン群 ──────────────────────────────
            st.markdown("---")
            col_xl, col_cust = st.columns(2)
            with col_xl:
                st.download_button(
                    "📥 全件Excel（社内用）",
                    bac_to_excel(recs),
                    file_name=f"菌検査_{d_from}_{d_to}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="bac_xl_dl", width="stretch",
                )
            with col_cust:
                if selected_recs:
                    st.download_button(
                        f"📄 選択({len(selected_recs)}件)→顧客提出用Excel",
                        bac_customer_excel(selected_recs),
                        file_name=f"菌検査成績書_{d_from}_{d_to}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="bac_cust_dl",
                        type="primary", width="stretch",
                    )
                else:
                    st.button(
                        "📄 顧客提出用Excel（上でチェックを入れてください）",
                        disabled=True, width="stretch",
                        key="bac_cust_dl_disabled",
                    )

            # ── 削除 ──────────────────────────────────────
            st.markdown("---")
            st.markdown("##### 🗑️ 記録の削除")
            del_opts = {f"{r['record_date']}  {r['product_name']}": (r["record_date"], r["product_name"])
                        for r in recs}
            sel_del  = st.selectbox("削除する記録を選択",
                                     ["── 選択 ──"] + list(del_opts.keys()), key="bac_del_sel")
            if sel_del != "── 選択 ──":
                dt_del, pn_del = del_opts[sel_del]
                if st.button("🗑️ この記録を削除する", key="bac_del_btn"):
                    ok, msg = delete_bacteria_by_date_product(dt_del, pn_del)
                    if ok: st.success(f"✅ {msg}"); st.rerun()
                    else:  st.error(f"❌ {msg}")
        else:
            st.info("該当するデータがありません")


def _bac_badge(label, value, is_dev):
    c, bg = ("#e53935","#fdecea") if is_dev else ("#0d9e6e","#e6f7f2")
    lb = "⚠️ 逸脱" if is_dev else "✅ 合格"
    st.markdown(f"""
    <div style="background:{bg};border:1.5px solid {c};
         border-radius:8px;padding:9px 13px;margin-bottom:8px;">
        <div style="display:flex;justify-content:space-between;">
            <span style="font-size:13px;font-weight:600;">{label}</span>
            <span style="color:{c};font-weight:700;font-size:12px;">{lb}</span>
        </div>
        <div style="font-size:11px;color:#6b7280;margin-top:3px;">{value}</div>
    </div>""", unsafe_allow_html=True)


def _check_exponent_deviation(val, limit_txt):
    if not val or not val.strip(): return False
    if val.strip() in ("陽性","陰性","ND","検査なし",""): return False
    try:
        import re
        s = val.strip().replace("×","*").replace("10²","100").replace("10³","1000") \
                .replace("10⁴","10000").replace("10⁵","100000")
        s = re.sub(r"[^\d\.\*\+\-e]","",s)
        if not s: return False
        v    = float(eval(s))
        nums = re.findall(r"[\d\.]+", limit_txt)
        if nums:
            limit = float(nums[0])
            if "10³" in limit_txt: limit = 1000
            elif "10²" in limit_txt: limit = 100
            return v > limit
    except Exception:
        pass
    return False


# ============================================================
#  水質検査
# ============================================================
    with t_bulk:
        from database import get_bacteria_records
        _bac_range_b, _bac_to_b = date_range_filter("bac_bulk", 30)
        _bac_recs_b = get_bacteria_records(date_from=_bac_range_b, date_to=_bac_to_b)
        _prods_bac = [""] + [p["name"] for p in get_all_products()]

        def _bac_update(row, orig):
            from database import update_bacteria_record
            try:
                dev = 1 if str(row.get("判定","合格")) == "逸脱" else 0
                return update_bacteria_record(
                    int(row["id"]),
                    str(row.get("result_value", orig.get("result_value",""))),
                    dev,
                    record_date=str(row.get("record_date", orig.get("record_date",""))),
                    product_name=str(row.get("product_name", orig.get("product_name",""))),
                    worker_name=str(row.get("worker_name", orig.get("worker_name",""))),
                )
            except Exception as ex:
                return False, str(ex)

        _bulk_edit_section(
            "bacteria", _bac_recs_b,
            [
                ("record_date",  "検査日",  "date",   {"format": "YYYY-MM-DD"}),
                ("product_name", "製品名",  "select", {"options": _prods_bac}),
                ("result_value", "検査結果","text",   {}),
                ("worker_name",  "記録者",  "text",   {}),
            ],
            id_col="id", update_fn=_bac_update,
        )

def page_water() -> None:
    st.title("💧 水質検査（DPD）")
    t_in, t_list, t_bulk, t_st = st.tabs(["📝 新規入力", "📋 一覧・編集・削除", "✏️ 一括編集", "📊 統計"])
    products = get_all_products()

    with t_in:
        c_f, c_p = st.columns([1.2, 1])
        with c_f:
            rec_date = st.date_input("📅 検査日", value=date.today(), key="w_d")
            rec_time = st.time_input("⏰ 時刻", value=datetime.now().time(), key="w_t")
            loc      = st.text_input("📍 検査場所（自由入力）", placeholder="例: 第1製造ライン", key="w_loc")
            dpd      = st.number_input("🔢 DPD値 (mg/L)", min_value=0.0, max_value=5.0,
                                        step=0.01, format="%.2f", value=0.5, key="w_dpd")
            workers  = [u["display_name"] for u in get_all_users()]
            worker   = st.selectbox("👤 記録者", workers, key="w_w") if workers else ""
            note     = st.text_input("📝 備考", key="w_n")

            _show_flash("w_save")
            if st.button("💾 保存する", type="primary", key="w_save"):
                if not loc.strip():
                    st.error("❌ 検査場所を入力してください")
                else:
                    ok, is_dev = save_water_record(
                        str(rec_date), str(rec_time), loc.strip(),
                        dpd, worker, note, current_uid()
                    )
                    if ok:
                        if is_dev:
                            _flash("w_save", f"⚠️ 保存しました（逸脱：DPD {dpd:.2f}）", "warning")
                        else:
                            _flash("w_save", f"✅ 保存しました（DPD {dpd:.2f} 合格）", "success")
                        st.rerun()
                    else:
                        st.error("❌ 保存に失敗しました")

        with c_p:
            st.markdown("##### リアルタイム判定")
            if dpd > 0:
                is_dev_p, msg_p = check_dpd(dpd)
                c   = "#e53935" if is_dev_p else "#0d9e6e"
                bg  = "#fdecea" if is_dev_p else "#e6f7f2"
                st.markdown(f"""
                <div style="background:{bg};border:2px solid {c};
                     border-radius:14px;padding:24px;text-align:center;">
                    <div style="font-size:48px;font-weight:800;color:{c};">{dpd:.2f}</div>
                    <div style="font-size:13px;color:{c};margin-top:4px;">{msg_p}</div>
                </div>""", unsafe_allow_html=True)

    with t_list:
        _show_flash("w_list")
        _show_flash("w_edit")
        d_from, d_to = date_range_filter("w_list")
        recs = get_water_records(date_from=d_from, date_to=d_to)
        if recs:
            from report import water_to_excel
            st.download_button("📥 Excel", water_to_excel(recs),
                                file_name=f"水質_{d_from}_{d_to}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="w_xl_dl")
            df = pd.DataFrame(recs)
            df["判定"] = df["is_deviation"].apply(deviation_badge)
            st.dataframe(
                df[["id","record_date","record_time","location","dpd_value","判定","worker_name"]].rename(columns={
                    "id":"ID","record_date":"日付","record_time":"時刻",
                    "location":"場所","dpd_value":"DPD値","worker_name":"記録者"
                }), width="stretch", hide_index=True, height=260
            )

            st.markdown("---")
            st.markdown("##### ✏️ 記録の編集・削除")
            rec_opts = {f"ID:{r['id']}  {r['record_date']}  {r['location']}  DPD:{r['dpd_value']:.2f}": r["id"]
                        for r in recs}
            sel_key  = st.selectbox("編集する記録を選択",
                                     ["── 選択 ──"] + list(rec_opts.keys()), key="w_edit_sel")
            if sel_key != "── 選択 ──":
                rid    = rec_opts[sel_key]
                target = get_water_record_by_id(rid)
                if target:
                    with st.form(f"edit_w_{rid}"):
                        c1, c2 = st.columns(2)
                        with c1:
                            e_date = st.date_input("日付", value=date.fromisoformat(target["record_date"]))
                            e_loc  = st.text_input("場所", value=target.get("location",""))
                        with c2:
                            e_dpd    = st.number_input("DPD値", value=float(target["dpd_value"]),
                                                        step=0.01, format="%.2f")
                            e_worker = st.text_input("記録者", value=target.get("worker_name",""))
                        e_note = st.text_input("備考", value=target.get("note",""))
                        c_s, c_d = st.columns(2)
                        with c_s: upd  = st.form_submit_button("💾 更新", type="primary", width="stretch")
                        with c_d: del_ = st.form_submit_button("🗑️ 削除", width="stretch")

                    if upd:
                        ok, msg = update_water_record(rid, str(e_date),
                                                       str(target["record_time"]),
                                                       e_loc, e_dpd, e_worker, e_note)
                        if ok: _flash("w_edit", f"✅ {msg}", "success"); st.rerun()
                        else:  st.error(f"❌ {msg}")
                    if del_:
                        ok, msg = delete_water_record(rid)
                        if ok: _flash("w_list", f"✅ {msg}", "success"); st.rerun()
                        else:  st.error(f"❌ {msg}")
        else:
            st.info("該当するデータがありません")

    with t_bulk:
        _w_range_b, _w_to_b = date_range_filter("water_bulk", 30)
        _w_recs_b = get_water_records(date_from=_w_range_b, date_to=_w_to_b)

        def _water_update(row, orig):
            from database import update_water_record
            try:
                return update_water_record(
                    int(row["id"]),
                    str(row.get("record_date", orig.get("record_date",""))),
                    str(orig.get("record_time","00:00")),
                    str(row.get("location", orig.get("location",""))),
                    float(row.get("dpd_value", orig.get("dpd_value",0))),
                    str(row.get("worker_name", orig.get("worker_name",""))),
                    str(row.get("note", orig.get("note",""))),
                    float(orig.get("dpd_min", 0)),
                    float(orig.get("dpd_max", 5)),
                )
            except Exception as ex:
                return False, str(ex)

        _bulk_edit_section(
            "water", _w_recs_b,
            [
                ("record_date", "検査日",  "date",   {"format": "YYYY-MM-DD"}),
                ("location",    "場所",    "text",   {}),
                ("dpd_value",   "DPD値",   "number", {"step": 0.1, "format": "%.1f"}),
                ("worker_name", "記録者",  "text",   {}),
                ("note",        "備考",    "text",   {}),
            ],
            id_col="id", update_fn=_water_update,
        )

    with t_st:
        d_from2, d_to2 = date_range_filter("w_st")
        stats = get_water_stats(date_from=d_from2, date_to=d_to2)
        c1, c2, c3 = st.columns(3)
        c1.metric("測定件数", f"{stats.get('total') or 0}件")
        c2.metric("合格率",   safe_rate(stats.get("pass_count") or 0, stats.get("total") or 0))
        c3.metric("平均DPD", f"{stats.get('avg_dpd') or 0:.2f} mg/L")
        dpd_line_chart(get_water_daily_avg(30))


# ============================================================
#  重量検査（新機能）
# ============================================================
def page_weight() -> None:
    st.title("⚖️ 重量検査")
    t_in, t_list, t_bulk, t_st = st.tabs(["📝 新規入力", "📋 一覧・編集・削除", "✏️ 一括編集", "📊 統計"])
    products = get_all_products()

    with t_in:
        c_f, c_p = st.columns([1.2, 1])
        with c_f:
            rec_date = st.date_input("📅 検査日", value=date.today(), key="wt_d")
            rec_time = st.time_input("⏰ 時刻", value=datetime.now().time(), key="wt_t")
            prod     = product_search_select(products, "wt_prod")

            # 表示量を製品マスタから自動取得
            nominal_g_default = 0.0
            if prod:
                ng = prod.get("nominal_g") or 0.0
                if ng > 0:
                    nominal_g_default = float(ng)

            nominal_g = st.number_input(
                "📦 表示量 (g)",
                min_value=0.0, step=1.0, format="%.0f",
                value=nominal_g_default,
                key="wt_nom",
                help="製品マスタに登録された値が自動設定されます。必要に応じて変更してください。"
            )

            measured_g = st.number_input(
                "⚖️ 実測重量 (g)",
                min_value=0.0, step=0.1, format="%.1f",
                value=nominal_g if nominal_g > 0 else 0.0,
                key="wt_meas"
            )

            workers  = [u["display_name"] for u in get_all_users()]
            worker   = st.selectbox("👤 記録者", workers, key="wt_w") if workers else ""
            note     = st.text_input("📝 備考", key="wt_n")

            _show_flash("wt_save")
            if st.button("💾 保存する", type="primary", key="wt_save"):
                if not prod:
                    st.error("❌ 製品名を選択してください")
                elif nominal_g <= 0:
                    st.error("❌ 表示量を入力してください（0より大きい値）")
                else:
                    pname = f"{prod['name']} {prod.get('weight','') or ''}".strip()
                    ok, is_dev = save_weight_record(
                        str(rec_date), str(rec_time),
                        prod["id"], pname, nominal_g, measured_g,
                        worker, note, current_uid()
                    )
                    if ok:
                        if is_dev:
                            _flash("wt_save",
                                   f"⚠️ 保存しました（逸脱：{measured_g:.1f}g ／ 表示量 {nominal_g:.0f}g）",
                                   "warning")
                        else:
                            _flash("wt_save",
                                   f"✅ 保存しました（{measured_g:.1f}g 合格）", "success")
                        st.rerun()
                    else:
                        st.error("❌ 保存に失敗しました")

        with c_p:
            st.markdown("##### ⚖️ リアルタイム判定")
            if nominal_g > 0 and measured_g > 0:
                is_dev_p, diff, upper, lower = judge_weight(nominal_g, measured_g)
                c   = "#e53935" if is_dev_p else "#0d9e6e"
                bg  = "#fdecea" if is_dev_p else "#e6f7f2"
                msg_p = "⚠️ 逸脱" if is_dev_p else "✅ 合格"
                st.markdown(f"""
                <div style="background:{bg};border:2px solid {c};
                     border-radius:14px;padding:20px;text-align:center;">
                    <div style="font-size:42px;font-weight:800;color:{c};">{measured_g:.1f}<span style="font-size:16px;">g</span></div>
                    <div style="font-size:16px;font-weight:700;color:{c};margin-top:4px;">{msg_p}</div>
                    <div style="font-size:11px;color:#6b7280;margin-top:8px;">
                        差分: {diff:+.1f}g<br>
                        許容範囲: {lower:.1f}g ～ {upper:.1f}g<br>
                        表示量: {nominal_g:.0f}g
                    </div>
                </div>""", unsafe_allow_html=True)

                st.markdown("---")
                st.markdown("##### 📏 許容範囲の根拠（計量法）")
                st.caption(
                    f"表示量 {nominal_g:.0f}g の場合\n\n"
                    f"・上限: {upper:.1f}g（+{upper-nominal_g:.1f}g）\n"
                    f"・下限: {lower:.1f}g（{lower-nominal_g:.1f}g）"
                )

    with t_list:
        _show_flash("wt_list")
        _show_flash("wt_edit")
        c1, c2 = st.columns(2)
        with c1: d_from, d_to = date_range_filter("wt_list")
        with c2:
            fp = st.selectbox("判定", ["全て","合格のみ","逸脱のみ"], key="wt_fp")

        deviation_only = (fp == "逸脱のみ")
        recs = get_weight_records(date_from=d_from, date_to=d_to, deviation_only=deviation_only)
        if fp == "合格のみ":
            recs = [r for r in recs if not r.get("is_deviation")]

        if recs:
            from report import weight_to_excel
            st.download_button("📥 Excel", weight_to_excel(recs),
                                file_name=f"重量_{d_from}_{d_to}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="wt_xl_dl")
            df = pd.DataFrame(recs)
            df["判定"] = df["is_deviation"].apply(deviation_badge)
            df["差(g)"] = df["diff_g"].apply(lambda x: f"{x:+.1f}")
            show_cols = ["id","record_date","record_time","product_name",
                          "nominal_g","measured_g","差(g)","判定","worker_name"]
            show_cols = [c for c in show_cols if c in df.columns]
            st.dataframe(
                df[show_cols].rename(columns={
                    "id":"ID","record_date":"日付","record_time":"時刻",
                    "product_name":"製品名","nominal_g":"表示量(g)",
                    "measured_g":"実測(g)","worker_name":"記録者"
                }), width="stretch", hide_index=True, height=280
            )

            st.markdown("---")
            st.markdown("##### ✏️ 記録の編集・削除")
            rec_opts = {f"ID:{r['id']}  {r['record_date']}  {r['product_name']}  {r['measured_g']:.1f}g": r["id"]
                        for r in recs}
            sel_key  = st.selectbox("編集する記録を選択",
                                     ["── 選択 ──"] + list(rec_opts.keys()), key="wt_edit_sel")
            if sel_key != "── 選択 ──":
                rid    = rec_opts[sel_key]
                target = get_weight_record_by_id(rid)
                if target:
                    with st.form(f"edit_wt_{rid}"):
                        c1, c2 = st.columns(2)
                        with c1:
                            e_date    = st.date_input("日付", value=date.fromisoformat(target["record_date"]))
                            e_pname   = st.text_input("製品名", value=target["product_name"])
                            e_nominal = st.number_input("表示量(g)", value=float(target["nominal_g"]),
                                                         step=1.0, format="%.0f")
                        with c2:
                            e_meas   = st.number_input("実測(g)", value=float(target["measured_g"]),
                                                        step=0.1, format="%.1f")
                            e_worker = st.text_input("記録者", value=target.get("worker_name",""))
                        e_note = st.text_input("備考", value=target.get("note",""))
                        c_s, c_d = st.columns(2)
                        with c_s: upd  = st.form_submit_button("💾 更新", type="primary", width="stretch")
                        with c_d: del_ = st.form_submit_button("🗑️ 削除", width="stretch")

                    if upd:
                        ok, msg = update_weight_record(
                            rid, str(e_date), str(target["record_time"]),
                            e_pname, e_nominal, e_meas, e_worker, e_note
                        )
                        if ok: _flash("wt_edit", f"✅ {msg}", "success"); st.rerun()
                        else:  st.error(f"❌ {msg}")
                    if del_:
                        ok, msg = delete_weight_record(rid)
                        if ok: _flash("wt_list", f"✅ {msg}", "success"); st.rerun()
                        else:  st.error(f"❌ {msg}")
        else:
            st.info("該当するデータがありません")

    with t_bulk:
        _wgt_range_b, _wgt_to_b = date_range_filter("weight_bulk", 30)
        _wgt_recs_b = get_weight_records(date_from=_wgt_range_b, date_to=_wgt_to_b)
        _prods_wgt = [""] + [p["name"] for p in get_all_products()]

        def _weight_update(row, orig):
            from database import update_weight_record
            try:
                return update_weight_record(
                    int(row["id"]),
                    str(row.get("record_date", orig.get("record_date",""))),
                    str(orig.get("record_time","00:00")),
                    str(row.get("product_name", orig.get("product_name",""))),
                    float(orig.get("nominal_g", 0)),
                    float(row.get("measured_g", orig.get("measured_g",0))),
                    str(row.get("worker_name", orig.get("worker_name",""))),
                    str(row.get("note", orig.get("note",""))),
                )
            except Exception as ex:
                return False, str(ex)

        _bulk_edit_section(
            "weight", _wgt_recs_b,
            [
                ("record_date",  "検査日",    "date",   {"format": "YYYY-MM-DD"}),
                ("product_name", "製品名",    "select", {"options": _prods_wgt}),
                ("measured_g",   "実測重量(g)","number", {"step": 0.1, "format": "%.1f"}),
                ("worker_name",  "記録者",    "text",   {}),
                ("note",         "備考",      "text",   {}),
            ],
            id_col="id", update_fn=_weight_update,
        )

    with t_st:
        d_from2, d_to2 = date_range_filter("wt_st")
        pname_f = st.selectbox("製品フィルタ",
                                ["全製品"] + get_product_display_names(products),
                                key="wt_st_prod")
        pname_q = None if pname_f == "全製品" else pname_f
        stats   = get_weight_stats(date_from=d_from2, date_to=d_to2, product_name=pname_q)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("測定件数",   f"{stats.get('total') or 0}件")
        c2.metric("合格率",     safe_rate(stats.get("pass_count") or 0, stats.get("total") or 0))
        c3.metric("平均実測",   f"{stats.get('avg_measured') or 0:.1f}g")
        c4.metric("平均差分",   f"{stats.get('avg_diff') or 0:+.1f}g")

        prod_for_chart = find_product_by_display(pname_f, products) if pname_f != "全製品" else None
        nom_for_chart  = float(prod_for_chart["nominal_g"]) if prod_for_chart else None
        weight_line_chart(get_weight_daily_avg(30, product_name=pname_q), nom_for_chart)


# ============================================================
#  クレーム管理
# ============================================================
def page_complaints() -> None:
    st.title("📋 クレーム管理")
    t_in, t_list, t_st = st.tabs(["📝 新規登録", "📋 一覧・編集・削除", "📊 統計"])

    CATS    = ["異物混入","品質劣化","表示不備","味・臭いの異常","包装不良","その他"]
    workers = [u["display_name"] for u in get_all_users()]

    with t_in:
        with st.form("comp_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                recv  = st.date_input("📅 受付日", value=date.today())
                cust  = st.text_input("🏢 顧客名 *")
            with c2:
                cat    = st.selectbox("📂 分類 *", CATS)
                status = st.selectbox("🔄 状況",
                                       ["open","in_progress","closed"],
                                       format_func=status_label)
                assign = st.selectbox("👤 担当者", workers) if workers else st.text_input("担当者")
            content  = st.text_area("📝 クレーム内容 *", height=100)
            response = st.text_area("📝 対応内容（任意）", height=70)
            sub = st.form_submit_button("💾 登録する", type="primary", width="stretch")

        _show_flash("comp_save")
        if sub:
            errors = []
            e = validate_not_empty(cust, "顧客名")
            if e: errors.append(e)
            e = validate_not_empty(content, "クレーム内容")
            if e: errors.append(e)
            show_errors(errors)
            if not errors:
                ok, msg = save_complaint(
                    str(recv), cust, None, "",
                    cat, content, response, status, assign, current_uid()
                )
                if ok:
                    _flash("comp_save", f"✅ {msg}", "success")
                    st.rerun()
                else:
                    st.error(f"❌ {msg}")

    with t_list:
        _show_flash("comp_list")
        _show_flash("comp_edit")
        c1, c2 = st.columns(2)
        with c1: d_from, d_to = date_range_filter("c_list", 90)
        with c2:
            f_st = st.selectbox("ステータス",
                                 ["全て","open","in_progress","closed"],
                                 format_func=lambda x: "全て" if x == "全て" else status_label(x),
                                 key="c_f_st")
        recs = get_complaints(
            status=None if f_st == "全て" else f_st,
            date_from=d_from, date_to=d_to
        )
        if recs:
            from report import comp_to_excel
            st.download_button("📥 Excel", comp_to_excel(recs),
                                file_name=f"クレーム_{d_from}_{d_to}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="c_xl_dl")
            for r in recs:
                with st.expander(
                    f"{r['receive_date']}  ｜  {r['customer_name']}  "
                    f"｜  {r.get('category','')}  {status_label(r.get('status',''))}"
                ):
                    cl, cr = st.columns([2, 1])
                    with cl:
                        st.markdown(f"**内容：** {r.get('content','')}")
                        if r.get("response"):
                            st.markdown(f"**対応：** {r['response']}")
                    with cr:
                        if is_admin():
                            with st.form(f"cs_{r['id']}"):
                                new_st = st.selectbox(
                                    "ステータス変更",
                                    ["open","in_progress","closed"],
                                    index=["open","in_progress","closed"].index(r.get("status","open")),
                                    format_func=status_label,
                                    key=f"csel_{r['id']}"
                                )
                                new_resp = st.text_input("対応内容", value=r.get("response",""),
                                                          key=f"cresp_{r['id']}")
                                c_upd, c_del = st.columns(2)
                                with c_upd:
                                    upd_b = st.form_submit_button("💾 更新", type="primary", width="stretch")
                                with c_del:
                                    del_b = st.form_submit_button("🗑️ 削除", width="stretch")

                            if upd_b:
                                ok, msg = update_complaint_status(r["id"], new_st, new_resp)
                                if ok: _flash("comp_edit", f"✅ {msg}", "success"); st.rerun()
                                else:  st.error(f"❌ {msg}")
                            if del_b:
                                ok, msg = delete_complaint(r["id"])
                                if ok: _flash("comp_list", f"✅ {msg}", "success"); st.rerun()
                                else:  st.error(f"❌ {msg}")
        else:
            st.info("該当するクレームがありません")

    with t_st:
        ms = date.today().replace(day=1).isoformat()
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("#### 📊 今月クレーム分類")
            complaint_pie(get_complaint_stats(date_from=ms))
        with c2:
            st.markdown("#### 📈 月別件数")
            monthly_bar(get_monthly_complaint_counts(), "cnt", "件数", "#e53935")



# ============================================================
#  日報（製造環境記録）ページ
# ============================================================
_DAILY_CHECKS = [
    ("boil_check",    "boil_note",    "🔥 ボイル連続工程の確認"),
    ("expiry_check",  "expiry_note",  "📅 賞味期限印字の抜取検査"),
    ("seal_check",    "seal_note",    "🔒 シール検査"),
    ("metal_check",   "metal_note",   "🔍 金属検知機の稼働状況"),
    ("print_check",   "print_note",   "📦 箱詰め印字状況"),
    ("outside_check", "outside_note", "🌿 工場外周環境"),
]

_FREE_SECTIONS = [
    "その日起こったこと",
    "雑記",
    "簡単な機器のメンテナンス",
    "工場の外周環境",
    "有害生物の発生状況",
    "ライン異常の記録",
]


def _daily_check_row(ck: str, cn: str, lbl: str,
                      existing: dict | None) -> tuple[bool, str]:
    """1チェック項目のUI。(has_issue, note) を返す。"""
    saved_check = bool(existing.get(ck, 0)) if existing else False
    saved_note  = str(existing.get(cn, "") or "") if existing else ""

    st.markdown(
        f'<div style="font-weight:700;font-size:14px;'
        f'margin-bottom:4px;">{lbl}</div>',
        unsafe_allow_html=True
    )
    col_a, col_b = st.columns([1, 2])

    with col_a:
        # radio ボタンで選択（label_visibility 不要・全バージョン対応）
        choice = st.radio(
            lbl,
            options=["✅ 異常なし", "⚠️ 異常あり"],
            index=1 if saved_check else 0,
            key=f"chk_{ck}",
            horizontal=True,
            label_visibility="hidden",
        )
        has_issue = (choice == "⚠️ 異常あり")

    with col_b:
        # 「異常なし」でも備考・処置内容を入力できる（常に有効）
        if has_issue:
            ph = "処置内容を記入してください ※異常ありの場合は必須"
        else:
            ph = "備考・特記事項があれば記入（任意）"
        note = st.text_input(
            "備考・処置内容",
            value=saved_note,
            placeholder=ph,
            key=f"note_{cn}",
            label_visibility="hidden",
        )
        if has_issue and not note.strip():
            st.caption("⚠️ 処置内容の記入を推奨します")

    # 異常なし・備考ありの場合も保存する
    return has_issue, note



# ============================================================
#  日報（製造環境記録）ページ - UI大幅刷新版（文字化け修正版）
# ============================================================
_DAILY_CHECKS = [
    ("boil_check",    "boil_note",    "🔥 ボイル連続工程の確認"),
    ("expiry_check",  "expiry_note",  "📅 賞味期限印字の抜取検査"),
    ("seal_check",    "seal_note",    "🔒 シール検査"),
    ("metal_check",   "metal_note",   "🔍 金属検知機の稼働状況"),
    ("print_check",   "print_note",   "📦 箱詰め印字状況"),
    ("outside_check", "outside_note", "🌿 工場外周環境"),
]

_FREE_SECTIONS = [
    "その日起こったこと", "雑記", "簡単な機器のメンテナンス",
    "工場の外周環境", "有害生物の発生状況", "ライン異常の記録",
]

def _daily_check_row(ck: str, cn: str, lbl: str, existing: dict | None):
    saved_check = bool(existing.get(ck, 0)) if existing else False
    saved_note  = str(existing.get(cn, "") or "") if existing else ""

    st.markdown(f'<div style="font-weight:700;font-size:14px;margin-bottom:4px;">{lbl}</div>', unsafe_allow_html=True)
    col_a, col_b = st.columns([1, 2])

    with col_a:
        choice = st.radio(
            lbl, options=["✅ 異常なし", "⚠️ 異常あり"],
            index=1 if saved_check else 0, key=f"chk_{ck}",
            horizontal=True, label_visibility="hidden",
        )
        has_issue = (choice == "⚠️ 異常あり")

    with col_b:
        ph = "処置内容を記入してください（異常あり時推奨）" if has_issue else "備考・特記事項があれば記入（任意）"
        note = st.text_input("備考・処置内容", value=saved_note, placeholder=ph, key=f"note_{cn}", label_visibility="hidden")

    return has_issue, note

def page_daily() -> None:
    st.title("📘 日報（製造環境記録）")
    t_in, t_list = st.tabs(["📝 入力・編集", "📋 一覧・帳票確認・承認"])
    workers = [u["display_name"] for u in get_all_users()]

    # ── 入力・編集タブ ────────────────────────────────────
    with t_in:
        _goto = st.session_state.pop("dr_edit_goto", None)
        _default_date = date.fromisoformat(_goto) if _goto else date.today()

        c_date, c_mode = st.columns([2, 1])
        with c_date:
            rec_date = st.date_input("📅 記録日", value=_default_date, key="dr_date")
        dt_str = str(rec_date)

        existing = get_daily_report_by_date(dt_str)
        with c_mode:
            st.markdown("<br>", unsafe_allow_html=True)
            if existing:
                st.markdown('<span style="background:#fef3c7;color:#92400e;padding:4px 12px;border-radius:20px;font-size:12px;font-weight:700;">✏️ 編集モード</span>', unsafe_allow_html=True)
            else:
                st.markdown('<span style="background:#dcfce7;color:#166534;padding:4px 12px;border-radius:20px;font-size:12px;font-weight:700;">🆕 新規作成</span>', unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("### ✅ 製造工程チェック項目")
        st.caption("各項目の状態を選択してください。異常ありの場合は処置内容を記入してください。")

        results = {}
        for ck, cn, lbl in _DAILY_CHECKS:
            results[(ck, cn)] = _daily_check_row(ck, cn, lbl, existing)
            st.markdown('<hr style="border:none;border-top:1px solid #f3f4f6;margin:8px 0;">', unsafe_allow_html=True)

        issues_found = [lbl for (ck, cn), (hi, _) in results.items() for ck2, cn2, lbl in _DAILY_CHECKS if ck == ck2 and hi]

        if issues_found:
            st.markdown(
                f'<div style="background:#fdecea;border:2px solid #e53935;border-radius:10px;padding:12px 18px;margin:12px 0;">'
                f'<b>⚠️ 異常あり項目（{len(issues_found)}件）：</b><br>' + "<br>".join(f"　• {i}" for i in issues_found) + "</div>",
                unsafe_allow_html=True
            )
        else:
            st.markdown('<div style="background:#e6f7f2;border:1.5px solid #0d9e6e;border-radius:10px;padding:10px 18px;margin:12px 0;font-weight:600;">✅ 全項目異常なし</div>', unsafe_allow_html=True)

        st.markdown("---")
        st.markdown("### 📝 自由記述欄")
        saved_free = str(existing.get("free_note", "") or "") if existing else ""
        free_note = st.text_area(
            "自由記述", value=saved_free, height=180,
            placeholder="【その日起こったこと】\n\n【有害生物の発生状況】\n\n【工場外周環境】\n\n【ライン異常の記録】\n\n【機器メンテナンス】\n\n【雑記】",
            key="dr_free",
        )

        st.markdown("---")
        st.markdown("### 👤 作成者 / 確認者")
        col_aut, col_rev = st.columns(2)

        saved_author   = str(existing.get("author_name", "") or "") if existing else ""
        saved_reviewer = str(existing.get("reviewer_name", "") or "") if existing else ""

        with col_aut:
            st.markdown("**作成者**")
            if workers:
                def_idx_a = workers.index(saved_author) if saved_author in workers else 0
                author = st.selectbox("作成者", workers, index=def_idx_a, key="dr_author", label_visibility="hidden")
            else:
                author = st.text_input("作成者", value=saved_author, key="dr_author_t")

        with col_rev:
            st.markdown("**確認者**")
            rev_opts = ["（空白・未確認）"] + workers
            if workers:
                def_idx_r = rev_opts.index(saved_reviewer) if saved_reviewer in rev_opts else 0
                reviewer = st.selectbox("確認者", rev_opts, index=def_idx_r, key="dr_reviewer", label_visibility="hidden")
            else:
                reviewer = st.text_input("確認者", value=saved_reviewer, key="dr_rev_t")
            if reviewer == "（空白・未確認）": reviewer = ""

        st.markdown("---")
        _show_flash("dr_save")

        btn_label = f"💾 {'上書き保存（編集モード）' if existing else '新規保存'}"
        if st.button(btn_label, type="primary", key="dr_save_btn", width="stretch"):
            ok, msg = save_daily_report(
                dt_str,
                int(results[("boil_check", "boil_note")][0]), results[("boil_check", "boil_note")][1],
                int(results[("expiry_check", "expiry_note")][0]), results[("expiry_check", "expiry_note")][1],
                int(results[("seal_check", "seal_note")][0]), results[("seal_check", "seal_note")][1],
                int(results[("metal_check", "metal_note")][0]), results[("metal_check", "metal_note")][1],
                int(results[("print_check", "print_note")][0]), results[("print_check", "print_note")][1],
                int(results[("outside_check", "outside_note")][0]), results[("outside_check", "outside_note")][1],
                free_note, author, reviewer, current_uid()
            )
            if ok:
                _flash("dr_save", f"✅ {msg}", "success")
                st.rerun()
            else:
                st.error(f"❌ {msg}")

    # ── 一覧・帳票確認・承認タブ（表示修正版） ────────────────
    with t_list:
        from database import get_unapproved_daily_reports, approve_daily_report, add_daily_comment, get_daily_comments
        from report import daily_to_excel, generate_daily_pdf, _dl_daily_pdf

        _show_flash("dr_list")

        # 未承認日報サマリー（ワンクリックカード）
        unapproved_list = get_unapproved_daily_reports(limit=20)
        if unapproved_list:
            st.markdown(
                f'<div style="background:#fff8e1;border-left:4px solid #f59e0b;border-radius:8px;padding:10px 16px;margin-bottom:12px;">'
                f'<b>⚠️ 未承認の日報が {len(unapproved_list)} 件あります（クリックで選択可能）</b></div>',
                unsafe_allow_html=True
            )
            card_cols = st.columns(min(len(unapproved_list), 5))
            for ci, ur in enumerate(unapproved_list[:5]):
                with card_cols[ci]:
                    if st.button(f"📅 {ur['record_date']}\n👤 {ur.get('author_name','')}", key=f"card_ur_{ur['id']}", width="stretch"):
                        st.session_state["selected_dr_id"] = ur["id"]
                        st.rerun()

        # 検索フィルター
        d_from, d_to = date_range_filter("dr_list", 30)
        recs = get_daily_reports(date_from=d_from, date_to=d_to)

        if not recs:
            st.info("該当する期間の日報がありません")
        else:
            # 日報選択
            opts = {
                f"{'✅ 承認済' if r.get('approved_at') else '⚠️ 未承認'} ｜ 📅 {r['record_date']} ｜ 作成: {r.get('author_name','')} ｜ 確認: {r.get('reviewer_name','') or '未'}" : r["id"]
                for r in recs
            }
            
            sel_id_default = st.session_state.get("selected_dr_id", recs[0]["id"])
            default_index = 0
            for idx, (k, v) in enumerate(opts.items()):
                if v == sel_id_default:
                    default_index = idx; break

            st.markdown("##### 🔍 確認・承認する日報を選択")
            sel_key = st.selectbox("日報選択", list(opts.keys()), index=default_index, key="dr_select_main")
            sel_id = opts[sel_key]
            target = get_daily_report_by_id(sel_id)

            if target:
                _rd = target["record_date"]
                _is_approved = bool(target.get("approved_at"))

                st.markdown("---")
                st.markdown("#### ⚙️ 承認・操作アクション")
                ac1, ac2, ac3 = st.columns([3, 2, 2])

                with ac1:
                    if _is_approved:
                        st.success(f"✅ **承認済み** （確認者: {target.get('approved_by','')} ／ 承認日時: {target.get('approved_at','')[:16]}）")
                    else:
                        _approvers = [u["display_name"] for u in get_all_users()]
                        _cur_user  = current_display_name()
                        _ap_idx    = _approvers.index(_cur_user) if _cur_user in _approvers else 0
                        
                        c_sel_ap, c_btn_ap = st.columns([2, 2])
                        with c_sel_ap:
                            sel_ap_name = st.selectbox("確認者(承認者)", _approvers, index=_ap_idx, key=f"top_ap_{_rd}", label_visibility="collapsed")
                        with c_btn_ap:
                            if st.button("✅ この日報を承認する", key=f"top_ap_btn_{_rd}", type="primary", width="stretch"):
                                ok_ap, msg_ap = approve_daily_report(_rd, sel_ap_name)
                                if ok_ap:
                                    _flash("dr_list", f"✅ {msg_ap}", "success")
                                    st.rerun()
                                else: st.error(msg_ap)

                with ac2:
                    if st.button("📄 PDFダウンロード", key=f"pdf_top_{sel_id}", width="stretch"):
                        try:
                            pdf_b = generate_daily_pdf(target, include_qc=True)
                            st.download_button("⬇ PDFファイル保存", pdf_b, file_name=f"製造日報_{_rd}.pdf", mime="application/pdf", key=f"pdf_dl_btn_{sel_id}")
                        except Exception as e: st.error(f"PDF生成エラー: {e}")

                with ac3:
                    col_ed, col_del = st.columns(2)
                    with col_ed:
                        if st.button("✏️ 編集", key=f"edit_top_{sel_id}", width="stretch"):
                            st.session_state["dr_edit_goto"] = _rd
                            st.session_state.page = "daily"
                            st.rerun()
                    with col_del:
                        if st.button("🗑️ 削除", key=f"del_top_{sel_id}", width="stretch"):
                            ok_d, msg_d = delete_daily_report(sel_id)
                            if ok_d:
                                _flash("dr_list", f"✅ {msg_d}", "success")
                                st.rerun()
                            else: st.error(msg_d)

                st.markdown("---")
                st.markdown("### 📋 帳票プレビュー")

                # HTML文字化け対策（インデント・コメント完全除去）
                preview_html = f"""<div style="background:#ffffff; border:2px solid #1a3a6e; border-radius:12px; padding:24px; box-shadow:0 4px 12px rgba(0,0,0,0.08); margin-bottom:20px;"><div style="text-align:center; border-bottom:3px double #1a3a6e; padding-bottom:10px; margin-bottom:16px;"><h2 style="color:#1a3a6e; margin:0; font-size:22px; font-weight:800;">製 造 環 境 記 録 表</h2><div style="font-size:12px; color:#666; margin-top:4px;">記録日：<b>{_rd}</b> ｜ 作成者：<b>{target.get('author_name','')}</b> ｜ 確認者：<b>{target.get('reviewer_name','') or '（未記入）'}</b></div></div><div style="margin-bottom:16px;"><div style="background:#1a3a6e; color:white; padding:6px 12px; font-size:13px; font-weight:700; border-radius:6px 6px 0 0;">■ 製造工程チェック</div><table style="width:100%; border-collapse:collapse; font-size:13px;">"""

                for ck, cn, lbl in _DAILY_CHECKS:
                    v = target.get(ck, 0)
                    n = target.get(cn, "") or "─"
                    icon = "⚠️" if v else "✅"
                    res_txt = "異常あり" if v else "異常なし"
                    bg_col = "#ffebee" if v else "#ffffff"
                    txt_col = "#c62828" if v else "#2e7d32"

                    preview_html += f"""<tr style="background:{bg_col}; border-bottom:1px solid #e0e0e0;"><td style="padding:8px 12px; font-weight:600; width:35%;">{lbl}</td><td style="padding:8px 12px; color:{txt_col}; font-weight:700; width:20%;">{icon} {res_txt}</td><td style="padding:8px 12px; color:#444; width:45%;">処置: {n}</td></tr>"""

                free_raw = target.get("free_note", "") or "（記載なし）"
                preview_html += f"""</table></div><div style="border:1px solid #1a3a6e; border-radius:6px; overflow:hidden; margin-bottom:10px;"><div style="background:#eef2fa; color:#1a3a6e; padding:6px 12px; font-size:13px; font-weight:700; border-bottom:1px solid #1a3a6e;">■ 記事・特記事項</div><div style="padding:12px; font-size:13px; color:#222; white-space:pre-wrap; background:#fafafa;">{free_raw}</div></div></div>"""

                st.markdown(preview_html, unsafe_allow_html=True)

                st.markdown("---")
                st.markdown("### 💬 コメント・申し送り（質疑・指導履歴）")

                comments = get_daily_comments(_rd)
                if comments:
                    for cm in comments:
                        role_badge = "👔 管理者/確認者" if cm.get("role") == "manager" else "🏭 現場/作成者"
                        bg_c = "#e8f5e9" if cm.get("role") == "manager" else "#f0f4ff"
                        border_c = "#81c784" if cm.get("role") == "manager" else "#64b5f6"
                        
                        st.markdown(
                            f'<div style="background:{bg_c}; border-left:4px solid {border_c}; border-radius:8px; padding:10px 14px; margin-bottom:8px;">'
                            f'<div style="font-size:12px; color:#555; margin-bottom:4px;"><b>{cm.get("author","")}</b> （{role_badge}） ｜ {str(cm.get("created_at",""))[:16]}</div>'
                            f'<div style="font-size:14px; color:#111; white-space:pre-wrap;">{cm.get("comment","")}</div>'
                            f'</div>',
                            unsafe_allow_html=True
                        )
                else:
                    st.caption("まだコメントはありません。作成者への連絡や確認メモを残せます。")

                with st.form(f"cm_form_{_rd}", clear_on_submit=True):
                    c_c1, c_c2 = st.columns([1, 2])
                    with c_c1:
                        cm_author = st.selectbox("発言者", workers, key=f"c_aut_{_rd}") if workers else st.text_input("発言者名")
                        cm_role   = st.selectbox("立場", ["staff（現場/作成者）", "manager（確認者/管理者）"], key=f"c_role_{_rd}")
                    with c_c2:
                        cm_text = st.text_area("コメントを入力", height=70, placeholder="指示・指摘事項、質問、申し送りなど自由に入力できます", key=f"c_txt_{_rd}")

                    if st.form_submit_button("💬 コメントを投稿する", type="primary", width="stretch"):
                        if cm_text.strip():
                            r_val = "manager" if "manager" in cm_role else "staff"
                            ok_c, msg_c = add_daily_comment(_rd, cm_author, cm_text, r_val)
                            if ok_c:
                                st.success("✅ コメントを投稿しました")
                                st.rerun()
                            else: st.error(msg_c)
                        else: st.warning("コメントを入力してください")




# ============================================================
#  月次レポート
# ============================================================
def page_monthly() -> None:
    st.title("📅 月次レポート")
    ms    = date.today().replace(day=1).isoformat()
    today = str(date.today())

    ph_s = get_ph_stats(date_from=ms, date_to=today)
    w_s  = get_water_stats(date_from=ms, date_to=today)
    wt_s = get_weight_stats(date_from=ms, date_to=today)
    comp = get_complaints(date_from=ms, date_to=today)

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("PH測定件数",  f"{ph_s.get('total') or 0}件")
    c2.metric("PH合格率",    safe_rate(ph_s.get("pass_count") or 0, ph_s.get("total") or 0))
    c3.metric("DPD測定件数", f"{w_s.get('total') or 0}件")
    c4.metric("重量測定件数",f"{wt_s.get('total') or 0}件")
    c5.metric("クレーム件数",f"{len(comp)}件")

    # 発注サマリー
    try:
        from database import get_purchase_orders as _get_pos
        _pos = _get_pos(status="発注中")
        if _pos:
            st.markdown("---")
            st.markdown("#### 🛒 発注中の案件")
            _pc1, _pc2, _pc3 = st.columns(3)
            _pc1.metric("発注中件数", f"{len(_pos)}件")
            _pc2.metric("発注中合計", f"¥{sum(p.get('total',0) for p in _pos):,.0f}")
            _pc3.metric("最新発注日", max(p.get('order_date','') for p in _pos))
    except Exception:
        pass

    # ── 未承認日報セクション（管理者向け） ──────────────────
    try:
        from database import get_unapproved_daily_reports, approve_daily_report
        _unapproved = get_unapproved_daily_reports(limit=10)
        if _unapproved:
            st.markdown("---")
            st.markdown(
                f'<div style="background:#fff8e1;border-left:4px solid #f59e0b;'
                f'border-radius:8px;padding:10px 16px;margin-bottom:8px;">'
                f'<b>📋 未承認の日報が {len(_unapproved)} 件あります</b></div>',
                unsafe_allow_html=True
            )
            for _ur in _unapproved:
                _ur_date = _ur.get("record_date","")
                _ur_auth = _ur.get("author_name","（不明）")
                _uc1, _uc2, _uc3 = st.columns([3, 2, 2])
                with _uc1:
                    st.markdown(
                        f"**{_ur_date}**　作成者：{_ur_auth}",
                    )
                with _uc2:
                    if st.button("📄 日報を確認", key=f"dash_view_{_ur_date}",
                                  width="stretch"):
                        st.session_state.page = "daily"
                        st.session_state.daily_review_date = _ur_date
                        st.rerun()
                with _uc3:
                    _approvers = [u["display_name"] for u in get_all_users()]
                    _cur_user  = current_display_name()
                    _ap_idx    = (_approvers.index(_cur_user)
                                  if _cur_user in _approvers else 0)
                    _sel_ap = st.selectbox(
                        "確認者",
                        _approvers, index=_ap_idx,
                        key=f"dash_ap_{_ur_date}",
                        label_visibility="collapsed",
                    )
                    if st.button(f"✅ 承認", key=f"dash_approve_{_ur_date}",
                                  type="primary", width="stretch"):
                        _ok, _msg = approve_daily_report(_ur_date, _sel_ap)
                        if _ok:
                            st.success(f"✅ {_msg}")
                            st.rerun()
                        else:
                            st.error(f"❌ {_msg}")
                st.divider()
        else:
            # 未承認なし → 簡潔に表示
            _today_rep = get_daily_reports(date_from=today, date_to=today)
            if _today_rep:
                _tr = _today_rep[0]
                _ap = _tr.get("approved_at","")
                if _ap:
                    st.info(f"✅ 本日の日報は承認済みです（確認者：{_tr.get('approved_by','')}）")
            else:
                st.warning("📋 本日の日報がまだ作成されていません")
    except Exception as _e:
        pass

    c_l, c_r = st.columns(2)
    with c_l:
        st.markdown("#### 📈 PH推移（今月）")
        ph_line_chart(get_ph_daily_avg(31))
    with c_r:
        st.markdown("#### 💧 DPD推移（今月）")
        dpd_line_chart(get_water_daily_avg(31))

    c3, c4 = st.columns(2)
    with c3:
        st.markdown("#### 📊 クレーム分類")
        complaint_pie(get_complaint_stats(date_from=ms))
    with c4:
        st.markdown("#### 📈 月別クレーム件数")
        monthly_bar(get_monthly_complaint_counts(), "cnt", "件数")

    st.info("💡 PDF / Excel は 📄 レポート出力 ページから生成できます")


# ============================================================
#  メインルーティング
# ============================================================
render_sidebar()


# ============================================================
#  社内共有ページ
# ============================================================
_SHARE_CATS = ["ご指摘共有", "共有事項"]


def page_shared() -> None:
    st.title("📢 社内共有")
    t_new, t_list, t_member = st.tabs(["➕ 新規作成・編集", "📋 一覧・出力", "👥 確認メンバー管理"])

    members = get_share_members()

    # ════════════════════════════════════════════════════════
    #  タブ1: 新規作成 / 編集
    # ════════════════════════════════════════════════════════
    with t_new:
        # 編集モード（一覧タブから遷移）
        edit_id  = st.session_state.pop("shared_edit_id", None)
        existing = get_shared_post_by_id(edit_id) if edit_id else None

        def _sv(k, default=""):
            return existing.get(k, default) if existing else default

        mode_label = "✏️ 編集モード" if existing else "🆕 新規作成"
        st.markdown(
            f'<span style="background:{"#fef3c7" if existing else "#dcfce7"};'
            f'color:{"#92400e" if existing else "#166534"};'
            f'padding:4px 14px;border-radius:20px;font-size:12px;font-weight:700;">'
            f'{mode_label}</span>',
            unsafe_allow_html=True
        )
        st.markdown("---")

        # 基本情報
        col_cat, col_title = st.columns([1, 3])
        with col_cat:
            st.markdown("**種別**")
            cat_idx = _SHARE_CATS.index(_sv("category", _SHARE_CATS[0]))                       if _sv("category") in _SHARE_CATS else 0
            category = st.selectbox("種別", _SHARE_CATS,
                                     index=cat_idx, key="sh_cat",
                                     label_visibility="hidden")
        with col_title:
            st.markdown("**件名**")
            title = st.text_input("件名", value=_sv("title"),
                                   key="sh_title", label_visibility="hidden",
                                   placeholder="件名を入力してください")

        col_cust, col_prod = st.columns(2)
        with col_cust:
            st.markdown("**顧客名**")
            customer = st.text_input("顧客名", value=_sv("customer"),
                                      key="sh_customer", label_visibility="hidden")
        with col_prod:
            st.markdown("**製品名**")
            product_name = st.text_input("製品名", value=_sv("product_name"),
                                          key="sh_product", label_visibility="hidden")

        col_dt, col_loc = st.columns(2)
        with col_dt:
            st.markdown("**発生日時**")
            incident_dt = st.text_input("発生日時", value=_sv("incident_dt"),
                                         key="sh_dt", label_visibility="hidden",
                                         placeholder="例: 2025-01-15 14:30")
        with col_loc:
            st.markdown("**発生場所**")
            location = st.text_input("発生場所", value=_sv("location"),
                                      key="sh_loc", label_visibility="hidden",
                                      placeholder="例: 製造ライン2号機")

        st.markdown("---")
        st.markdown("**概要・詳細**")
        summary = st.text_area(
            "概要", value=_sv("summary"),
            height=160, key="sh_summary",
            label_visibility="hidden",
            placeholder="発生した状況・原因・対応内容などを記入してください"
        )

        # 写真アップロード（最大4枚）
        st.markdown("---")
        st.markdown("**📷 写真添付（最大4枚・自動リサイズ）**")
        st.caption("JPEG / PNG 対応。各写真は自動的に適切なサイズにリサイズされます。")

        uploaded = []
        photo_cols = st.columns(4)
        for i, col in enumerate(photo_cols, 1):
            with col:
                f = st.file_uploader(f"写真 {i}", type=["jpg","jpeg","png"],
                                      key=f"sh_photo{i}",
                                      label_visibility="visible")
                if f:
                    uploaded.append((f.read(), f.name))
                else:
                    # 編集時は既存写真を保持
                    if existing:
                        blob = existing.get(f"photo{i}")
                        fname = existing.get(f"photo{i}_name", "")
                        if blob:
                            uploaded.append((blob, fname))
                            st.image(blob, caption=fname, width="stretch")
                        else:
                            uploaded.append((None, ""))
                    else:
                        uploaded.append((None, ""))

        def _resize_photo(blob: bytes, max_px: int = 1200) -> bytes:
            """写真を最大max_px×max_pxにリサイズしてJPEGバイト列で返す"""
            try:
                from PIL import Image as PILImage
                img = PILImage.open(io.BytesIO(blob))
                img.thumbnail((max_px, max_px), PILImage.LANCZOS)
                out = io.BytesIO()
                img.save(out, format="JPEG", quality=85)
                return out.getvalue()
            except ImportError:
                return blob  # Pillowなければそのまま
            except Exception:
                return blob

        # 保存ボタン
        st.markdown("---")
        _show_flash("sh_save")
        btn_lbl = f"💾 {'更新する' if existing else '登録する'}"
        if st.button(btn_lbl, type="primary", key="sh_save_btn", width="stretch"):
            # 写真リサイズ
            photos_ready = []
            for blob, fname in uploaded:
                if blob:
                    photos_ready.append((_resize_photo(blob), fname))
                else:
                    photos_ready.append((None, ""))

            if not title.strip():
                st.error("❌ 件名を入力してください")
            else:
                if existing:
                    ok, msg = update_shared_post(
                        edit_id, category, title, customer,
                        product_name, incident_dt, location,
                        summary, photos_ready
                    )
                else:
                    ok, msg = save_shared_post(
                        category, title, customer, product_name,
                        incident_dt, location, summary,
                        photos_ready, current_uid()
                    )
                if ok:
                    _flash("sh_save", f"✅ {msg}", "success")
                    st.rerun()
                else:
                    st.error(f"❌ {msg}")

    # ════════════════════════════════════════════════════════
    #  タブ2: 一覧・出力
    # ════════════════════════════════════════════════════════
    with t_list:
        _show_flash("sh_list")

        # フィルター
        col_cat_f, col_df, col_dt2 = st.columns([1, 1, 1])
        with col_cat_f:
            cat_filter = st.selectbox("種別フィルター",
                                       ["全て"] + _SHARE_CATS,
                                       key="sh_cat_filter")
        with col_df:
            d_from = st.date_input("開始日", value=date.today().replace(day=1),
                                    key="sh_d_from")
        with col_dt2:
            d_to = st.date_input("終了日", value=date.today(), key="sh_d_to")

        posts = get_shared_posts(
            date_from=str(d_from), date_to=str(d_to),
            category=cat_filter if cat_filter != "全て" else None
        )

        if not posts:
            st.info("この期間の共有情報はありません")
        else:
            # 一覧表示
            rows_disp = [{
                "ID":     p["id"],
                "種別":   p.get("category",""),
                "件名":   p.get("title",""),
                "顧客名": p.get("customer",""),
                "製品名": p.get("product_name",""),
                "発生日時": p.get("incident_dt",""),
                "作成日": (p.get("created_at","") or "")[:10],
            } for p in posts]
            st.dataframe(
                pd.DataFrame(rows_disp).drop(columns=["ID"]), width="stretch", hide_index=True, height=220
            )
            st.markdown("---")

            # 個別操作
            opts = {
                f"[{p.get('category','')}] {p.get('title','')} ({(p.get('created_at','') or '')[:10]})": p["id"]
                for p in posts
            }
            sel = st.selectbox("共有情報を選択",
                                ["── 選択してください ──"] + list(opts.keys()),
                                key="sh_sel")

            if sel != "── 選択してください ──":
                pid    = opts[sel]
                target = get_shared_post_by_id(pid)
                if target:
                    col_pdf, col_xl, col_edit, col_del = st.columns(4)

                    with col_pdf:
                        if st.button("📄 PDF出力", key=f"sh_pdf_{pid}", width="stretch", type="primary"):
                            from report import generate_shared_pdf
                            try:
                                pdf = generate_shared_pdf(target, members)
                                st.download_button(
                                    "⬇ PDF ダウンロード", pdf,
                                    file_name=f"社内共有_{target.get('title',pid)[:20]}.pdf",
                                    mime="application/pdf",
                                    key=f"sh_pdf_dl_{pid}"
                                )
                            except Exception as e:
                                st.error(f"❌ PDF生成失敗: {e}")

                    with col_xl:
                        try:
                            from report import shared_to_excel
                            xl = shared_to_excel(target, members)
                            st.download_button(
                                "📥 Excel出力", xl,
                                file_name=f"社内共有_{target.get('title',pid)[:20]}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key=f"sh_xl_{pid}", width="stretch"
                            )
                        except Exception as e:
                            st.error(f"❌ Excel生成失敗: {e}")

                    with col_edit:
                        if st.button("✏️ 編集", key=f"sh_edit_{pid}", width="stretch"):
                            st.session_state["shared_edit_id"] = pid
                            st.rerun()

                    with col_del:
                        if st.button("🗑️ 削除", key=f"sh_del_{pid}", width="stretch", type="secondary"):
                            ok, msg = delete_shared_post(pid)
                            if ok:
                                _flash("sh_list", f"✅ {msg}", "success")
                                st.rerun()
                            else:
                                st.error(f"❌ {msg}")

                    # 内容プレビュー
                    with st.expander("📋 内容を確認", expanded=False):
                        st.markdown(f"**種別：** {target.get('category','')}　**件名：** {target.get('title','')}")
                        st.markdown(f"**顧客名：** {target.get('customer','')}　**製品名：** {target.get('product_name','')}")
                        st.markdown(f"**発生日時：** {target.get('incident_dt','')}　**発生場所：** {target.get('location','')}")
                        if target.get("summary"):
                            st.markdown("**概要：**")
                            st.markdown(
                                f'<div style="background:#f9fafb;border:1px solid #e5e7eb;'
                                f'border-radius:8px;padding:12px;white-space:pre-wrap;'
                                f'font-size:13px;">{target["summary"]}</div>',
                                unsafe_allow_html=True
                            )
                        # 写真プレビュー
                        photo_blobs = [
                            target.get(f"photo{i}") for i in range(1,5)
                            if target.get(f"photo{i}")
                        ]
                        if photo_blobs:
                            st.markdown("**添付写真：**")
                            pcols = st.columns(min(len(photo_blobs), 4))
                            for pi, (blob, pcol) in enumerate(
                                zip(photo_blobs, pcols), 1
                            ):
                                with pcol:
                                    st.image(blob, caption=f"写真{pi}", width="stretch")


                    # ── 確認状況 ──────────────────────────────────
                    from database import confirm_shared_post, get_share_confirmations
                    confirmed_names = get_share_confirmations(pid)
                    all_member_names = [m["last_name"] for m in members]

                    st.markdown(
                        '<div style="background:#fff3e0;border-left:4px solid #f57c00;'
                        'padding:8px 12px;font-size:12px;color:#e65100;margin:8px 0;">'
                        '※ 内容を確認。理解した人は「確認済みにする」ボタンを押してください。'
                        '</div>',
                        unsafe_allow_html=True,
                    )

                    if confirmed_names:
                        st.markdown("**確認済みメンバー：**")
                        conf_cols = st.columns(min(len(confirmed_names), 6))
                        for ci, cname in enumerate(confirmed_names):
                            with conf_cols[ci % 6]:
                                st.markdown(
                                    f'<div style="border:1px solid #a5d6a7;border-radius:6px;'
                                    f'background:#e8f5e9;padding:4px 6px;text-align:center;'
                                    f'font-size:12px;margin-bottom:4px;">'
                                    f'<b>{cname}</b><br>'
                                    f'<span style="color:#2e7d32;font-size:11px;">チェック</span>'
                                    f'</div>',
                                    unsafe_allow_html=True,
                                )

                    unconfirmed = [m for m in all_member_names if m not in confirmed_names]
                    if unconfirmed:
                        st.markdown("**未確認：**")
                        unc_cols = st.columns(min(len(unconfirmed), 6))
                        for ci, uname in enumerate(unconfirmed):
                            with unc_cols[ci % 6]:
                                st.markdown(
                                    f'<div style="border:1px solid #e0e0e0;border-radius:6px;'
                                    f'background:#f5f5f5;padding:4px 6px;text-align:center;'
                                    f'font-size:12px;margin-bottom:4px;color:#9e9e9e;">'
                                    f'{uname}</div>',
                                    unsafe_allow_html=True,
                                )

                    c_sel, c_btn = st.columns([3, 2])
                    with c_sel:
                        conf_who = st.selectbox(
                            "確認者を選択",
                            ["―― 選択 ――"] + all_member_names,
                            key=f"sh_conf_who_{pid}",
                            label_visibility="collapsed",
                        )
                    with c_btn:
                        if conf_who != "―― 選択 ――":
                            if conf_who in confirmed_names:
                                st.success(f"✅ {conf_who} は確認済み")
                            elif st.button("✅ 確認済みにする",
                                           key=f"sh_conf_btn_{pid}",
                                           type="primary", width="stretch"):
                                ok_c, msg_c = confirm_shared_post(pid, conf_who)
                                if ok_c:
                                    st.success(msg_c); st.rerun()
                                else:
                                    st.error(msg_c)
    # ════════════════════════════════════════════════════════
    #  タブ3: 確認メンバー管理（苗字登録・削除）
    # ════════════════════════════════════════════════════════
    with t_member:
        st.markdown("#### 👥 確認メンバー（苗字）管理")
        st.caption("PDF/Excelの確認欄（18マス）に表示される苗字を管理します。最大18名まで有効表示されます。")

        # 現在のメンバー表示
        if members:
            st.markdown("**現在登録中のメンバー：**")
            member_cols = st.columns(6)
            for i, m in enumerate(members):
                with member_cols[i % 6]:
                    col_name, col_del_btn = st.columns([2, 1])
                    with col_name:
                        st.markdown(
                            f'<div style="background:#e8eaf6;border-radius:6px;'
                            f'padding:4px 8px;text-align:center;font-size:13px;">'
                            f'{m["last_name"]}</div>',
                            unsafe_allow_html=True
                        )
                    with col_del_btn:
                        if st.button("✕", key=f"del_member_{m['id']}",
                                      help=f"「{m['last_name']}」を削除"):
                            ok, msg = delete_share_member(m["id"])
                            if ok:
                                st.rerun()
        else:
            st.info("まだメンバーが登録されていません")

        st.markdown("---")
        st.markdown("**新しい苗字を追加：**")
        col_inp, col_add = st.columns([3, 1])
        with col_inp:
            new_name = st.text_input("苗字を入力", key="sh_new_member",
                                      placeholder="例: 田中",
                                      label_visibility="hidden")
        with col_add:
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("➕ 追加", key="sh_add_member", type="primary", width="stretch"):
                if new_name.strip():
                    ok, msg = save_share_member(new_name.strip())
                    if ok:
                        st.success(f"✅ {msg}")
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")
                else:
                    st.warning("苗字を入力してください")

        # 一括入力
        st.markdown("---")
        st.markdown("**一括登録（カンマ区切りで複数入力）：**")
        bulk = st.text_input("例: 田中,鈴木,佐藤,高橋", key="sh_bulk_member",
                              label_visibility="hidden")
        if st.button("➕ 一括追加", key="sh_bulk_add"):
            names = [n.strip() for n in bulk.replace("、",",").split(",") if n.strip()]
            if names:
                added, failed = 0, 0
                for n in names:
                    ok, _ = save_share_member(n)
                    if ok: added += 1
                    else:  failed += 1
                if added:
                    st.success(f"✅ {added}名を追加しました" + (f"（{failed}名は既存）" if failed else ""))
                    st.rerun()
            else:
                st.warning("苗字を入力してください")





def page_purchase_orders() -> None:
    from database import (save_purchase_order, get_purchase_orders,
                           get_purchase_order_detail, delete_purchase_order,
                           update_po_status, record_po_issue, get_po_suppliers,
                           get_all_users)
    from report import generate_po_pdf, generate_po_excel
    from datetime import date, timedelta

    # 会社情報（マスタ設定から取得 or デフォルト）
    COMPANY_NAME    = "株式会社丸実屋"
    COMPANY_ADDRESS = "〒989-0842 宮城県刈田郡蔵王町大字塩沢字土ケ市13-1"
    COMPANY_TEL     = "(0224)-33-2303"
    COMPANY_FAX     = "(0224)-33-3061"
    COMPANY_EMAIL   = "info@zao-marumiya.com"

    PO_CATEGORIES = [
        "衛生用品", "清掃用具", "消耗品", "事務用品",
        "原材料", "ITソフト", "その他",
    ]
    PO_STATUSES = ["全て", "発注中", "発注済", "納品済", "キャンセル"]


    st.title("🛒 発注管理")

    # ★ PDF発行済みダウンロードバナー（タブ外に表示 → タブ切り替えでも消えない）
    if st.session_state.get("po_pdf_ready"):
        pdf_bytes, pdf_name = st.session_state.po_pdf_ready
        _bc1, _bc2, _bc3 = st.columns([4, 3, 1])
        with _bc1:
            st.success(st.session_state.get("po_pdf_msg") or "✅ 発注書を発行しました")
        with _bc2:
            st.download_button(
                f"📥 {pdf_name} をダウンロード",
                pdf_bytes,
                file_name=pdf_name,
                mime="application/pdf",
                key="po_pdf_dl_top",
            )
        with _bc3:
            if st.button("✕", key="po_pdf_clear_top"):
                st.session_state.po_pdf_ready = None
                st.session_state.po_pdf_msg   = None
                st.rerun()
        st.divider()

    # session_state 初期化（タブに依存しない）
    if "po_items" not in st.session_state:
        st.session_state.po_items = [
            {"item_name":"","description":"","unit":"個",
             "quantity":1.0,"unit_price":0.0}
        ]
    if "po_pdf_ready" not in st.session_state:
        st.session_state.po_pdf_ready = None   # (bytes, filename)
    if "po_pdf_msg" not in st.session_state:
        st.session_state.po_pdf_msg   = None

    TAB_NEW, TAB_LIST, TAB_HISTORY = st.tabs([
        "➕ 新規発注",
        "📋 発注一覧",
        "📜 発行履歴",
    ])

    # ====================================================
    # タブ1: 新規発注 / 編集
    # ====================================================
    with TAB_NEW:
        # ── 編集モード判定 ───────────────────────────────────
        edit_id = st.session_state.get("po_edit_id")
        edit_po = get_purchase_order_detail(edit_id) if edit_id else None

        if edit_po:
            st.info(f"✏️ 編集モード：{edit_po.get('po_number','')}")
            if st.button("🆕 新規作成に切り替え", key="po_clear_edit"):
                st.session_state.pop("po_edit_id", None)
                st.session_state.po_items = [
                    {"item_name":"","description":"","unit":"個",
                     "quantity":1.0,"unit_price":0.0}
                ]
                st.session_state.po_pdf_ready = None
                st.rerun()
            # 編集データをpo_itemsに読み込む（初回のみ）
            if not st.session_state.get("po_items_loaded"):
                st.session_state.po_items = [
                    {"item_name": it.get("item_name",""),
                     "description": it.get("description",""),
                     "unit": it.get("unit","個"),
                     "quantity": float(it.get("quantity",1)),
                     "unit_price": float(it.get("unit_price",0))}
                    for it in edit_po.get("items",[])
                ]
                st.session_state.po_items_loaded = True

        # ── 基本情報フォーム ──────────────────────────────────
        st.markdown("#### 基本情報")
        c1, c2, c3 = st.columns(3)
        with c1:
            _od_default = date.today()
            if edit_po:
                try:
                    from datetime import datetime as _dt
                    _od_default = _dt.strptime(edit_po["order_date"], "%Y-%m-%d").date()
                except Exception:
                    pass
            order_date = st.date_input("発注日 *", value=_od_default, key="po_order_date")

        with c2:
            _del_default_mode = "日付指定"
            _del_default_date = date.today() + timedelta(days=14)
            if edit_po and edit_po.get("delivery_date") == "即納":
                _del_default_mode = "即納"
            elif edit_po and edit_po.get("delivery_date"):
                try:
                    from datetime import datetime as _dt
                    _del_default_date = _dt.strptime(edit_po["delivery_date"], "%Y-%m-%d").date()
                except Exception:
                    pass
            del_mode = st.radio("納期希望", ["日付指定", "即納"], horizontal=True,
                                 key="po_del_mode",
                                 index=["日付指定","即納"].index(_del_default_mode))
            if del_mode == "即納":
                delivery_date = "即納"
            else:
                delivery_date = str(st.date_input(
                    "納期日", value=_del_default_date,
                    key="po_delivery_date", label_visibility="collapsed"))

        with c3:
            workers = [u["display_name"] for u in get_all_users()]
            _pic_default = 0
            if edit_po and edit_po.get("person_in_charge") in workers:
                _pic_default = workers.index(edit_po["person_in_charge"])
            pic = st.selectbox("担当者 *", workers, index=_pic_default,
                                key="po_pic") if workers else \
                  st.text_input("担当者 *", key="po_pic_txt",
                                 value=edit_po.get("person_in_charge","") if edit_po else "")

        c4, c5 = st.columns(2)
        with c4:
            existing_suppliers = get_po_suppliers()
            _sup_default = edit_po.get("supplier","") if edit_po else ""
            sup_opts = ["（新規入力）"] + existing_suppliers
            _sup_idx = (sup_opts.index(_sup_default)
                        if _sup_default in sup_opts else 0)
            sup_sel = st.selectbox("取引先", sup_opts, index=_sup_idx, key="po_sup_sel")
            if sup_sel == "（新規入力）":
                supplier = st.text_input("取引先名を入力 *", key="po_sup_new",
                                          value="" if not edit_po else
                                          ("" if _sup_default in existing_suppliers else _sup_default),
                                          placeholder="例: 株式会社○○商事")
            else:
                supplier = sup_sel

        with c5:
            _cat_default = edit_po.get("category","") if edit_po else ""
            cat_opts = PO_CATEGORIES + ["直接入力"]
            _cat_idx = (cat_opts.index(_cat_default)
                        if _cat_default in cat_opts else len(cat_opts)-1)
            cat_sel = st.selectbox("カテゴリ", cat_opts, index=_cat_idx, key="po_cat_sel")
            if cat_sel == "直接入力":
                category = st.text_input("カテゴリを入力", key="po_cat_new",
                                          value="" if _cat_default in PO_CATEGORIES else _cat_default)
            else:
                category = cat_sel

        payment_terms = ""  # 支払い条件は発注書に記載しない

        _note_default = edit_po.get("note","") if edit_po else ""
        note = st.text_area("備考・特記事項", height=60, key="po_note",
                             value=_note_default,
                             placeholder="納品場所、品質基準、その他条件など")

        st.markdown("---")
        st.markdown("#### 発注明細")

        items = st.session_state.po_items

        # ヘッダー行
        hc = st.columns([3, 4, 1.2, 1.2, 2, 2, 0.8])
        for col, lbl in zip(hc, ["品名 *","内容・仕様","単位","数量","単価（円）","小計","削除"]):
            col.markdown(f"**{lbl}**")

        subtotal = 0.0
        for idx in range(len(items)):
            it   = items[idx]
            cols = st.columns([3, 4, 1.2, 1.2, 2, 2, 0.8])
            it["item_name"]   = cols[0].text_input("品名",  value=it["item_name"],
                                                    key=f"po_name_{idx}",
                                                    label_visibility="collapsed")
            it["description"] = cols[1].text_input("仕様",  value=it["description"],
                                                    key=f"po_desc_{idx}",
                                                    label_visibility="collapsed")
            it["unit"]        = cols[2].text_input("単位",  value=it["unit"],
                                                    key=f"po_unit_{idx}",
                                                    label_visibility="collapsed")
            it["quantity"]    = cols[3].number_input("数量", value=float(it["quantity"]),
                                                      min_value=0.0, step=1.0,
                                                      key=f"po_qty_{idx}",
                                                      label_visibility="collapsed")
            it["unit_price"]  = cols[4].number_input("単価", value=float(it["unit_price"]),
                                                      min_value=0.0, step=100.0,
                                                      key=f"po_up_{idx}",
                                                      label_visibility="collapsed")
            line_sub = it["quantity"] * it["unit_price"]
            subtotal += line_sub
            cols[5].markdown(f"**¥{line_sub:,.0f}**")
            if cols[6].button("✕", key=f"po_del_item_{idx}") and len(items) > 1:
                st.session_state.po_items.pop(idx)
                st.rerun()

        if st.button("＋ 行を追加", key="po_add_row"):
            st.session_state.po_items.append(
                {"item_name":"","description":"","unit":"個",
                 "quantity":1.0,"unit_price":0.0}
            )
            st.rerun()

        # 合計表示
        st.markdown("---")
        tax_rate = 0.10
        tax_amt  = round(subtotal * tax_rate)
        total    = subtotal + tax_amt

        sc1, sc2, sc3 = st.columns(3)
        sc1.metric("小計",              f"¥{subtotal:,.0f}")
        sc2.metric(f"消費税（{int(tax_rate*100)}%）", f"¥{tax_amt:,.0f}")
        sc3.metric("合計金額",          f"¥{total:,.0f}")

        def _validate():
            if not supplier:
                st.error("取引先を入力してください")
                return False
            if not any(it.get("item_name","").strip() for it in items):
                st.error("明細を1行以上入力してください")
                return False
            return True

        def _do_save(status):
            return save_purchase_order(
                str(order_date), supplier, category,
                str(delivery_date), payment_terms, pic,
                items, status=status, note=note,
                tax_rate=tax_rate, created_by=pic,
                po_id=edit_id,
            )

        st.markdown("---")
        btn_col1, btn_col2 = st.columns(2)

        with btn_col1:
            if st.button("💾 下書き保存", key="po_save_draft", width="stretch"):
                if _validate():
                    ok, msg, new_id = _do_save("発注中")
                    if ok:
                        st.success(f"✅ {msg}")
                        st.session_state.pop("po_edit_id", None)
                        st.session_state.pop("po_items_loaded", None)
                        st.session_state.po_items = [
                            {"item_name":"","description":"","unit":"個",
                             "quantity":1.0,"unit_price":0.0}
                        ]
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")

        with btn_col2:
            if st.button("📄 発注書を発行（PDF）", key="po_issue_pdf",
                          type="primary", width="stretch"):
                if _validate():
                    ok, msg, new_id = _do_save("発注済")
                    if ok:
                        detail = get_purchase_order_detail(new_id)
                        try:
                            pdf = generate_po_pdf(
                                detail, COMPANY_NAME,
                                COMPANY_ADDRESS, COMPANY_TEL, COMPANY_FAX,
                                COMPANY_EMAIL)
                            record_po_issue(new_id, pic, "PDF")
                            # PDFをsession_stateに保存 → 次のサイクルで表示
                            st.session_state.po_pdf_ready = (
                                pdf, f"発注書_{detail['po_number']}.pdf")
                            st.session_state.po_pdf_msg = f"✅ {msg}  発注書を発行しました"
                        except Exception as ex:
                            st.error(f"PDF生成エラー: {ex}")
                        st.session_state.pop("po_edit_id", None)
                        st.session_state.pop("po_items_loaded", None)
                        st.session_state.po_items = [
                            {"item_name":"","description":"","unit":"個",
                             "quantity":1.0,"unit_price":0.0}
                        ]
                        st.rerun()
                    else:
                        st.error(f"❌ {msg}")


    # ====================================================
    # タブ2: 発注一覧
    # ====================================================
    with TAB_LIST:
        st.markdown("#### 📋 発注一覧")

        fc1, fc2, fc3 = st.columns(3)
        with fc1:
            flt_status = st.selectbox("ステータス", PO_STATUSES, key="po_flt_status")
        with fc2:
            flt_supplier = st.text_input("取引先で絞り込み", key="po_flt_sup",
                                          placeholder="部分一致")
        with fc3:
            if st.button("🔄 更新", key="po_list_refresh"):
                st.rerun()

        all_pos = get_purchase_orders(
            status=None if flt_status == "全て" else flt_status
        )
        if flt_supplier:
            all_pos = [p for p in all_pos if flt_supplier in p.get("supplier","")]

        if not all_pos:
            st.info("該当する発注データがありません")
        else:
            # サマリー指標
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("件数", f"{len(all_pos)}件")
            m2.metric("合計金額", f"¥{sum(p.get('total',0) for p in all_pos):,.0f}")
            m3.metric("発注中",
                       f"{sum(1 for p in all_pos if p.get('status')=='発注中')}件")
            m4.metric("納品済",
                       f"{sum(1 for p in all_pos if p.get('status')=='納品済')}件")

            # 一覧表
            df_po = pd.DataFrame(all_pos)[[
                "po_number","order_date","supplier","category",
                "status","total","delivery_date","person_in_charge","created_at"
            ]]
            df_po.columns = ["発注番号","発注日","取引先","カテゴリ",
                               "ステータス","合計金額","納期希望","担当者","登録日時"]
            df_po["合計金額"] = df_po["合計金額"].apply(lambda v: f"¥{v:,.0f}")

            def _st_style(v):
                colors = {"発注中":"#1565c0","発注済":"#2e7d32",
                          "納品済":"#555555","キャンセル":"#c62828"}
                c = colors.get(str(v), "#000")
                return f"color:{c};font-weight:600"

            st.dataframe(
                df_po.style.applymap(_st_style, subset=["ステータス"]), width="stretch", hide_index=True, height=300,
            )

            st.markdown("---")
            st.markdown("##### 🔍 発注を選んで操作")
            po_opts = {
                f"{p['po_number']}  {p['order_date']}  {p['supplier']}  [{p['status']}]": p["id"]
                for p in all_pos
            }
            sel = st.selectbox("発注を選択",
                               ["── 選択 ──"] + list(po_opts.keys()),
                               key="po_list_sel")

            if sel != "── 選択 ──":
                sel_id  = po_opts[sel]
                detail  = get_purchase_order_detail(sel_id)
                if detail:
                    # 詳細カード
                    with st.expander("📄 詳細を表示", expanded=True):
                        dc1, dc2, dc3 = st.columns(3)
                        dc1.markdown(f"**発注番号**: {detail['po_number']}")
                        dc2.markdown(f"**取引先**: {detail['supplier']}")
                        dc3.markdown(f"**ステータス**: {detail['status']}")

                        dc4, dc5, dc6 = st.columns(3)
                        dc4.markdown(f"**発注日**: {detail['order_date']}")
                        dc5.markdown(f"**納期希望**: {detail.get('delivery_date','─')}")
                        dc6.markdown(f"**担当者**: {detail.get('person_in_charge','─')}")

                        st.markdown(f"**支払い条件**: {detail.get('payment_terms','─')}")
                        if detail.get("note"):
                            st.info(f"備考: {detail['note']}")

                        # 明細表示
                        if detail.get("items"):
                            df_items = pd.DataFrame(detail["items"])[[
                                "item_name","description","unit","quantity","unit_price","subtotal"
                            ]]
                            df_items.columns = ["品名","仕様","単位","数量","単価","小計"]
                            df_items["単価"] = df_items["単価"].apply(lambda v: f"¥{v:,.0f}")
                            df_items["小計"] = df_items["小計"].apply(lambda v: f"¥{v:,.0f}")
                            st.dataframe(df_items, width="stretch",
                                          hide_index=True)

                        t1, t2, t3 = st.columns(3)
                        t1.metric("小計", f"¥{detail.get('subtotal',0):,.0f}")
                        t2.metric(f"消費税（{int(float(detail.get('tax_rate',0.1))*100)}%）",
                                   f"¥{round(float(detail.get('subtotal',0))*float(detail.get('tax_rate',0.1))):,.0f}")
                        t3.metric("合計金額", f"¥{detail.get('total',0):,.0f}")

                    # ── 操作ボタン ────────────────────────────
                    op1, op2, op3, op4, op5 = st.columns(5)
                    with op1:
                        try:
                            pdf = generate_po_pdf(detail, COMPANY_NAME,
                                                   COMPANY_ADDRESS, COMPANY_TEL, COMPANY_FAX,
                                                   COMPANY_EMAIL)
                            st.download_button(
                                "📄 PDF",
                                pdf,
                                file_name=f"発注書_{detail['po_number']}.pdf",
                                mime="application/pdf",
                                key=f"po_pdf_{sel_id}",
                                width="stretch",
                            )
                            if st.button("PDF発行記録", key=f"po_rec_{sel_id}",
                                          width="stretch"):
                                record_po_issue(sel_id, detail.get("person_in_charge",""), "PDF")
                                st.success("✅ 発行記録しました")
                                st.rerun()
                        except Exception as ex:
                            st.error(f"PDF: {ex}")
                    with op2:
                        try:
                            xl = generate_po_excel(detail, COMPANY_NAME,
                                                    COMPANY_ADDRESS, COMPANY_TEL,
                                                    COMPANY_FAX, COMPANY_EMAIL)
                            st.download_button(
                                "📊 Excel",
                                xl,
                                file_name=f"発注書_{detail['po_number']}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key=f"po_xl_{sel_id}",
                                width="stretch",
                            )
                        except Exception as ex:
                            st.error(f"Excel: {ex}")
                    with op3:
                        if st.button("✏️ 編集", key=f"po_edit_{sel_id}", width="stretch"):
                            st.session_state.po_edit_id      = sel_id
                            st.session_state.po_items_loaded = False
                            st.session_state.po_items = [
                                {"item_name": it.get("item_name",""),
                                 "description": it.get("description",""),
                                 "unit": it.get("unit","個"),
                                 "quantity": float(it.get("quantity",1)),
                                 "unit_price": float(it.get("unit_price",0))}
                                for it in detail.get("items",[])
                            ]
                            # ★ Streamlit widget key を直接上書き → value= を無効化する制約を回避
                            from datetime import datetime as _dtx
                            try:
                                _od = _dtx.strptime(detail["order_date"], "%Y-%m-%d").date()
                                st.session_state["po_order_date"] = _od
                            except Exception:
                                pass
                            _dv = detail.get("delivery_date","")
                            if _dv == "即納":
                                st.session_state["po_del_mode"] = "即納"
                            else:
                                st.session_state["po_del_mode"] = "日付指定"
                                try:
                                    st.session_state["po_delivery_date"] = _dtx.strptime(_dv, "%Y-%m-%d").date()
                                except Exception:
                                    pass
                            _workers_e = [u["display_name"] for u in get_all_users()]
                            _pic_e = detail.get("person_in_charge","")
                            if _pic_e in _workers_e:
                                st.session_state["po_pic"] = _pic_e
                            _sup_e = detail.get("supplier","")
                            _existing_e = get_po_suppliers()
                            if _sup_e in _existing_e:
                                st.session_state["po_sup_sel"] = _sup_e
                            else:
                                st.session_state["po_sup_sel"] = "（新規入力）"
                                st.session_state["po_sup_new"] = _sup_e
                            _cat_e = detail.get("category","")
                            _cats_e = ["衛生用品","清掃用具","消耗品","事務用品","原材料","ITソフト","その他","直接入力"]
                            if _cat_e in _cats_e:
                                st.session_state["po_cat_sel"] = _cat_e
                            else:
                                st.session_state["po_cat_sel"] = "直接入力"
                                st.session_state["po_cat_new"] = _cat_e
                            st.session_state["po_note"] = detail.get("note","")
                            st.session_state.page = "purchase"
                            st.rerun()
                    with op4:
                        new_st = st.selectbox(
                            "ステータス変更",
                            ["発注中","発注済","納品済","キャンセル"],
                            index=["発注中","発注済","納品済","キャンセル"].index(
                                detail.get("status","発注中")),
                            key=f"po_st_{sel_id}",
                            label_visibility="collapsed",
                        )
                        if st.button("更新", key=f"po_st_btn_{sel_id}", width="stretch"):
                            update_po_status(sel_id, new_st)
                            st.success("✅ ステータスを更新しました")
                            st.rerun()
                    with op5:
                        if st.button("🗑 削除", key=f"po_del_{sel_id}", width="stretch"):
                            ok, msg = delete_purchase_order(sel_id)
                            if ok:
                                st.success(f"✅ {msg}")
                                st.rerun()
                            else:
                                st.error(f"❌ {msg}")

    # ====================================================
    # タブ3: 発行履歴
    # ====================================================
    with TAB_HISTORY:
        st.markdown("#### 📜 発注書 発行履歴")

        all_pos_h = get_purchase_orders()
        if not all_pos_h:
            st.info("まだ発注データがありません")
        else:
            hist_rows = []
            for p in all_pos_h:
                detail = get_purchase_order_detail(p["id"])
                if detail and detail.get("history"):
                    for h in detail["history"]:
                        hist_rows.append({
                            "発注番号":  p["po_number"],
                            "取引先":    p["supplier"],
                            "合計金額":  f"¥{p.get('total',0):,.0f}",
                            "発行日時":  h.get("issued_at",""),
                            "発行者":    h.get("issued_by",""),
                            "形式":      h.get("format",""),
                        })
            if not hist_rows:
                st.info("まだ発行履歴がありません")
            else:
                df_hist = pd.DataFrame(hist_rows)
                st.dataframe(df_hist, width="stretch",
                              hide_index=True, height=400)

                st.markdown("---")
                st.markdown("##### 履歴から再発行")
                rp_opts = {
                    f"{p['po_number']}  {p['supplier']}  ¥{p.get('total',0):,.0f}": p["id"]
                    for p in all_pos_h
                }
                rp_sel = st.selectbox("発注を選択", ["── 選択 ──"] + list(rp_opts.keys()),
                                       key="po_hist_sel")
                if rp_sel != "── 選択 ──":
                    rp_id     = rp_opts[rp_sel]
                    rp_detail = get_purchase_order_detail(rp_id)
                    if rp_detail:
                        rh1, rh2 = st.columns(2)
                        with rh1:
                            try:
                                pdf = generate_po_pdf(rp_detail, COMPANY_NAME,
                                                       COMPANY_ADDRESS, COMPANY_TEL, COMPANY_FAX,
                                                       COMPANY_EMAIL)
                                st.download_button(
                                    "📄 PDF で再発行",
                                    pdf,
                                    file_name=f"発注書_{rp_detail['po_number']}_再発行.pdf",
                                    mime="application/pdf",
                                    key=f"po_repdf_{rp_id}",
                                    width="stretch",
                                )
                            except Exception as ex:
                                st.error(f"PDF: {ex}")
                        with rh2:
                            try:
                                xl = generate_po_excel(rp_detail, COMPANY_NAME,
                                                        COMPANY_ADDRESS, COMPANY_TEL,
                                                        COMPANY_FAX, COMPANY_EMAIL)
                                st.download_button(
                                    "📊 Excel で再発行",
                                    xl,
                                    file_name=f"発注書_{rp_detail['po_number']}_再発行.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key=f"po_rexl_{rp_id}",
                                    width="stretch",
                                )
                            except Exception as ex:
                                st.error(f"Excel: {ex}")


def page_sterilization() -> None:
    import re
    from datetime import datetime as dt_cls, timedelta
    from collections import defaultdict
    from database import (save_sterilization_record, get_sterilization_records,
                           get_sterilization_detail, delete_sterilization_record,
                           update_sterilization_reviewer)
    from report import sterilization_to_excel, sterilization_to_pdf

    st.title("🌡️ 殺菌工程記録")

    TAB_IMPORT, TAB_VIEW, TAB_LIST = st.tabs([
        "📂 ファイル取り込み・判定",
        "📋 結果プレビュー・出力",
        "📚 記録一覧",
    ])

    # session_state 初期化
    for key, default in [
        ("steril_summary",  []),
        ("steril_all_rows", []),
        ("steril_meta",     {}),
    ]:
        if key not in st.session_state:
            st.session_state[key] = default

    def _parse_log(raw_bytes):
        """バイト列 → [(ts, t1, t2, t3), ...] 毎分代表値リスト"""
        text = None
        for enc in ("utf-8", "shift-jis", "cp932", "utf-8-sig"):
            try:
                text = raw_bytes.decode(enc); break
            except Exception:
                pass
        if text is None:
            return []
        sep = re.compile(r"[\t ]+")
        result = []
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = sep.split(line)
            if len(parts) < 5:
                continue
            try:
                ts = dt_cls.strptime(parts[0] + " " + parts[1], "%Y/%m/%d %H:%M:%S")
                t1, t2, t3 = float(parts[2]), float(parts[3]), float(parts[4])
            except Exception:
                continue
            if ts.second == 0:
                result.append((ts, t1, t2, t3))
        return result

    # ====================================================
    # タブ1: ファイル取り込み・判定
    # ====================================================
    with TAB_IMPORT:
        st.markdown("#### 1. 温度ログファイルを選択")
        st.caption("対応フォーマット: `2026/03/04 06:43:10 \\t 43.5 \\t 42.7 \\t 13.6`（1秒ごと記録）")

        col_f1, col_f2 = st.columns(2)
        with col_f1:
            st.markdown("**ファイル 1（必須）**")
            up1 = st.file_uploader("ファイル1", type=["txt","csv","log"],
                                    key="steril_up1", label_visibility="collapsed")
        with col_f2:
            st.markdown("**ファイル 2（分割記録の場合）**")
            up2 = st.file_uploader("ファイル2", type=["txt","csv","log"],
                                    key="steril_up2", label_visibility="collapsed")

        if up1:
            with st.spinner("⏳ 読み込み中..."):
                parsed1 = _parse_log(up1.read())
                parsed2 = _parse_log(up2.read()) if up2 else []

            if not parsed1:
                st.error("❌ ファイル1のデータを解析できませんでした。フォーマットを確認してください。")
            else:
                merged = sorted(set(parsed1 + parsed2), key=lambda x: x[0])
                min_ts, max_ts = merged[0][0], merged[-1][0]
                st.session_state.steril_all_rows = [
                    {"ts": ts, "temp1": t1, "temp2": t2, "temp3": t3}
                    for ts, t1, t2, t3 in merged
                ]
                msg = (f"✅ 読み込み完了  代表値 {len(merged):,} 件"
                       f"  ({min_ts.strftime('%H:%M')} 〜 {max_ts.strftime('%H:%M')})")
                if parsed2:
                    msg += f"  ＊ファイル2: {len(parsed2):,} 件を結合"
                st.success(msg)

        all_rows = st.session_state.steril_all_rows

        if not all_rows:
            st.info("👆 ファイルをアップロードすると時刻範囲が自動検出されます")
        else:
            # ── 2. 基本情報・判定範囲 ────────────────────
            st.markdown("#### 2. 基本情報・判定範囲を設定")
            min_ts = all_rows[0]["ts"]

            c1, c2 = st.columns(2)
            with c1:
                mfg_date = st.date_input("📅 製造日", value=min_ts.date(), key="steril_date")
            with c2:
                workers = [u["display_name"] for u in get_all_users()]
                author  = st.selectbox("👤 作成者", workers, key="steril_author") if workers else ""

            st.markdown("##### ⏱ 判定範囲（30分単位）")

            def _half_opts(base_date):
                return [dt_cls(base_date.year, base_date.month, base_date.day, h, m)
                        for h in range(24) for m in (0, 30)]

            half = _half_opts(min_ts.date())
            lbls = [t.strftime("%H:%M") for t in half]

            def _ni(target):
                return min(range(len(half)), key=lambda i: abs((half[i]-target).total_seconds()))

            cs, ce = st.columns(2)
            with cs:
                sel_s = st.selectbox("開始時刻", lbls, index=_ni(min_ts), key="steril_start")
            with ce:
                sel_e = st.selectbox("終了時刻", lbls, index=_ni(all_rows[-1]["ts"]), key="steril_end")

            start_dt = dt_cls.strptime(f"{min_ts.date()} {sel_s}", "%Y-%m-%d %H:%M")
            end_dt   = dt_cls.strptime(f"{min_ts.date()} {sel_e}", "%Y-%m-%d %H:%M")
            if end_dt <= start_dt:
                end_dt += timedelta(days=1)

            in_range = [r for r in all_rows if start_dt <= r["ts"] <= end_dt]

            if not in_range:
                st.warning("⚠ 指定範囲内にデータがありません")
            else:
                hourly = defaultdict(list)
                for row in in_range:
                    hourly[row["ts"].replace(minute=0, second=0, microsecond=0)].append(row)

                summary_rows = []
                for hk in sorted(hourly):
                    grp  = hourly[hk]
                    rep  = next((g for g in grp if g["ts"].minute == 0), grp[0])
                    avg1 = round(sum(g["temp1"] for g in grp) / len(grp), 1)
                    summary_rows.append({
                        "time":  hk.strftime("%H:%M"),
                        "temp1": rep["temp1"], "temp2": rep["temp2"],
                        "temp3": rep["temp3"], "avg1":  avg1,
                    })

                all_t1  = [r["temp1"] for r in in_range]
                below_r = [s for s in summary_rows if s["temp1"] < 80.0]
                min_t1  = round(min(all_t1), 1)
                max_t1  = round(max(all_t1), 1)
                avg_t1  = round(sum(all_t1)/len(all_t1), 1)
                result  = "適合" if not below_r else f"不適合（80℃未満の時間帯あり: {len(below_r)}件）"

                st.session_state.steril_summary = summary_rows
                st.session_state.steril_meta    = {
                    "mfg_date": str(mfg_date), "start": sel_s, "end": sel_e,
                    "result": result, "author": author,
                    "min_temp1": min_t1, "max_temp1": max_t1, "avg_temp1": avg_t1,
                }

                # ── 3. 判定プレビュー ─────────────────────
                st.markdown("#### 3. 判定プレビュー")
                ok   = not below_r
                bcol = "#1b5e20" if ok else "#c62828"
                bbg  = "#e8f5e9"  if ok else "#ffebee"
                st.markdown(
                    f'<div style="background:{bbg};border:2px solid {bcol};'
                    f'border-radius:10px;padding:14px;font-size:18px;font-weight:700;'
                    f'color:{bcol};text-align:center;">判定結果：{result}</div>',
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"温度1(殺菌槽)  最低 **{min_t1}℃**  最高 **{max_t1}℃**  平均 **{avg_t1}℃**  "
                    f"(対象: {len(in_range):,}件 → 1時間ごと: {len(summary_rows)}件)"
                )
                df_sum = pd.DataFrame(summary_rows)[["time","temp1","temp2","temp3"]]
                df_sum.columns = ["時刻","温度1(殺菌槽)℃","温度2℃","温度3℃"]
                st.dataframe(df_sum, width="stretch", hide_index=True, height=300)

                st.markdown("---")
                if st.button("💾 この結果を記録に保存", type="primary",
                             key="steril_save", width="stretch"):
                    ok2, msg2 = save_sterilization_record(
                        str(mfg_date), sel_s, sel_e, result, author,
                        min_t1, max_t1, avg_t1, summary_rows,
                    )
                    if ok2:
                        st.success(f"✅ {msg2}  →「📚 記録一覧」タブで参照できます")
                    else:
                        st.error(f"❌ {msg2}")
                st.info("👉「📋 結果プレビュー・出力」タブから PDF・Excel を出力できます")

    # ====================================================
    # タブ2: 結果プレビュー・出力
    # ====================================================
    with TAB_VIEW:
        summary = st.session_state.steril_summary
        meta    = st.session_state.steril_meta

        if not summary or not meta:
            st.info("先に「📂 ファイル取り込み」タブでデータを読み込んでください")
        else:
            result = meta.get("result","")
            ok     = result == "適合"
            bcol   = "#1b5e20" if ok else "#c62828"
            bbg    = "#e8f5e9"  if ok else "#ffebee"
            st.markdown(
                f'<div style="background:{bbg};border:2px solid {bcol};border-radius:10px;'
                f'padding:10px 18px;margin-bottom:10px;font-size:16px;font-weight:700;'
                f'color:{bcol};text-align:center;">判定結果：{result}</div>',
                unsafe_allow_html=True,
            )
            ic = st.columns(4)
            for col, (lbl, val) in zip(ic, [
                ("製造日",    meta.get("mfg_date","")),
                ("判定範囲",  f"{meta.get('start','')} 〜 {meta.get('end','')}"),
                ("最低温度",  f"{meta.get('min_temp1','')} ℃"),
                ("作成者",    meta.get("author","")),
            ]):
                col.metric(lbl, val)

            df_prev = pd.DataFrame(summary)[["time","temp1","temp2","temp3"]]
            df_prev.columns = ["時刻","温度1(殺菌槽)℃","温度2℃","温度3℃"]
            st.dataframe(df_prev, width="stretch", hide_index=True, height=340)

            st.markdown("---")
            mfg   = meta.get("mfg_date","").replace("/","-")
            cp, cx = st.columns(2)
            with cp:
                try:
                    st.download_button("📄 PDF でダウンロード",
                        sterilization_to_pdf(summary, meta),
                        file_name=f"殺菌工程記録_{mfg}.pdf",
                        mime="application/pdf",
                        key="steril_pdf_dl", width="stretch")
                except Exception as ex:
                    st.error(f"PDF生成エラー: {ex}")
            with cx:
                try:
                    st.download_button("📊 Excel でダウンロード",
                        sterilization_to_excel(summary, meta),
                        file_name=f"殺菌工程記録_{mfg}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="steril_xl_dl", width="stretch")
                except Exception as ex:
                    st.error(f"Excel生成エラー: {ex}")

    # ====================================================
    # タブ3: 記録一覧 — 常に表示（st.stop()なし）
    # ====================================================
    with TAB_LIST:
        st.markdown("#### 📚 殺菌工程記録一覧")

        # ── DB情報・バックアップ ─────────────────────────────
        with st.expander("🗄 データベース情報・バックアップ", expanded=False):
            from database import DB_PATH, BACKUP_DIR, backup_database
            import os as _os
            st.code(f"DB パス: {DB_PATH}", language=None)
            db_size = _os.path.getsize(DB_PATH) if _os.path.exists(DB_PATH) else 0
            st.caption(f"DBサイズ: {db_size/1024:.1f} KB")
            cb1, cb2 = st.columns(2)
            with cb1:
                if st.button("💾 今すぐバックアップ", key="steril_backup_now"):
                    ok_b, msg_b = backup_database(auto=False)
                    st.success(f"✅ {msg_b}") if ok_b else st.error(f"❌ {msg_b}")
            with cb2:
                if _os.path.exists(DB_PATH):
                    with open(DB_PATH, "rb") as _f:
                        st.download_button(
                            "📥 DBファイルをダウンロード",
                            _f.read(),
                            file_name="quality_backup.db",
                            mime="application/octet-stream",
                            key="steril_db_dl",
                        )

        # ── 手動記録入力（データ消失時の復元用） ─────────────
        with st.expander("✏️ 手動で記録を追加（データ消失時の復元用）", expanded=False):
            st.caption("ファイルがない過去記録を手入力で復元できます")
            rm1, rm2, rm3 = st.columns(3)
            with rm1:
                r_date  = st.date_input("製造日", key="steril_r_date")
                r_start = st.selectbox("開始時刻", [f"{h:02d}:{m:02d}" for h in range(24) for m in (0,30)], key="steril_r_start")
                r_end   = st.selectbox("終了時刻", [f"{h:02d}:{m:02d}" for h in range(24) for m in (0,30)], index=5, key="steril_r_end")
            with rm2:
                workers_r = [u["display_name"] for u in get_all_users()]
                r_author  = st.selectbox("作成者", workers_r, key="steril_r_author") if workers_r else ""
                r_result  = st.selectbox("判定", ["適合","不適合"], key="steril_r_result")
                r_min     = st.number_input("最低温度(℃)", value=80.0, step=0.1, format="%.1f", key="steril_r_min")
            with rm3:
                r_max  = st.number_input("最高温度(℃)", value=95.0, step=0.1, format="%.1f", key="steril_r_max")
                r_avg  = st.number_input("平均温度(℃)", value=87.0, step=0.1, format="%.1f", key="steril_r_avg")
                r_memo = st.text_input("メモ（備考）", key="steril_r_memo", placeholder="手入力復元など")
            if st.button("📝 この内容で記録を追加", key="steril_r_save", type="primary"):
                # メモをsummary_jsonの先頭に1行として保存
                dummy_rows = [{"time": r_start, "temp1": r_min, "temp2": None, "temp3": None,
                               "memo": r_memo}]
                ok_r2, msg_r2 = save_sterilization_record(
                    str(r_date), r_start, r_end, r_result, r_author,
                    r_min, r_max, r_avg, dummy_rows,
                )
                if ok_r2:
                    st.success(f"✅ {msg_r2}")
                    st.rerun()
                else:
                    st.error(f"❌ {msg_r2}")

        # ボタンでリロード
        c_refresh, c_count = st.columns([2, 3])
        with c_refresh:
            if st.button("🔄 一覧を更新", key="steril_list_refresh"):
                st.rerun()

        # ★ 毎回確実に取得（初回起動時でも表示されるよう try/except）
        try:
            recs = get_sterilization_records()
        except Exception as _e:
            st.error(f"❌ 記録の取得に失敗しました: {_e}")
            recs = []
        if not recs:
            st.info("まだ記録がありません。「📂 ファイル取り込み」タブでデータを保存してください。")
        else:
            df_raw = pd.DataFrame(recs)
            disp_cols = ["id","mfg_date","start_time","end_time","result",
                         "author","reviewer","min_temp1","max_temp1","avg_temp1","created_at"]
            # ★ 存在しない列（旧DBのreviewerなど）は除外
            disp_cols = [c for c in disp_cols if c in df_raw.columns]
            df_list = df_raw[disp_cols].copy()
            rename_map = {
                "id":"ID","mfg_date":"製造日","start_time":"開始","end_time":"終了",
                "result":"判定","author":"作成者","reviewer":"確認者",
                "min_temp1":"最低℃","max_temp1":"最高℃","avg_temp1":"平均℃",
                "created_at":"登録日時"
            }
            df_list.columns = [rename_map.get(c, c) for c in disp_cols]
            if "確認者" in df_list.columns:
                df_list["確認者"] = df_list["確認者"].apply(
                    lambda v: v if v else "─ 未確認")

            def _jdg_style(v):
                c = "#c62828" if "不適合" in str(v) else "#1b5e20"
                return f"color:{c};font-weight:700"

            def _rev_style(v):
                return "color:#9e9e9e" if "未確認" in str(v) else "color:#1565c0;font-weight:600"

            styled = df_list.style.applymap(_jdg_style, subset=["判定"])
            if "確認者" in df_list.columns:
                styled = styled.applymap(_rev_style, subset=["確認者"])
            st.dataframe(styled, width="stretch", hide_index=True, height=300)

            st.markdown("---")
            st.markdown("##### 🔍 記録を選んで確認・再出力・削除")

            rec_opts = {
                f"ID:{r['id']}  {r['mfg_date']}  {r['start_time']}-{r['end_time']}  "
                f"[{r['result'][:5]}]  確認者:{r.get('reviewer') or '未確認'}": r["id"]
                for r in recs
            }
            sel_key = st.selectbox("記録を選択",
                ["── 選択 ──"] + list(rec_opts.keys()),
                key="steril_list_sel")

            if sel_key != "── 選択 ──":
                sel_id = rec_opts[sel_key]
                detail = get_sterilization_detail(sel_id)
                if detail:
                    current_reviewer = detail.get("reviewer") or ""
                    d_meta = {
                        "mfg_date":  detail["mfg_date"],
                        "start":     detail["start_time"],
                        "end":       detail["end_time"],
                        "result":    detail["result"],
                        "author":    detail.get("author") or "",
                        "reviewer":  current_reviewer,
                        "min_temp1": detail["min_temp1"],
                        "max_temp1": detail["max_temp1"],
                        "avg_temp1": detail["avg_temp1"],
                    }
                    d_rows = detail["summary_rows"]
                    d_mfg  = detail["mfg_date"].replace("/","-")

                    # ── 確認者設定 UI ────────────────────────
                    st.markdown("#### 👁 確認者を設定")
                    if current_reviewer:
                        st.success(f"✅ 確認済み：**{current_reviewer}**")
                    else:
                        st.warning("⚠ まだ確認者が記録されていません")

                    workers_rev = [u["display_name"] for u in get_all_users()]
                    c_sel, c_inp = st.columns([3, 2])
                    with c_sel:
                        rev_opts = ["（選択して設定）"] + workers_rev
                        rev_idx  = (rev_opts.index(current_reviewer)
                                    if current_reviewer in rev_opts else 0)
                        sel_reviewer = st.selectbox(
                            "一覧から選択",
                            rev_opts, index=rev_idx,
                            key=f"steril_rev_sel_{sel_id}"
                        )
                    with c_inp:
                        inp_reviewer = st.text_input(
                            "または手入力",
                            value=(current_reviewer
                                   if current_reviewer not in ["","（選択して設定）"] else ""),
                            placeholder="確認者名を入力",
                            key=f"steril_rev_inp_{sel_id}"
                        )

                    # 手入力 > selectbox の優先
                    final_reviewer = (inp_reviewer.strip() if inp_reviewer.strip()
                                      else (sel_reviewer
                                            if sel_reviewer != "（選択して設定）" else ""))

                    if final_reviewer and final_reviewer != current_reviewer:
                        if st.button(f"✅ 「{final_reviewer}」を確認者として記録",
                                     key=f"steril_rev_btn_{sel_id}",
                                     type="primary", width="stretch"):
                            ok_r, msg_r = update_sterilization_reviewer(sel_id, final_reviewer)
                            if ok_r:
                                st.success(f"✅ {msg_r}")
                                d_meta["reviewer"] = final_reviewer
                                st.rerun()
                            else:
                                st.error(f"❌ {msg_r}")
                    elif current_reviewer:
                        if st.button("🔄 確認者をクリア（未確認に戻す）",
                                     key=f"steril_rev_clear_{sel_id}", width="stretch"):
                            ok_r, msg_r = update_sterilization_reviewer(sel_id, "")
                            if ok_r:
                                st.success("✅ 確認者をクリアしました")
                                d_meta["reviewer"] = ""
                                st.rerun()
                            else:
                                st.error(f"❌ {msg_r}")

                    st.markdown("---")
                    col_p, col_x, col_d = st.columns(3)
                    with col_p:
                        try:
                            st.download_button("📄 PDF",
                                sterilization_to_pdf(d_rows, d_meta),
                                file_name=f"殺菌工程記録_{d_mfg}.pdf",
                                mime="application/pdf",
                                key=f"steril_lpdf_{sel_id}", width="stretch")
                        except Exception as ex:
                            st.error(f"PDFエラー: {ex}")
                    with col_x:
                        try:
                            st.download_button("📊 Excel",
                                sterilization_to_excel(d_rows, d_meta),
                                file_name=f"殺菌工程記録_{d_mfg}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key=f"steril_lxl_{sel_id}", width="stretch")
                        except Exception as ex:
                            st.error(f"Excelエラー: {ex}")
                    with col_d:
                        if st.button("🗑 削除", key=f"steril_del_{sel_id}", width="stretch"):
                            ok3, msg3 = delete_sterilization_record(sel_id)
                            if ok3:
                                st.success(f"✅ {msg3}"); st.rerun()
                            else:
                                st.error(f"❌ {msg3}")





PAGE_MAP = {
    "dashboard": page_dashboard,
    "ph":        page_ph,
    "bacteria":  page_bacteria,
    "water":     page_water,
    "weight":    page_weight,
    "purchase":      page_purchase_orders,
    "sterilization": page_sterilization,
    "complaints":page_complaints,
    "daily":     page_daily,
    "shared":    page_shared,
    "reports":   render_report_page,
    "monthly":   page_monthly,
    "master":    render_master_page,
}
PAGE_MAP.get(st.session_state.get("page", "dashboard"), page_dashboard)()


# ============================================================
#  殺菌工程記録
# ============================================================
