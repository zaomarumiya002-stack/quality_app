"""
master.py  v4
─────────────
変更点:
  ・製品ドロップダウン選択 → フォームに即座反映（st.session_state 利用）
  ・削除は物理削除対応（delete_product は is_active=0 の論理削除を維持）
  ・菌検査項目の input_type 選択肢に sensory / sensory_score を追加
  ・バックアップ / インポートタブはそのまま継続
"""

import io
import streamlit as st
import pandas as pd

from database import (
    get_all_products, add_product, update_product, delete_product,
    WEIGHT_OPTIONS,
    get_bacteria_items, add_bacteria_item, delete_bacteria_item,
    get_all_users, add_user, update_user, delete_user,
    backup_database, list_backups, get_backup_bytes,
    restore_database, restore_database_from_upload,
    import_ph_records, import_bacteria_records,
    import_water_records, import_complaints,
)
from auth import is_admin, current_uid


def render_master_page() -> None:
    if not is_admin():
        st.error("⛔ 管理者のみアクセスできます")
        return

    st.title("⚙️ マスタ管理")
    tabs = st.tabs([
        "🏷️ 製品マスタ",
        "🦠 菌検査項目",
        "👥 ユーザー管理",
        "💾 バックアップ",
        "📥 インポート",
    ])
    with tabs[0]: _tab_products()
    with tabs[1]: _tab_bacteria_items()
    with tabs[2]: _tab_users()
    with tabs[3]: _tab_backup()
    with tabs[4]: _tab_import()


# ============================================================
#  製品マスタ（選択→フォーム自動反映）
# ============================================================
def _tab_products() -> None:
    st.markdown('<div class="section-header">🏷️ 製品マスタ</div>',
                unsafe_allow_html=True)

    # ── 新規追加 ──────────────────────────────────────────
    with st.expander("➕ 新規製品を追加", expanded=False):
        with st.form("add_prod_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                pname  = st.text_input("製品名 *", key="ap_name")
            with c2:
                weight = st.selectbox("重量", WEIGHT_OPTIONS, key="ap_weight")
            c3, c4 = st.columns(2)
            with c3:
                ph_min = st.number_input("PH下限", value=10.5, step=0.1,
                                          format="%.1f", key="ap_phmin")
            with c4:
                ph_max = st.number_input("PH上限", value=12.5, step=0.1,
                                          format="%.1f", key="ap_phmax")
            if st.form_submit_button("➕ 追加", type="primary", width="stretch"):
                if not pname.strip():
                    st.error("❌ 製品名を入力してください")
                elif ph_min >= ph_max:
                    st.error("❌ PH下限 < PH上限 にしてください")
                else:
                    ok, msg = add_product(pname.strip(), weight)
                    st.success(f"✅ {msg}") if ok else st.error(f"❌ {msg}")
                    if ok:
                        st.rerun()

    # ── 検索フィルター ────────────────────────────────────
    products = get_all_products()
    c_s, c_f = st.columns([2, 1])
    with c_s:
        search = st.text_input("🔍 製品名で絞り込み", key="p_search")
    with c_f:
        w_filter = st.selectbox("重量フィルター",
                                 ["全て"] + [w for w in WEIGHT_OPTIONS if w],
                                 key="p_wfilter")

    filtered = products
    if search.strip():
        filtered = [p for p in filtered if search.strip() in p["name"]]
    if w_filter != "全て":
        filtered = [p for p in filtered if p.get("weight") == w_filter]

    st.caption(f"表示: {len(filtered)} 件 / 全 {len(products)} 件")
    if not filtered:
        st.info("該当する製品がありません")
        return

    # ── テーブル ─────────────────────────────────────────
    df = pd.DataFrame(filtered)[["name","weight","ph_min","ph_max"]]
    df.columns = ["製品名","重量","PH下限","PH上限"]
    st.dataframe(df, width="stretch", hide_index=True, height=180)

    # ── 編集・削除（選択 → フォーム自動反映） ───────────
    st.markdown("---")
    st.markdown("##### ✏️ 編集・削除する製品を選択")

    opts     = ["── 選択してください ──"] + \
               [f"{p['name']}　{p['weight']}" for p in filtered]
    sel_key  = "p_edit_sel"
    sel      = st.selectbox("製品を選択", opts, key=sel_key)

    target   = None
    if sel != "── 選択してください ──":
        idx = opts.index(sel) - 1
        target = filtered[idx]

    if target:
        # ── フォームに選択値を自動反映 ──
        st.markdown(f"""
        <div style="background:#eff6ff;border:1.5px solid #1a6ef5;
             border-radius:10px;padding:14px 18px;margin-bottom:14px;">
            <b>編集中：</b> {target['name']}　{target.get('weight','')}
        </div>
        """, unsafe_allow_html=True)

        with st.form(f"edit_prod_{target['id']}"):
            c1, c2 = st.columns(2)
            with c1:
                new_name = st.text_input(
                    "製品名 *",
                    value=target["name"],
                    key=f"ep_name_{target['id']}"
                )
            with c2:
                w_idx = WEIGHT_OPTIONS.index(target["weight"]) \
                        if target.get("weight") in WEIGHT_OPTIONS else 0
                new_weight = st.selectbox(
                    "重量",
                    WEIGHT_OPTIONS,
                    index=w_idx,
                    key=f"ep_w_{target['id']}"
                )
            c3, c4 = st.columns(2)
            with c3:
                new_pmin = st.number_input(
                    "PH下限",
                    value=float(target.get("ph_min", 10.5)),
                    step=0.1, format="%.1f",
                    key=f"ep_pmin_{target['id']}"
                )
            with c4:
                new_pmax = st.number_input(
                    "PH上限",
                    value=float(target.get("ph_max", 12.5)),
                    step=0.1, format="%.1f",
                    key=f"ep_pmax_{target['id']}"
                )
            c_save, c_del = st.columns(2)
            with c_save:
                save_b = st.form_submit_button("💾 更新", type="primary", width="stretch")
            with c_del:
                del_b  = st.form_submit_button("🗑️ 削除", width="stretch")

        if save_b:
            if new_pmin >= new_pmax:
                st.error("❌ PH下限 < PH上限 にしてください")
            else:
                ok, msg = update_product(target["id"], new_name, new_weight,
                                          new_pmin, new_pmax)
                if ok:
                    st.success(f"✅ {msg}")
                    st.rerun()
                else:
                    st.error(f"❌ {msg}")

        if del_b:
            ok, msg = delete_product(target["id"])
            if ok:
                st.success(f"✅ {msg}")
                st.rerun()
            else:
                st.error(f"❌ {msg}")


# ============================================================
#  菌検査項目タブ
# ============================================================
def _tab_bacteria_items() -> None:
    st.markdown('<div class="section-header">🦠 菌検査項目マスタ</div>',
                unsafe_allow_html=True)

    INPUT_TYPES = {
        "exponent":        "指数入力（10² / 10³ / ND 等）",
        "select_negative": "陰性 / 陽性 選択",
        "sensory":         "官能評価（テキスト 4 択）",
        "sensory_score":   "食感スコア（4 択）",
        "text":            "テキスト自由入力",
    }

    with st.expander("➕ 新規項目を追加", expanded=False):
        with st.form("add_bi_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            with c1:
                bi_name  = st.text_input("項目名 *", key="bi_n")
            with c2:
                bi_unit  = st.text_input("単位（任意）", placeholder="CFU/g",
                                          key="bi_u")
            with c3:
                bi_type  = st.selectbox(
                    "入力形式",
                    list(INPUT_TYPES.keys()),
                    format_func=lambda x: INPUT_TYPES[x],
                    key="bi_type"
                )
            bi_limit = st.text_input("基準値（任意）", placeholder="例: 3.0×10³以下",
                                      key="bi_lim")
            if st.form_submit_button("➕ 追加", type="primary", width="stretch"):
                ok, msg = add_bacteria_item(bi_name, bi_unit, bi_type, bi_limit)
                st.success(f"✅ {msg}") if ok else st.error(f"❌ {msg}")
                if ok:
                    st.rerun()

    items = get_bacteria_items()
    st.caption(f"{len(items)} 項目登録中")

    for item in items:
        c1, c2, c3, c4, c5 = st.columns([3, 1.5, 3, 2.5, 1])
        c1.write(f"**{item['name']}**")
        c2.write(item.get("unit") or "−")
        c3.write(INPUT_TYPES.get(item.get("input_type","text"), item.get("input_type","")))
        c4.write(item.get("limit_value") or "−")
        with c5:
            if st.button("🗑️", key=f"del_bi_{item['id']}", help="削除"):
                ok, msg = delete_bacteria_item(item["id"])
                st.success(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()
        st.divider()


# ============================================================
#  ユーザー管理タブ
# ============================================================
def _tab_users() -> None:
    st.markdown('<div class="section-header">👥 ユーザー管理</div>',
                unsafe_allow_html=True)

    tab_list, tab_add, tab_pw = st.tabs(["📋 一覧・編集", "➕ 追加", "🔑 パスワード変更"])

    with tab_list:
        users = get_all_users()
        for u in users:
            icon     = "👑" if u["is_admin"] else "👤"
            role_txt = "管理者" if u["is_admin"] else "作業者"
            with st.expander(f"{icon} {u['display_name']}（{u['username']}）{role_txt}"):
                with st.form(f"eu_{u['id']}"):
                    c1, c2 = st.columns(2)
                    with c1:
                        new_dn  = st.text_input("名前", value=u["display_name"],
                                                 key=f"eu_dn_{u['id']}")
                    with c2:
                        new_adm = st.selectbox(
                            "権限",
                            [0, 1],
                            index=1 if u["is_admin"] else 0,
                            format_func=lambda x: "👑 管理者" if x else "👤 作業者",
                            key=f"eu_adm_{u['id']}"
                        )
                    new_email = st.text_input("メール", value=u.get("email",""),
                                               key=f"eu_em_{u['id']}")
                    new_pw    = st.text_input("新パスワード（空欄=変更なし）",
                                               type="password",
                                               key=f"eu_pw_{u['id']}")
                    c_s, c_d = st.columns(2)
                    with c_s:
                        save = st.form_submit_button("💾 更新", type="primary", width="stretch")
                    with c_d:
                        dele = st.form_submit_button("🗑️ 削除", width="stretch")

                if save:
                    ok, msg = update_user(u["id"], new_dn, new_adm, new_email, new_pw)
                    st.success(f"✅ {msg}") if ok else st.error(f"❌ {msg}")
                    if ok:
                        st.rerun()

                if dele:
                    ok, msg = delete_user(u["id"], current_uid())
                    st.success(f"✅ {msg}") if ok else st.error(f"❌ {msg}")
                    if ok:
                        st.rerun()

    with tab_add:
        with st.form("add_user_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                au_uid = st.text_input("ユーザーID *", placeholder="例: yamada")
                au_dn  = st.text_input("名前 *", placeholder="例: 山田 太郎")
            with c2:
                au_pw  = st.text_input("パスワード *", type="password",
                                        placeholder="4文字以上")
                au_adm = st.selectbox("権限", [0, 1],
                                       format_func=lambda x: "👑 管理者" if x else "👤 作業者")
                au_em  = st.text_input("メール（任意）")
            if st.form_submit_button("➕ 追加", type="primary", width="stretch"):
                errors = []
                if not au_uid.strip(): errors.append("ユーザーIDを入力してください")
                if not au_dn.strip():  errors.append("名前を入力してください")
                if len(au_pw) < 4:     errors.append("パスワードは4文字以上")
                for e in errors:
                    st.error(f"❌ {e}")
                if not errors:
                    ok, msg = add_user(au_uid.strip(), au_pw, au_dn.strip(),
                                        au_adm, au_em.strip())
                    st.success(f"✅ {msg}") if ok else st.error(f"❌ {msg}")
                    if ok:
                        st.rerun()

    with tab_pw:
        from auth import change_own_password
        with st.form("chpw_form", clear_on_submit=True):
            old_pw  = st.text_input("現在のパスワード", type="password")
            nw_pw1  = st.text_input("新しいパスワード", type="password")
            nw_pw2  = st.text_input("確認（再入力）",   type="password")
            if st.form_submit_button("🔑 変更する", type="primary", width="stretch"):
                errors = []
                if not old_pw: errors.append("現在のパスワードを入力")
                if not nw_pw1: errors.append("新しいパスワードを入力")
                if nw_pw1 != nw_pw2: errors.append("パスワードが一致しません")
                for e in errors:
                    st.error(f"❌ {e}")
                if not errors:
                    ok, msg = change_own_password(old_pw, nw_pw1)
                    st.success(f"✅ {msg}") if ok else st.error(f"❌ {msg}")


# ============================================================
# ============================================================
#  バックアップ・復元タブ
# ============================================================
def _tab_backup() -> None:
    st.markdown('<div class="section-header">💾 バックアップ・復元</div>',
                unsafe_allow_html=True)

    # ── セクション1: バックアップ作成 ────────────────────────
    st.markdown("#### 💾 バックアップ作成")
    st.info("📌 `backups/` フォルダに日付付きの `.db` ファイルで保存されます")

    col_btn, col_info = st.columns([1, 2])
    with col_btn:
        if st.button("💾 今すぐバックアップ", type="primary", width="stretch"):
            ok, msg = backup_database(auto=False)
            if ok:
                st.success(f"✅ {msg}")
                st.rerun()
            else:
                st.error(f"❌ {msg}")

    # ── セクション2: バックアップ一覧 + ダウンロード ─────────
    st.markdown("---")
    st.markdown("#### 📂 バックアップ一覧")

    files = list_backups()
    if not files:
        st.info("バックアップファイルがありません。まず「今すぐバックアップ」を実行してください。")
    else:
        st.caption(f"合計 {len(files)} ファイル（新しい順）")
        for fname in files:
            is_emergency = "emergency" in fname
            icon  = "🚨" if is_emergency else "📄"
            label = f"{icon} `{fname}`"
            if is_emergency:
                label += "  ← 復元前自動退避"

            c1, c2, c3 = st.columns([3, 1, 1])
            with c1:
                st.markdown(label)
            with c2:
                # ダウンロードボタン
                data = get_backup_bytes(fname)
                if data:
                    st.download_button(
                        "⬇️ DL",
                        data=data,
                        file_name=fname,
                        mime="application/octet-stream",
                        key=f"dl_{fname}", width="stretch",
                    )
            with c3:
                # サーバー上のファイルから復元
                if not is_emergency:
                    if st.button("♻️ 復元", key=f"restore_{fname}", width="stretch"):
                        st.session_state[f"_confirm_restore_{fname}"] = True

            # 確認ダイアログ（session_state で1ステップ確認）
            if st.session_state.get(f"_confirm_restore_{fname}"):
                st.warning(
                    f"⚠️ **`{fname}` から復元します。**\n\n"
                    "現在のデータはすべて上書きされます。"
                    "復元前に現在のDBは自動退避されます。本当に実行しますか？"
                )
                yes_c, no_c = st.columns(2)
                with yes_c:
                    if st.button("✅ はい、復元する", key=f"yes_{fname}",
                                  type="primary", width="stretch"):
                        st.session_state.pop(f"_confirm_restore_{fname}", None)
                        ok, msg = restore_database(fname)
                        if ok:
                            st.success(msg)
                            st.info("⚠️ 復元を反映するにはアプリを再起動してください（Ctrl+C → streamlit run app.py）")
                        else:
                            st.error(f"❌ {msg}")
                with no_c:
                    if st.button("❌ キャンセル", key=f"no_{fname}", width="stretch"):
                        st.session_state.pop(f"_confirm_restore_{fname}", None)
                        st.rerun()

    # ── セクション3: ファイルアップロードから復元 ─────────────
    st.markdown("---")
    st.markdown("#### 📤 バックアップファイルをアップロードして復元")
    st.caption("別のPCで取ったバックアップや、ダウンロードしておいた `.db` ファイルから復元できます")

    uploaded_db = st.file_uploader(
        ".db ファイルをアップロード",
        type=["db"],
        key="restore_upload",
        help="quality_app の backups/ フォルダにある .db ファイルをアップロードしてください"
    )

    if uploaded_db:
        st.info(f"📄 選択ファイル: **{uploaded_db.name}**  ({uploaded_db.size:,} bytes)")
        st.warning("⚠️ アップロードしたファイルで現在のDBを完全に上書きします。")

        if st.button("♻️ アップロードファイルから復元実行", type="primary",
                      key="restore_upload_btn", width="stretch"):
            data = uploaded_db.read()
            ok, msg = restore_database_from_upload(data)
            if ok:
                st.success(msg)
                st.info("⚠️ 復元を反映するにはアプリを再起動してください（Ctrl+C → streamlit run app.py）")
            else:
                st.error(f"❌ {msg}")

    # ── セクション4: 注意事項 ─────────────────────────────────
    st.markdown("---")
    with st.expander("📌 バックアップ・復元の注意事項"):
        st.markdown("""
**バックアップについて**
- バックアップは `backups/` フォルダに `backup_YYYY-MM-DD.db` という名前で保存されます
- 同日に複数回実行した場合、最新のものが上書きされます
- `emergency_before_restore_YYYY-MM-DD.db` は復元実行時に自動作成される退避ファイルです

**復元について**
- 復元を実行すると **現在の全データが上書きされます**
- 復元前に現在のDBは自動的に `emergency_before_restore_*.db` として退避されます
- **復元後はアプリの再起動が必要です**（`Ctrl+C` で停止 → `streamlit run app.py`）
- クラウド環境（Streamlit Cloud等）では再起動の代わりにページのハードリロード（Shift+F5）で反映されます

**ダウンロードについて**
- ⬇️ DL ボタンでバックアップファイルをローカルPCにダウンロードできます
- ダウンロードしたファイルは「アップロードして復元」機能で使えます
        """)



# ============================================================
#  インポートタブ
# ============================================================
def _tab_import() -> None:
    st.markdown('<div class="section-header">📥 Excel インポート</div>',
                unsafe_allow_html=True)

    st.info("""
**列名の形式（.xlsx）**
- **PH**: `record_date` / `record_time` / `product_name` / `ph_value` / `worker_name` / `note`
- **菌検査**: `record_date` / `product_name` / `item_name` / `result_value` / `worker_name`
- **水質DPD**: `record_date` / `record_time` / `location` / `dpd_value` / `worker_name` / `note`
- **クレーム**: `receive_date` / `customer_name` / `product_name` / `category` / `content` / `response` / `status`
    """)

    data_type = st.selectbox("インポートするデータ",
                              ["PH記録","菌検査","水質DPD","クレーム"],
                              key="imp_type")
    uploaded  = st.file_uploader("Excel ファイル（.xlsx）",
                                  type=["xlsx"], key="imp_file")

    if uploaded and st.button("📥 インポート実行", type="primary"):
        try:
            df   = pd.read_excel(uploaded, dtype=str).fillna("")
            rows = df.to_dict(orient="records")
        except Exception as e:
            st.error(f"❌ 読み込み失敗: {e}")
            return

        if not rows:
            st.warning("データが空です")
            return

        uid = current_uid()
        if data_type == "PH記録":
            ok, ng, errs = import_ph_records(rows, uid)
        elif data_type == "菌検査":
            ok, ng, errs = import_bacteria_records(rows, uid)
        elif data_type == "水質DPD":
            ok, ng, errs = import_water_records(rows, uid)
        else:
            ok, ng, errs = import_complaints(rows, uid)

        st.success(f"✅ 成功: {ok}件 ／ ❌ 失敗: {ng}件")
        if errs:
            with st.expander(f"エラー詳細（{len(errs)}件）"):
                for e in errs:
                    st.write(f"- {e}")
