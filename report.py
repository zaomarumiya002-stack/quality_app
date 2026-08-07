"""
report.py  v4
─────────────
変更点:
  ・PDF 生成を全面修正（フォント登録・ページ区切り・エラー処理）
  ・PH / 菌検査で「複数日付を選択して1 PDF にまとめる」機能を追加（最大10件）
  ・菌検査の官能評価（4択結果）を PDF / Excel に反映
  ・generate_bacteria_pdf: 1検査セッション = 1ブロック形式
  ・_dl_* 関数のエラー処理を強化
"""

import io
import logging
from datetime import datetime, date

import pandas as pd
import streamlit as st

from database import (
    get_ph_records, get_ph_stats, get_ph_daily_avg,
    get_bacteria_records,
    get_water_records, get_water_stats,
    get_complaints, get_complaint_stats,
    get_all_products,
    get_daily_reports,
)
from utils import date_range_filter, safe_rate, product_search_select

logger = logging.getLogger(__name__)

_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ============================================================
#  レポート出力ページ
# ============================================================
def render_report_page() -> None:
    st.title("📄 レポート出力")
    st.caption("日付範囲・製品名を指定して PDF / Excel でレポートを出力します")

    products = get_all_products()

    tabs = st.tabs([
        "🧪 PH 検査書",
        "🦠 菌検査報告書",
        "💧 DPD 水質報告書",
        "📋 クレームレポート",
        "📅 月次レポート",
        "📘 製造環境記録",
    ])

    # ── PH ──────────────────────────────────────────────────
    with tabs[0]:
        st.markdown("#### 🧪 PH 検査書")

        # ── 絞り込みフィルター ─────────────────────────────
        col_d, col_p, col_co = st.columns([2, 2, 2])
        with col_d:
            d_from, d_to = date_range_filter("rph", 30)
        with col_p:
            prod    = product_search_select(products, "rph", "製品名（絞り込み）")
        with col_co:
            company = st.text_input("発行者", value="株式会社丸実屋", key="rph_co")

        pname = f"{prod['name']} {prod.get('weight','') or ''}".strip() if prod else None
        recs_all = get_ph_records(date_from=d_from, date_to=d_to, product_name=pname)
        _badge(len(recs_all), "PH 記録")

        if not recs_all:
            st.info("この期間のデータがありません")
            recs_sel = []
        else:
            # ── 日付×製品の複数選択 UI ──────────────────────
            st.markdown("---")
            st.markdown("**📋 出力する記録を選択**")

            # 選択モード切替
            sel_mode = st.radio(
                "選択方法",
                ["📅 日付で選択", "🏭 製品名で選択", "🔍 個別に選択"],
                horizontal=True, key="rph_sel_mode"
            )

            if sel_mode == "📅 日付で選択":
                dates_avail = sorted({r["record_date"] for r in recs_all}, reverse=True)
                sel_dates = st.multiselect(
                    "出力する日付を選択（複数可）",
                    dates_avail,
                    default=dates_avail[:min(3, len(dates_avail))],
                    key="rph_sel_dates"
                )
                recs_sel = [r for r in recs_all if r["record_date"] in sel_dates]

            elif sel_mode == "🏭 製品名で選択":
                prods_avail = sorted({r["product_name"] or "（製品名なし）" for r in recs_all})
                sel_prods = st.multiselect(
                    "出力する製品名を選択（複数可）",
                    prods_avail,
                    default=prods_avail[:min(3, len(prods_avail))],
                    key="rph_sel_prods"
                )
                recs_sel = [
                    r for r in recs_all
                    if (r.get("product_name") or "（製品名なし）") in sel_prods
                ]

            else:  # 個別選択
                # 日付+製品名+時刻でラベル作成
                rec_labels = {
                    f"{r['record_date']} {r.get('record_time','')[:5]}  {r.get('product_name','')  or '（製品名なし）'}  PH:{r.get('ph_value','')}": r["id"]
                    for r in recs_all
                }
                sel_labels = st.multiselect(
                    "出力する記録を選択（複数可）",
                    list(rec_labels.keys()),
                    default=list(rec_labels.keys())[:min(5, len(rec_labels))],
                    key="rph_sel_individual"
                )
                sel_ids = {rec_labels[l] for l in sel_labels}
                recs_sel = [r for r in recs_all if r["id"] in sel_ids]

            # 選択サマリー
            if recs_sel:
                n_dev = sum(1 for r in recs_sel if r.get("is_deviation"))
                st.markdown(
                    f'<div style="background:#e8f5e9;border-left:4px solid #2e7d32;'
                    f'padding:8px 14px;border-radius:4px;font-size:13px;">'
                    f'✅ <b>{len(recs_sel)}件</b>を選択中'
                    f'{"　⚠️ 逸脱 <b>" + str(n_dev) + "件</b>含む" if n_dev else ""}'
                    f'</div>',
                    unsafe_allow_html=True
                )
            else:
                st.warning("⚠️ 記録を選択してください")

            st.markdown("---")

            # ── 出力ボタン ────────────────────────────────────
            c_pdf, c_xl = st.columns(2)
            with c_pdf:
                if st.button("📄 PDF 生成", key="rph_pdf", type="primary",
                              width='stretch'):
                    if recs_sel:
                        label = pname or sel_dates[0] if sel_mode == "📅 日付で選択" else "選択データ"
                        _dl_ph_pdf(recs_sel, label, d_from, d_to, company)
                    else:
                        st.warning("⚠️ 記録を選択してください")
            with c_xl:
                if recs_sel:
                    st.download_button(
                        "📥 Excel 出力",
                        ph_to_excel(recs_sel),
                        file_name=f"PH_{d_from}_{d_to}.xlsx",
                        mime=_XLSX_MIME,
                        width='stretch',
                        key="rph_xl"
                    )

        # プレビューテーブル
        _preview(recs_all, ["record_date","record_time","product_name",
                              "ph_value","is_deviation","worker_name"],
                 ["日付","時刻","製品名","PH値","判定","記録者"])

    # ── 菌検査 ────────────────────────────────────────────
    with tabs[1]:
        st.markdown("#### 🦠 菌検査報告書")

        # ── フィルター ────────────────────────────────────────
        fc1, fc2, fc3 = st.columns([2, 2, 2])
        with fc1:
            d_from2, d_to2 = date_range_filter("rbac", 60)
        with fc2:
            prod2 = product_search_select(products, "rbac", "製品名（絞り込み）")
        with fc3:
            company2 = st.text_input("発行者", value="株式会社丸実屋", key="rbac_co")

        pname2 = f"{prod2['name']} {prod2.get('weight','') or ''}".strip() if prod2 else None
        recs2  = get_bacteria_records(date_from=d_from2, date_to=d_to2,
                                       product_name=pname2)
        _badge(len(recs2), "菌検査記録")

        if not recs2:
            st.info("この期間のデータがありません")
            recs2_sel = []
        else:
            st.markdown("---")
            st.markdown("**📋 出力する記録を選択**")

            sel_mode2 = st.radio(
                "選択方法",
                ["📅 日付で選択", "🏭 製品名で選択", "🔍 個別に選択"],
                horizontal=True, key="rbac_sel_mode"
            )

            if sel_mode2 == "📅 日付で選択":
                dates2_avail = sorted({r["record_date"] for r in recs2}, reverse=True)
                sel_dates2 = st.multiselect(
                    "出力する日付を選択（複数可）", dates2_avail,
                    default=dates2_avail[:min(3, len(dates2_avail))],
                    key="rbac_dates"
                )
                recs2_sel = [r for r in recs2 if r["record_date"] in sel_dates2]

            elif sel_mode2 == "🏭 製品名で選択":
                prods2_avail = sorted({r["product_name"] or "（製品名なし）" for r in recs2})
                sel_prods2 = st.multiselect(
                    "出力する製品名を選択（複数可）", prods2_avail,
                    default=prods2_avail[:min(2, len(prods2_avail))],
                    key="rbac_prods"
                )
                recs2_sel = [
                    r for r in recs2
                    if (r.get("product_name") or "（製品名なし）") in sel_prods2
                ]

            else:  # 個別選択
                rec2_labels = {
                    f"{r['record_date']}  {r.get('product_name','') or '（製品名なし）'}  {r.get('results','')[:20]}": r["id"]
                    for r in recs2
                }
                sel2_labels = st.multiselect(
                    "出力する記録を選択（複数可）",
                    list(rec2_labels.keys()),
                    default=list(rec2_labels.keys())[:min(5, len(rec2_labels))],
                    key="rbac_individual"
                )
                sel2_ids  = {rec2_labels[l] for l in sel2_labels}
                recs2_sel = [r for r in recs2 if r["id"] in sel2_ids]

            # 選択サマリー
            if recs2_sel:
                n2_dev = sum(1 for r in recs2_sel if r.get("any_deviation"))
                st.caption(
                    f"選択中: **{len(recs2_sel)} 件**　"
                    f"（合格: {len(recs2_sel)-n2_dev} 件　逸脱: {n2_dev} 件）"
                )
            else:
                recs2_sel = []
                st.warning("出力する記録を選択してください")

        # ── 出力ボタン ─────────────────────────────────────────
        st.markdown("---")
        ob1, ob2, ob3 = st.columns(3)
        with ob1:
            if st.button("📄 菌検査報告書 PDF",
                          key="rbac_pdf", type="primary", width="stretch"):
                if recs2_sel:
                    _dl_bac_pdf(recs2_sel, d_from2, d_to2, company=company2)
                else:
                    st.warning("記録を選択してください")
        with ob2:
            if recs2_sel:
                try:
                    st.download_button(
                        "📊 社内用 Excel",
                        bac_to_excel(recs2_sel),
                        file_name=f"菌検査記録_{d_from2}_{d_to2}.xlsx",
                        mime=_XLSX_MIME, key="rbac_xl_internal", width="stretch",
                    )
                except Exception as _ex:
                    st.error(f"Excel: {_ex}")
        with ob3:
            if recs2_sel:
                try:
                    st.download_button(
                        "📋 顧客提出用 Excel",
                        bac_customer_excel(recs2_sel, company=company2),
                        file_name=f"菌検査成績書_{d_from2}_{d_to2}.xlsx",
                        mime=_XLSX_MIME, key="rbac_xl_customer", width="stretch",
                    )
                except Exception as _ex:
                    st.error(f"顧客用Excel: {_ex}")

        # PDF ダウンロードバナー
        if st.session_state.get("_bac_pdf"):
            _pdf_b, _pdf_n = st.session_state["_bac_pdf"]
            st.download_button(
                f"📥 {_pdf_n}",
                _pdf_b, file_name=_pdf_n,
                mime="application/pdf", key="rbac_pdf_dl",
            )
            if st.button("✕ クリア", key="rbac_pdf_clr"):
                st.session_state.pop("_bac_pdf", None); st.rerun()

        # プレビュー
        _preview(recs2_sel if recs2_sel else (recs2 if recs2 else []),
                 ["record_date","product_name","results",
                  "any_deviation","sensory_color","sensory_taste"],
                 ["検査日","製品名","検査結果","判定","色味","食味"])
    with tabs[2]:
        st.markdown("#### 💧 DPD 水質報告書")
        d_from3, d_to3 = date_range_filter("rwat", 30)
        recs3 = get_water_records(date_from=d_from3, date_to=d_to3)
        _badge(len(recs3), "水質検査記録")

        c_pdf3, c_xl3 = st.columns(2)
        with c_pdf3:
            if st.button("📄 PDF 生成", key="rwat_pdf", type="primary",
                          width='stretch'):
                _dl_water_pdf(recs3, d_from3, d_to3)
        with c_xl3:
            if recs3:
                st.download_button("📥 Excel 出力",
                                    water_to_excel(recs3),
                                    file_name=f"水質_{d_from3}_{d_to3}.xlsx",
                                    mime=_XLSX_MIME,
                                    width='stretch', key="rwat_xl")

        _preview(recs3, ["record_date","record_time","location",
                          "dpd_value","is_deviation","worker_name"],
                 ["日付","時刻","場所","DPD(mg/L)","判定","記録者"])

    # ── クレーム ─────────────────────────────────────────
    with tabs[3]:
        st.markdown("#### 📋 クレームレポート")
        c1, c2 = st.columns(2)
        with c1:
            d_from4, d_to4 = date_range_filter("rcomp", 90)
        with c2:
            f_st = st.selectbox(
                "ステータス",
                ["全て","open","in_progress","closed"],
                format_func=lambda x: {
                    "全て":"全て","open":"🔴 未対応",
                    "in_progress":"🟡 対応中","closed":"🟢 完了"
                }.get(x, x),
                key="rcomp_st"
            )
        recs4 = get_complaints(
            status=None if f_st == "全て" else f_st,
            date_from=d_from4, date_to=d_to4
        )
        _badge(len(recs4), "クレーム")
        if recs4:
            st.download_button("📥 Excel 出力",
                                comp_to_excel(recs4),
                                file_name=f"クレーム_{d_from4}_{d_to4}.xlsx",
                                mime=_XLSX_MIME, key="rcomp_xl")
        _preview(recs4, ["receive_date","customer_name","product_name",
                          "category","status","assigned_to"],
                 ["受付日","顧客名","製品名","分類","ステータス","担当者"])

    # ── 月次 ─────────────────────────────────────────────
    with tabs[4]:
        st.markdown("#### 📅 月次レポート")
        c1, c2 = st.columns(2)
        with c1:
            tgt = st.text_input("対象年月（YYYY-MM）",
                                 value=date.today().strftime("%Y-%m"),
                                 key="rmon_m")
            company_m = st.text_input("発行者", value="株式会社丸実屋",
                                       key="rmon_co")
        c_pdf5, c_xl5 = st.columns(2)
        with c_pdf5:
            if st.button("📄 月次 PDF", key="rmon_pdf", type="primary",
                          width='stretch'):
                _dl_monthly_pdf(tgt, company_m)
        with c_xl5:
            if st.button("📥 月次 Excel", key="rmon_xl",
                          width='stretch'):
                _dl_monthly_excel(tgt)



    # ── 日報（製造環境記録） ───────────────────────────────
    with tabs[5]:
        st.markdown("#### 📘 製造環境記録")
        d_from6, d_to6 = date_range_filter("rdaily", 30)
        recs6 = get_daily_reports(date_from=d_from6, date_to=d_to6)
        _badge(len(recs6), "日報")

        c_pdf6, c_xl6 = st.columns(2)
        with c_pdf6:
            if st.button("📄 PDF 生成", key="rdaily_pdf", type="primary",
                          width='stretch'):
                _dl_daily_pdf(recs6, d_from6, d_to6)
        with c_xl6:
            if recs6:
                st.download_button("📥 Excel 出力",
                                    daily_to_excel(recs6),
                                    file_name=f"製造環境記録_{d_from6}_{d_to6}.xlsx",
                                    mime=_XLSX_MIME,
                                    width='stretch', key="rdaily_xl")

        _preview(recs6,
                 ["record_date","boil_check","expiry_check","seal_check",
                  "metal_check","print_check","author_name"],
                 ["記録日","ボイル工程","賞味期限印字","シール",
                  "金属検知","箱詰め印字","作成者"])


# ============================================================
#  Excel 生成
# ============================================================
# ============================================================
#  共通 Excel スタイルエンジン（全帳票共通）
# ============================================================
import openpyxl
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ── カラーパレット ─────────────────────────────────────────
_C = {
    "navy":     "1A3A6E",   # メインヘッダー背景
    "navy_txt": "FFFFFF",   # メインヘッダー文字
    "light":    "E8EAF6",   # ラベル背景
    "gray":     "F5F5F5",   # 偶数行背景
    "white":    "FFFFFF",
    "red_bg":   "FFEBEE",   # 逸脱行背景
    "red_txt":  "C62828",   # 逸脱テキスト
    "ph_hdr":   "1565C0",
    "bac_hdr":  "1B5E20",
    "wat_hdr":  "01579B",
    "wgt_hdr":  "4A148C",
    "comp_hdr": "B71C1C",
    "share_hdr":"37474F",
}
_THIN = Side(style="thin",   color="BDBDBD")
_MED  = Side(style="medium", color="616161")

def _border(t=_THIN, b=_THIN, l=_THIN, r=_THIN):
    return Border(top=t, bottom=b, left=l, right=r)

def _fill(hex_color: str):
    return PatternFill("solid", fgColor=hex_color)

def _font(bold=False, size=9, color="000000", name="メイリオ"):
    return Font(name=name, size=size, bold=bold, color=color)

def _align(h="left", v="center", wrap=False):
    return Alignment(horizontal=h, vertical=v, wrap_text=wrap)


def _new_wb() -> openpyxl.Workbook:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    return wb


def _new_ws(wb, name: str):
    ws = wb.create_sheet(title=name[:31])
    ws.sheet_view.showGridLines = False
    ws.page_setup.paperSize     = ws.PAPERSIZE_A4
    ws.page_setup.orientation   = "portrait"
    ws.page_setup.fitToPage     = True
    ws.page_setup.fitToWidth    = 1
    ws.page_setup.fitToHeight   = 0
    return ws


def _cell(ws, row: int, col: int, val="",
          bold=False, size=9, color="000000",
          fill_hex: str = None, h="left", v="center",
          wrap=False, med_border=False) -> openpyxl.cell.Cell:
    c = ws.cell(row=row, column=col, value=val)
    c.font      = _font(bold=bold, size=size, color=color)
    c.alignment = _align(h=h, v=v, wrap=wrap)
    b = _MED if med_border else _THIN
    c.border    = _border(b, b, b, b)
    if fill_hex:
        c.fill = _fill(fill_hex)
    return c


def _merge_cell(ws, r1, c1, r2, c2, val="",
                bold=False, size=9, color="000000",
                fill_hex=None, h="left", v="center"):
    ws.merge_cells(start_row=r1, start_column=c1,
                   end_row=r2,   end_column=c2)
    c = ws.cell(row=r1, column=c1, value=val)
    c.font      = _font(bold=bold, size=size, color=color)
    c.alignment = _align(h=h, v=v, wrap=True)
    c.border    = _border(_MED, _MED, _MED, _MED)
    if fill_hex:
        c.fill = _fill(fill_hex)
    return c


def _set_col_widths(ws, widths: list[float]):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _title_row(ws, row: int, title: str, ncols: int,
               color_hex: str = None) -> int:
    """タイトル行を挿入して次の行番号を返す"""
    ws.row_dimensions[row].height = 20
    _merge_cell(ws, row, 1, row, ncols, title,
                bold=True, size=12, h="center", v="center",
                color=_C["navy_txt"],
                fill_hex=color_hex or _C["navy"])
    return row + 1


def _info_row(ws, row: int, pairs: list[tuple], ncols_per: int = 2) -> int:
    """ラベル：値 のペアを横並びで出力"""
    ws.row_dimensions[row].height = 15
    col = 1
    for label, value in pairs:
        _cell(ws, row, col,   label, bold=True, size=8,
              fill_hex=_C["light"], h="center")
        _cell(ws, row, col+1, value, size=9)
        col += ncols_per
    return row + 1


def _header_row(ws, row: int, headers: list[str],
                col_start: int = 1, color_hex: str = None) -> int:
    ws.row_dimensions[row].height = 14
    for i, h in enumerate(headers, col_start):
        _cell(ws, row, i, h, bold=True, size=8, h="center",
              color=_C["navy_txt"],
              fill_hex=color_hex or _C["navy"])
    return row + 1


def _data_row(ws, row: int, vals: list,
              is_dev: bool = False, col_start: int = 1,
              dev_col: int = None) -> int:
    ws.row_dimensions[row].height = 13
    bg = _C["red_bg"] if is_dev else (_C["gray"] if row % 2 == 0 else _C["white"])
    for i, v in enumerate(vals, col_start):
        is_dev_col = (dev_col is not None and i == dev_col + col_start - 1)
        fc = _C["red_txt"] if (is_dev and is_dev_col) else "000000"
        _cell(ws, row, i, v, size=8, fill_hex=bg,
              color=fc, wrap=True, h="left", v="top")
    return row + 1


def _wb_to_bytes(wb) -> bytes:
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ── 各帳票 Excel 生成 ────────────────────────────────────

def ph_to_excel(recs: list) -> bytes:
    wb = _new_wb()
    ws = _new_ws(wb, "PH記録")
    _set_col_widths(ws, [12, 8, 28, 8, 8, 14, 30])
    row = _title_row(ws, 1, "PH 検 査 記 録", 7, _C["ph_hdr"])
    row = _header_row(ws, row, ["日付","時刻","製品名","PH値","判定","記録者","備考"],
                      color_hex=_C["ph_hdr"])
    for r in recs:
        dev = bool(r.get("is_deviation"))
        row = _data_row(ws, row, [
            r.get("record_date",""), r.get("record_time",""),
            r.get("product_name",""),
            f"{r.get('ph_value',0):.1f}" if r.get('ph_value') else "",
            "逸脱" if dev else "合格",
            r.get("worker_name",""), r.get("note",""),
        ], is_dev=dev, dev_col=5)
    return _wb_to_bytes(wb)


def bac_to_excel(recs: list) -> bytes:
    wb = _new_wb()
    ws = _new_ws(wb, "菌検査記録")
    _set_col_widths(ws, [12, 28, 50, 8, 10, 10, 10, 10, 12, 14])
    row = _title_row(ws, 1, "菌 検 査 記 録", 10, _C["bac_hdr"])
    row = _header_row(ws, row,
                      ["検査日","製品名","検査結果","判定","色味","食味",
                       "におい","弾力","食感スコア","記録者"],
                      color_hex=_C["bac_hdr"])
    for r in recs:
        dev = bool(r.get("any_deviation"))
        row = _data_row(ws, row, [
            r.get("record_date",""), r.get("product_name",""),
            r.get("results",""), "逸脱あり" if dev else "合格",
            r.get("sensory_color",""), r.get("sensory_taste",""),
            r.get("sensory_smell",""), r.get("sensory_bounce",""),
            r.get("texture_score",""), r.get("worker_name",""),
        ], is_dev=dev, dev_col=4)
    return _wb_to_bytes(wb)


def bac_customer_excel(recs: list, company: str = "株式会社丸実屋") -> bytes:
    """
    菌検査結果 顧客提出用Excel。
    選択されたレコードを1件1行、見やすい書類形式で出力。
    シート構成:
      ・菌検査成績書  : 主シート（顧客提出用）
      ・データ一覧    : 全項目の詳細
    """
    from datetime import date as _date

    COMPANY   = company
    BAC_NAVY  = _C["bac_hdr"]   # 緑系
    TODAY     = _date.today().strftime("%Y年%m月%d日")

    # ── シート1: 菌検査成績書（顧客提出用） ─────────────────
    wb  = _new_wb()
    ws1 = _new_ws(wb, "菌検査成績書")
    _set_col_widths(ws1, [14, 34, 22, 22, 10, 14])
    # 列: A=検査日, B=製品名, C=一般生菌数, D=大腸菌群, E=判定, F=備考

    r = 1
    # タイトル
    ws1.row_dimensions[r].height = 28
    _merge_cell(ws1, r, 1, r, 6, "菌 検 査 成 績 書",
                bold=True, h="center", size=16,
                fill_hex=BAC_NAVY, color=_C["navy_txt"])
    r += 1

    # 発行情報行
    ws1.row_dimensions[r].height = 16
    _cell(ws1, r, 1, "発行者", bold=True, size=8, fill_hex=_C["light"], h="center")
    _merge_cell(ws1, r, 2, r, 4, COMPANY, size=9)
    _cell(ws1, r, 5, "発行日", bold=True, size=8, fill_hex=_C["light"], h="center")
    _cell(ws1, r, 6, TODAY, size=8, h="center")
    r += 1

    # 空行
    ws1.row_dimensions[r].height = 5
    r += 1

    # 列ヘッダー
    ws1.row_dimensions[r].height = 16
    HDR_LABELS = ["検査日", "製品名", "一般生菌数", "大腸菌群", "判定", "備考"]
    for ci, lbl in enumerate(HDR_LABELS, 1):
        _cell(ws1, r, ci, lbl,
              bold=True, size=9, fill_hex=BAC_NAVY,
              color=_C["navy_txt"], h="center")
    r += 1

    # データ行
    for ri, rec in enumerate(recs):
        ws1.row_dimensions[r].height = 15
        is_dev = bool(rec.get("any_deviation"))
        bg     = _C["red_bg"] if is_dev else (_C["gray"] if ri % 2 == 1 else _C["white"])
        jdg_c  = _C["red_txt"] if is_dev else "2e7d32"

        # 結果文字列から各項目を分解
        results_raw = rec.get("results", "") or ""
        bac_val = ""
        col_val = ""
        for part in results_raw.split("／"):
            part = part.strip()
            if "一般生菌数" in part:
                bac_val = part.replace("一般生菌数:", "").replace("一般生菌数：", "").strip()
            elif "大腸菌群" in part:
                col_val = part.replace("大腸菌群:", "").replace("大腸菌群：", "").strip()

        _cell(ws1, r, 1, rec.get("record_date", ""),
              size=9, fill_hex=bg, h="center")
        _cell(ws1, r, 2, rec.get("product_name", ""),
              size=9, fill_hex=bg)
        _cell(ws1, r, 3, bac_val or results_raw[:20],
              size=9, fill_hex=bg, h="center")
        _cell(ws1, r, 4, col_val,
              size=9, fill_hex=bg, h="center")
        _cell(ws1, r, 5, "逸脱" if is_dev else "合格",
              bold=is_dev, size=9, fill_hex=bg, h="center", color=jdg_c)
        _cell(ws1, r, 6, "",
              size=9, fill_hex=bg)
        r += 1

    # 空行 + 基準値注記
    ws1.row_dimensions[r].height = 5
    r += 1
    ws1.row_dimensions[r].height = 13
    _merge_cell(ws1, r, 1, r, 6,
                "【基準値】一般生菌数: 3.0×10³以下　大腸菌群: 陰性",
                size=8, color="555555", fill_hex=_C["light"])
    r += 1

    # 官能評価セクション（データがある場合）
    sensory_keys = ["sensory_color", "sensory_taste", "sensory_smell",
                    "sensory_bounce", "texture_score"]
    sensory_lbls = ["色味", "食味", "におい", "弾力", "食感"]
    has_sensory  = any(rec.get(k) for rec in recs for k in sensory_keys)
    if has_sensory:
        ws1.row_dimensions[r].height = 5
        r += 1
        ws1.row_dimensions[r].height = 14
        _merge_cell(ws1, r, 1, r, 6, "■ 官能評価",
                    bold=True, size=9, fill_hex=BAC_NAVY, color=_C["navy_txt"])
        r += 1
        ws1.row_dimensions[r].height = 14
        s_hdrs = ["検査日", "製品名"] + sensory_lbls
        for ci, lbl in enumerate(s_hdrs, 1):
            _cell(ws1, r, ci, lbl,
                  bold=True, size=8, fill_hex=_C["light"], h="center")
        r += 1
        for ri2, rec in enumerate(recs):
            ws1.row_dimensions[r].height = 13
            bg = _C["gray"] if ri2 % 2 == 1 else _C["white"]
            _cell(ws1, r, 1, rec.get("record_date", ""), size=8, fill_hex=bg, h="center")
            _cell(ws1, r, 2, rec.get("product_name", ""), size=8, fill_hex=bg)
            for ci, k in enumerate(sensory_keys, 3):
                _cell(ws1, r, ci, rec.get(k, "") or "─", size=8, fill_hex=bg, h="center")
            r += 1

    # ── シート2: データ一覧（全項目） ────────────────────────
    ws2 = _new_ws(wb, "データ一覧")
    _set_col_widths(ws2, [12, 28, 50, 8, 10, 10, 10, 10, 12, 14])
    r2 = _title_row(ws2, 1, "菌検査記録 データ一覧", 10, BAC_NAVY)
    r2 = _header_row(ws2, r2,
                     ["検査日","製品名","検査結果","判定",
                      "色味","食味","におい","弾力","食感","記録者"],
                     color_hex=BAC_NAVY)
    for rec in recs:
        dev = bool(rec.get("any_deviation"))
        r2  = _data_row(ws2, r2, [
            rec.get("record_date",""),  rec.get("product_name",""),
            rec.get("results",""),      "逸脱" if dev else "合格",
            rec.get("sensory_color",""), rec.get("sensory_taste",""),
            rec.get("sensory_smell",""), rec.get("sensory_bounce",""),
            rec.get("texture_score",""), rec.get("worker_name",""),
        ], is_dev=dev, dev_col=4)

    return _wb_to_bytes(wb)



def water_to_excel(recs: list) -> bytes:
    wb = _new_wb()
    ws = _new_ws(wb, "水質検査")
    _set_col_widths(ws, [12, 8, 24, 14, 8, 14, 30])
    row = _title_row(ws, 1, "水 質 検 査 記 録（DPD法）", 7, _C["wat_hdr"])
    row = _header_row(ws, row,
                      ["日付","時刻","検査場所","DPD(mg/L)","判定","記録者","備考"],
                      color_hex=_C["wat_hdr"])
    for r in recs:
        dev = bool(r.get("is_deviation"))
        row = _data_row(ws, row, [
            r.get("record_date",""), r.get("record_time",""),
            r.get("location",""),
            f"{r.get('dpd_value',0):.2f}" if r.get('dpd_value') is not None else "",
            "逸脱" if dev else "合格",
            r.get("worker_name",""), r.get("note",""),
        ], is_dev=dev, dev_col=5)
    return _wb_to_bytes(wb)


def comp_to_excel(recs: list) -> bytes:
    sm = {"open": "未対応", "in_progress": "対応中", "closed": "完了"}
    wb = _new_wb()
    ws = _new_ws(wb, "クレーム")
    _set_col_widths(ws, [12, 20, 24, 12, 40, 40, 10, 14, 12])
    row = _title_row(ws, 1, "ク レ ー ム 管 理 台 帳", 9, _C["comp_hdr"])
    row = _header_row(ws, row,
                      ["受付日","顧客名","製品名","分類","内容",
                       "対応内容","ステータス","担当者","完了日"],
                      color_hex=_C["comp_hdr"])
    for r in recs:
        status = r.get("status","")
        is_open = status == "open"
        row = _data_row(ws, row, [
            r.get("receive_date",""), r.get("customer_name",""),
            r.get("product_name",""), r.get("category",""),
            r.get("content",""), r.get("response",""),
            sm.get(status, status),
            r.get("assigned_to",""), r.get("closed_date",""),
        ], is_dev=is_open, dev_col=7)
    return _wb_to_bytes(wb)


def weight_to_excel(recs: list) -> bytes:
    wb = _new_wb()
    ws = _new_ws(wb, "重量検査")
    _set_col_widths(ws, [12, 8, 28, 10, 10, 8, 10, 10, 8, 14, 24])
    row = _title_row(ws, 1, "重 量 検 査 記 録", 11, _C["wgt_hdr"])
    row = _header_row(ws, row,
                      ["日付","時刻","製品名","表示量(g)","実測(g)",
                       "差(g)","上限(g)","下限(g)","判定","記録者","備考"],
                      color_hex=_C["wgt_hdr"])
    for r in recs:
        dev = bool(r.get("is_deviation"))
        row = _data_row(ws, row, [
            r.get("record_date",""), r.get("record_time",""),
            r.get("product_name",""),
            f"{r.get('nominal_g',0):.0f}",
            f"{r.get('measured_g',0):.1f}",
            f"{r.get('diff_g',0):+.2f}",
            f"{r.get('upper_limit_g',0):.2f}",
            f"{r.get('lower_limit_g',0):.2f}",
            "逸脱" if dev else "合格",
            r.get("worker_name",""), r.get("note",""),
        ], is_dev=dev, dev_col=9)
    return _wb_to_bytes(wb)


def monthly_excel(d_from: str, d_to: str) -> bytes:
    from database import get_weight_records
    ph   = get_ph_records(date_from=d_from, date_to=d_to)
    bac  = get_bacteria_records(date_from=d_from, date_to=d_to)
    wat  = get_water_records(date_from=d_from, date_to=d_to)
    wgt  = get_weight_records(date_from=d_from, date_to=d_to)
    comp = get_complaints(date_from=d_from, date_to=d_to)

    wb = _new_wb()

    def _sheet(name, hdr_color, headers, widths, recs_list, row_fn):
        if not recs_list:
            return
        ws = _new_ws(wb, name)
        _set_col_widths(ws, widths)
        r = _title_row(ws, 1, name, len(headers), hdr_color)
        r = _header_row(ws, r, headers, color_hex=hdr_color)
        for rec in recs_list:
            row_fn(ws, r, rec)
            r += 1

    # PH
    _ws_ph = _new_ws(wb, "PH記録")
    _set_col_widths(_ws_ph, [12, 8, 28, 8, 8, 14])
    r = _title_row(_ws_ph, 1, "PH 記 録", 6, _C["ph_hdr"])
    r = _header_row(_ws_ph, r, ["日付","時刻","製品名","PH値","判定","記録者"],
                    color_hex=_C["ph_hdr"])
    for rec in ph:
        dev = bool(rec.get("is_deviation"))
        r = _data_row(_ws_ph, r, [
            rec.get("record_date",""), rec.get("record_time",""),
            rec.get("product_name",""),
            f"{rec.get('ph_value',0):.1f}",
            "逸脱" if dev else "合格", rec.get("worker_name",""),
        ], is_dev=dev, dev_col=5)

    # 菌
    _ws_b = _new_ws(wb, "菌検査")
    _set_col_widths(_ws_b, [12, 28, 50, 8, 14])
    r = _title_row(_ws_b, 1, "菌 検 査 記 録", 5, _C["bac_hdr"])
    r = _header_row(_ws_b, r, ["検査日","製品名","検査結果","判定","記録者"],
                    color_hex=_C["bac_hdr"])
    for rec in bac:
        dev = bool(rec.get("any_deviation"))
        r = _data_row(_ws_b, r, [
            rec.get("record_date",""), rec.get("product_name",""),
            rec.get("results",""), "逸脱" if dev else "合格",
            rec.get("worker_name",""),
        ], is_dev=dev, dev_col=4)

    # 水質
    _ws_w = _new_ws(wb, "水質検査")
    _set_col_widths(_ws_w, [12, 8, 24, 14, 8, 14])
    r = _title_row(_ws_w, 1, "水 質 検 査 記 録", 6, _C["wat_hdr"])
    r = _header_row(_ws_w, r, ["日付","時刻","場所","DPD(mg/L)","判定","記録者"],
                    color_hex=_C["wat_hdr"])
    for rec in wat:
        dev = bool(rec.get("is_deviation"))
        r = _data_row(_ws_w, r, [
            rec.get("record_date",""), rec.get("record_time",""),
            rec.get("location",""),
            f"{rec.get('dpd_value',0):.2f}",
            "逸脱" if dev else "合格", rec.get("worker_name",""),
        ], is_dev=dev, dev_col=5)

    # 重量
    _ws_wg = _new_ws(wb, "重量検査")
    _set_col_widths(_ws_wg, [12, 8, 28, 10, 10, 8, 8, 14])
    r = _title_row(_ws_wg, 1, "重 量 検 査 記 録", 8, _C["wgt_hdr"])
    r = _header_row(_ws_wg, r, ["日付","時刻","製品名","表示量(g)",
                                  "実測(g)","差(g)","判定","記録者"],
                    color_hex=_C["wgt_hdr"])
    for rec in wgt:
        dev = bool(rec.get("is_deviation"))
        r = _data_row(_ws_wg, r, [
            rec.get("record_date",""), rec.get("record_time",""),
            rec.get("product_name",""),
            f"{rec.get('nominal_g',0):.0f}",
            f"{rec.get('measured_g',0):.1f}",
            f"{rec.get('diff_g',0):+.2f}",
            "逸脱" if dev else "合格", rec.get("worker_name",""),
        ], is_dev=dev, dev_col=7)

    # クレーム
    sm = {"open": "未対応", "in_progress": "対応中", "closed": "完了"}
    _ws_c = _new_ws(wb, "クレーム")
    _set_col_widths(_ws_c, [12, 20, 24, 12, 40, 40, 10, 14])
    r = _title_row(_ws_c, 1, "ク レ ー ム", 8, _C["comp_hdr"])
    r = _header_row(_ws_c, r, ["受付日","顧客名","製品名","分類",
                                 "内容","対応内容","ステータス","担当者"],
                    color_hex=_C["comp_hdr"])
    for rec in comp:
        st = rec.get("status","")
        r = _data_row(_ws_c, r, [
            rec.get("receive_date",""), rec.get("customer_name",""),
            rec.get("product_name",""), rec.get("category",""),
            rec.get("content",""), rec.get("response",""),
            sm.get(st, st), rec.get("assigned_to",""),
        ], is_dev=(st == "open"), dev_col=7)

    return _wb_to_bytes(wb)


# ============================================================
#  PDF 生成（reportlab）
# ============================================================
def _estimate_story_height(story, doc_w, doc_h, top_m, bot_m) -> float:
    """story要素の推定高さ（mm）を返す簡易計算"""
    # reportlabの実際のビルド前見積もり
    avail = doc_h - top_m - bot_m
    return avail  # placeholder - actual check done by build

def _scale_font_for_a4(font_scales: list, story_builder,
                        doc, max_iter: int = 3) -> list:
    """
    story_builder(scale) -> story を呼び出し、
    A4に収まるスケールを二分探索で見つける。
    scale は 0.6〜1.0 の範囲。
    """
    # シンプルに固定スケールを返す（実際のpages計算は重いため）
    # 代わりに全フォントサイズを10%縮小した安全版を返す
    for scale in [1.0, 0.9, 0.82, 0.75]:
        story = story_builder(scale)
        # ページ数を推定
        from reportlab.platypus import SimpleDocTemplate
        from io import BytesIO
        try:
            _buf = BytesIO()
            _doc = SimpleDocTemplate(_buf, pagesize=doc.pagesize,
                                      topMargin=doc.topMargin,
                                      bottomMargin=doc.bottomMargin,
                                      leftMargin=doc.leftMargin,
                                      rightMargin=doc.rightMargin)
            _doc.build(story)
            _buf.seek(0)
            # Count pages via PDF
            content = _buf.read()
            pages = content.count(b'/Type /Page\n') + content.count(b'/Type/Page\n')
            if pages == 0:
                pages = content.count(b'endobj') // 10  # rough estimate
            if pages <= 1:
                return story
        except Exception:
            return story
    return story_builder(0.75)


def _register_jp_font() -> str:
    """日本語フォントを登録して fontName を返す"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("HeiseiMin-W3"))
        return "HeiseiMin-W3"
    except Exception:
        try:
            pdfmetrics.registerFont(UnicodeCIDFont("HeiseiKakuGo-W5"))
            return "HeiseiKakuGo-W5"
        except Exception:
            return "Helvetica"


def _build_doc(buffer: io.BytesIO, title: str = ""):
    """A4 ドキュメントを返す"""
    from reportlab.platypus import SimpleDocTemplate
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    return SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=title,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
    )


def _paragraph(text: str, font: str, size: float = 10,
                bold: bool = False, center: bool = False,
                color: str = None):
    """Paragraph を返す"""
    from reportlab.platypus import Paragraph
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib import colors as rc

    txt_color = rc.HexColor(color) if color else rc.black
    style = ParagraphStyle(
        "s",
        fontName=font,
        fontSize=size,
        leading=size * 1.5,
        alignment=TA_CENTER if center else TA_LEFT,
        textColor=txt_color,
        fontWeight="Bold" if bold else "Normal",
    )
    return Paragraph(str(text), style)


def _build_table(data: list[list], col_widths_mm: list[float],
                  font: str, hdr_bg: str = "#1a6ef5"):
    """スタイル付きテーブルを返す"""
    from reportlab.platypus import Table, TableStyle
    from reportlab.lib import colors as rc
    from reportlab.lib.units import mm

    t = Table(data, colWidths=[w * mm for w in col_widths_mm],
              repeatRows=1)

    style = [
        # ヘッダー
        ("FONTNAME",   (0, 0), (-1, -1), font),
        ("FONTSIZE",   (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 0), (-1, 0), rc.HexColor(hdr_bg)),
        ("TEXTCOLOR",  (0, 0), (-1, 0), rc.white),
        ("FONTSIZE",   (0, 0), (-1, 0), 8.5),
        # グリッド
        ("GRID",       (0, 0), (-1, -1), 0.4, rc.HexColor("#d1d5db")),
        ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",  (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
    ]
    # 奇数/偶数行の背景
    for i in range(1, len(data)):
        bg = rc.white if i % 2 == 1 else rc.HexColor("#f9fafb")
        style.append(("BACKGROUND", (0, i), (-1, i), bg))

    t.setStyle(TableStyle(style))
    return t


# ============================================================
#  PH 検査書 PDF（複数日付対応）
# ============================================================
def generate_ph_pdf(recs: list[dict], product: str,
                     d_from: str, d_to: str,
                     company: str = "株式会社丸実屋") -> bytes:
    from reportlab.platypus import Spacer, HRFlowable, PageBreak
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rc
    from reportlab.platypus import TableStyle

    buf  = io.BytesIO()
    font = _register_jp_font()
    doc  = _build_doc(buf, "PH検査成績書")
    story = []

    # 日付ごとにグループ化
    from collections import defaultdict
    by_date = defaultdict(list)
    for r in recs:
        by_date[r["record_date"]].append(r)

    dates = sorted(by_date.keys())

    for idx, dt in enumerate(dates):
        day_recs = by_date[dt]

        # ── ヘッダー ──
        story.append(_paragraph("PH 検 査 成 績 書", font, 16, center=True))
        story.append(Spacer(1, 3 * mm))

        hdr = [
            ["発行者", company, "発行日",
             datetime.now().strftime("%Y年%m月%d日")],
            ["製品名", product, "検査日", dt],
            ["基準値", "PH 11.5±1.0（10.5〜12.5）", "担当者",
             day_recs[0].get("worker_name", "")],
        ]
        story.append(_build_table(hdr, [30, 62, 22, 46], font, "#1a6ef5"))
        story.append(Spacer(1, 4 * mm))

        # ── データ表 ──
        tdata = [["時刻", "製品名", "PH値", "判定", "備考"]]
        for r in day_recs:
            tdata.append([
                r.get("record_time", ""),
                (r.get("product_name", "") or "")[:22],
                f"{r.get('ph_value', 0):.1f}",
                "合格" if not r.get("is_deviation") else "逸脱",
                (r.get("note", "") or "")[:20],
            ])

        t = _build_table(tdata, [20, 52, 18, 16, 54], font)

        # 逸脱行に赤背景
        extra = []
        for i, r in enumerate(day_recs, 1):
            if r.get("is_deviation"):
                extra += [
                    ("BACKGROUND", (0, i), (-1, i), rc.HexColor("#fdecea")),
                    ("TEXTCOLOR",  (3, i), (3, i),  rc.HexColor("#e53935")),
                ]
        if extra:
            t.setStyle(TableStyle(t._cmds + extra))

        story.append(t)
        story.append(Spacer(1, 4 * mm))

        # ── 統計サマリー ──
        total  = len(day_recs)
        passed = sum(1 for r in day_recs if not r.get("is_deviation"))
        avg_ph = sum(r.get("ph_value", 0) for r in day_recs) / max(total, 1)

        summ = [
            ["測定件数", "合格件数", "逸脱件数", "合格率", "平均PH"],
            [str(total), str(passed), str(total - passed),
             safe_rate(passed, total), f"{avg_ph:.2f}"],
        ]
        story.append(_build_table(summ, [32] * 5, font, "#0d9e6e"))
        story.append(Spacer(1, 3 * mm))

        # ページ区切り（最終ページ以外）
        if idx < len(dates) - 1:
            story.append(PageBreak())

    # フッター
    story.append(Spacer(1, 8 * mm))
    story.append(_paragraph(
        f"生成: {datetime.now().strftime('%Y/%m/%d %H:%M')}",
        font, 7, color="#9ca3af"
    ))

    doc.build(story)
    return buf.getvalue()


# ============================================================
#  菌検査報告書 PDF（官能評価・複数日付対応）
# ============================================================
def generate_bacteria_pdf(recs: list[dict], d_from: str, d_to: str,
                            company: str = "株式会社丸実屋") -> bytes:
    """
    菌検査報告書 PDF（A4縦・顧客提出用）
    製品×日付ごとにブロック分け。合否色分け。ページ番号付き。
    """
    from reportlab.platypus import (
        SimpleDocTemplate, Spacer, HRFlowable,
        Table, TableStyle, Paragraph, KeepTogether, PageBreak
    )
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rc
    from reportlab.lib.styles import ParagraphStyle

    buf  = io.BytesIO()
    font = _register_jp_font()

    # ページ番号付き SimpleDocTemplate
    _page_num = [0]
    def _on_page(canvas, doc):
        _page_num[0] += 1
        canvas.saveState()
        canvas.setFont(font, 7)
        canvas.setFillColor(rc.HexColor("#9e9e9e"))
        canvas.drawRightString(A4[0] - 15*mm, 9*mm,
                               f"- {_page_num[0]} -")
        canvas.drawString(15*mm, 9*mm, company)
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf, pagesize=A4, title="菌検査報告書",
        topMargin=14*mm, bottomMargin=18*mm,
        leftMargin=15*mm, rightMargin=15*mm,
    )

    story = []
    NAV_C   = rc.HexColor("#1b5e20")
    LIGHT_C = rc.HexColor("#e8f5e9")
    W       = 165*mm

    # ── ヘッダー ─────────────────────────────────────────────
    story.append(_paragraph("菌 検 査 報 告 書",
                              font, 16, center=True, bold=True))
    story.append(Spacer(1, 1*mm))
    story.append(HRFlowable(width="100%", thickness=2, color=NAV_C))
    story.append(Spacer(1, 2*mm))

    # 発行情報テーブル（2行: 発行者/期間/発行日 | 住所/連絡先）
    info_t = Table(
        [
            ["発行者", company,
             "検査期間", f"{d_from} 〜 {d_to}",
             "発行日", datetime.now().strftime("%Y/%m/%d")],
        ],
        colWidths=[14*mm, 52*mm, 16*mm, 40*mm, 12*mm, 26*mm]
    )
    info_t.setStyle(TableStyle([
        ("FONTNAME",      (0,0), (-1,-1), font),
        ("FONTSIZE",      (0,0), (-1,-1), 8),
        ("BACKGROUND",    (0,0), (0,0),   LIGHT_C),
        ("BACKGROUND",    (2,0), (2,0),   LIGHT_C),
        ("BACKGROUND",    (4,0), (4,0),   LIGHT_C),
        ("TEXTCOLOR",     (0,0), (0,0),   NAV_C),
        ("TEXTCOLOR",     (2,0), (2,0),   NAV_C),
        ("TEXTCOLOR",     (4,0), (4,0),   NAV_C),
        ("GRID",          (0,0), (-1,-1), 0.4, rc.HexColor("#c8e6c9")),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("TOPPADDING",    (0,0), (-1,-1), 4),
        ("BOTTOMPADDING", (0,0), (-1,-1), 4),
        ("LEFTPADDING",   (0,0), (-1,-1), 6),
        ("ALIGN",         (0,0), (0,-1),  "LEFT"),
        ("ALIGN",         (2,0), (2,-1),  "LEFT"),
        ("ALIGN",         (4,0), (4,-1),  "LEFT"),
        ("ALIGN",         (1,0), (1,-1),  "LEFT"),
        ("ALIGN",         (3,0), (3,-1),  "LEFT"),
        ("ALIGN",         (5,0), (5,-1),  "LEFT"),
    ]))
    story.append(info_t)
    story.append(Spacer(1, 6*mm))

    if not recs:
        story.append(_paragraph("この期間のデータがありません", font, 10))
    else:
        # 日付×製品でグループ化
        from collections import OrderedDict
        groups = OrderedDict()
        for r in recs:
            key = (r.get("record_date", ""), r.get("product_name", "") or "")
            groups.setdefault(key, []).append(r)

        _ps_cell = ParagraphStyle(
            "rc", fontName=font, fontSize=8, leading=10, wordWrap="CJK",
            leftIndent=2)

        for gi, ((rec_date, prod_name), grecs) in enumerate(groups.items()):
            any_dev = any(r.get("any_deviation") for r in grecs)
            status_txt   = "逸脱あり" if any_dev else "合格"
            status_color = rc.HexColor("#c62828") if any_dev else rc.HexColor("#2e7d32")

            blk = []

            # 製品ヘッダー
            prod_t = Table(
                [["検査日", rec_date,
                  "製品名", prod_name or "（未記入）",
                  "総合判定", status_txt]],
                colWidths=[14*mm, 28*mm, 14*mm, 60*mm, 16*mm, 22*mm]
            )
            prod_t.setStyle(TableStyle([
                ("FONTNAME",      (0,0), (-1,-1), font),
                ("FONTSIZE",      (0,0), (-1,-1), 9),
                ("FONTSIZE",      (5,0), (5,0),   10),
                ("BOLD",          (5,0), (5,0),   1),
                ("BACKGROUND",    (0,0), (0,0),   LIGHT_C),
                ("BACKGROUND",    (2,0), (2,0),   LIGHT_C),
                ("BACKGROUND",    (4,0), (4,0),   LIGHT_C),
                ("BACKGROUND",    (5,0), (5,0),
                 rc.HexColor("#ffebee") if any_dev else rc.HexColor("#e8f5e9")),
                ("TEXTCOLOR",     (0,0), (0,0),   NAV_C),
                ("TEXTCOLOR",     (2,0), (2,0),   NAV_C),
                ("TEXTCOLOR",     (4,0), (4,0),   NAV_C),
                ("TEXTCOLOR",     (5,0), (5,0),   status_color),
                ("GRID",          (0,0), (-1,-1), 0.5, rc.HexColor("#c8e6c9")),
                ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
                ("ALIGN",         (0,0), (-1,-1), "LEFT"),
                ("ALIGN",         (5,0), (5,0),   "CENTER"),
                ("TOPPADDING",    (0,0), (-1,-1), 5),
                ("BOTTOMPADDING", (0,0), (-1,-1), 5),
                ("LEFTPADDING",   (0,0), (-1,-1), 6),
                ("RIGHTPADDING",  (0,0), (-1,-1), 4),
            ]))
            blk.append(prod_t)
            blk.append(Spacer(1, 2*mm))

            # 検査結果テーブル
            blk.append(_paragraph("■ 検査結果", font, 8.5,
                                    bold=True, color="#1b5e20"))
            blk.append(Spacer(1, 1*mm))

            rows_data = [[
                Paragraph("検査項目", _ps_cell),
                Paragraph("検査結果", _ps_cell),
                Paragraph("判定", _ps_cell),
            ]]
            for r in grecs:
                raw = r.get("results", "") or ""
                parts = [p.strip() for p in
                         raw.replace("；", ";").split(";") if p.strip()]
                if not parts:
                    parts = [raw or "（記録なし）"]
                for pi, line in enumerate(parts[:10]):
                    dev = bool(r.get("any_deviation"))
                    rows_data.append([
                        Paragraph("" if pi > 0 else "菌検査", _ps_cell),
                        Paragraph(line, _ps_cell),
                        Paragraph("不合格" if dev else "合格", _ps_cell),
                    ])

            rt = Table(rows_data, colWidths=[26*mm, 115*mm, 20*mm], repeatRows=1)
            rt_s = [
                ("FONTNAME",      (0,0), (-1,-1), font),
                ("FONTSIZE",      (0,0), (-1,-1), 8),
                ("BACKGROUND",    (0,0), (-1,0),  NAV_C),
                ("TEXTCOLOR",     (0,0), (-1,0),  rc.white),
                ("ALIGN",         (0,0), (-1,-1), "LEFT"),
                ("GRID",          (0,0), (-1,-1), 0.3, rc.HexColor("#c8e6c9")),
                ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
                ("TOPPADDING",    (0,0), (-1,-1), 4),
                ("BOTTOMPADDING", (0,0), (-1,-1), 4),
                ("LEFTPADDING",   (0,0), (-1,-1), 6),
                ("RIGHTPADDING",  (0,0), (-1,-1), 4),
            ]
            any_dev_grp = any(r.get("any_deviation") for r in grecs)
            for ri in range(1, len(rows_data)):
                if any_dev_grp:
                    rt_s.append(("BACKGROUND", (0,ri), (-1,ri), rc.HexColor("#ffebee")))
                    rt_s.append(("TEXTCOLOR",  (2,ri), (2,ri), rc.HexColor("#c62828")))
                else:
                    bg = rc.white if ri % 2 == 1 else rc.HexColor("#f1f8f1")
                    rt_s.append(("BACKGROUND", (0,ri), (-1,ri), bg))
            rt.setStyle(TableStyle(rt_s))
            blk.append(rt)
            blk.append(Spacer(1, 2*mm))

            # 官能評価
            has_sensory = any(
                r.get(k) for r in grecs
                for k in ["sensory_color", "sensory_taste",
                           "sensory_smell", "sensory_bounce", "texture_score"]
            )
            if has_sensory:
                blk.append(_paragraph("■ 官能評価", font, 8.5,
                                        bold=True, color="#1b5e20"))
                blk.append(Spacer(1, 1*mm))
                r0 = grecs[0]
                s_t = Table(
                    [["色味", "食味", "におい", "弾力", "食感スコア"],
                     [r0.get("sensory_color","") or "−",
                      r0.get("sensory_taste","") or "−",
                      r0.get("sensory_smell","") or "−",
                      r0.get("sensory_bounce","") or "−",
                      str(r0.get("texture_score","")) or "−"]],
                    colWidths=[33*mm]*5
                )
                s_t.setStyle(TableStyle([
                    ("FONTNAME",      (0,0), (-1,-1), font),
                    ("FONTSIZE",      (0,0), (-1,-1), 8),
                    ("BACKGROUND",    (0,0), (-1,0),  NAV_C),
                    ("TEXTCOLOR",     (0,0), (-1,0),  rc.white),
                    ("ALIGN",         (0,0), (-1,-1), "CENTER"),
                    ("GRID",          (0,0), (-1,-1), 0.3, rc.HexColor("#c8e6c9")),
                    ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
                    ("TOPPADDING",    (0,0), (-1,-1), 3),
                    ("BOTTOMPADDING", (0,0), (-1,-1), 3),
                ]))
                blk.append(s_t)
                blk.append(Spacer(1, 2*mm))

            # 担当者 + 基準値
            wname = grecs[0].get("worker_name", "") or ""
            foot_lines = []
            if wname:
                foot_lines.append(f"検査担当: {wname}")
            foot_lines.append("【基準値】一般生菌数: 3.0×10³ CFU/g 以下　大腸菌群: 陰性（－）")
            for fl in foot_lines:
                blk.append(_paragraph(fl, font, 7.5, color="#555555"))

            blk.append(Spacer(1, 3*mm))
            blk.append(HRFlowable(
                width="100%", thickness=0.5,
                color=rc.HexColor("#c8e6c9")))
            blk.append(Spacer(1, 3*mm))
            story.append(KeepTogether(blk))

    # フッター
    story.append(Spacer(1, 4*mm))
    story.append(_paragraph(
        f"発行者: {company}　　"
        f"生成日時: {datetime.now().strftime('%Y/%m/%d %H:%M')}　　"
        "※本報告書は品質管理システムにより自動生成されました",
        font, 6.5, color="#9e9e9e"
    ))

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return buf.getvalue()


def generate_water_pdf(recs: list[dict], d_from: str, d_to: str,
                        company: str = "株式会社丸実屋") -> bytes:
    from reportlab.platypus import Spacer
    from reportlab.lib.units import mm

    buf  = io.BytesIO()
    font = _register_jp_font()
    doc  = _build_doc(buf, "水質検査報告書")
    story = []

    story.append(_paragraph("水 質 検 査 報 告 書（DPD 法）", font, 16, center=True))
    story.append(Spacer(1, 3 * mm))
    story.append(_paragraph(
        f"発行者: {company}　期間: {d_from} 〜 {d_to}",
        font, 9, color="#6b7280"
    ))
    story.append(Spacer(1, 5 * mm))

    if recs:
        tdata = [["検査日","時刻","検査場所","DPD(mg/L)","判定","記録者"]]
        for r in recs:
            tdata.append([
                r.get("record_date",""), r.get("record_time",""),
                r.get("location",""),
                f"{r.get('dpd_value', 0):.2f}",
                "合格" if not r.get("is_deviation") else "逸脱",
                r.get("worker_name",""),
            ])
        story.append(_build_table(tdata, [24, 18, 42, 20, 14, 22], font))
    else:
        story.append(_paragraph("この期間のデータがありません", font, 10))

    story.append(Spacer(1, 8 * mm))
    story.append(_paragraph(
        f"基準: 残留塩素 0.1 mg/L 以上（食品衛生法）　"
        f"生成: {datetime.now().strftime('%Y/%m/%d %H:%M')}",
        font, 7, color="#9ca3af"
    ))
    doc.build(story)
    return buf.getvalue()


# ============================================================
#  月次レポート PDF
# ============================================================
def generate_monthly_pdf(ph_stats: dict, water_stats: dict,
                          c_stats: list, year_month: str,
                          company: str = "株式会社丸実屋") -> bytes:
    from reportlab.platypus import Spacer, HRFlowable
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rc

    buf  = io.BytesIO()
    font = _register_jp_font()
    doc  = _build_doc(buf, f"月次品質レポート {year_month}")
    story = []

    story.append(_paragraph(
        f"月次品質管理レポート　{year_month}",
        font, 18, center=True
    ))
    story.append(Spacer(1, 2 * mm))
    story.append(_paragraph(
        f"発行者: {company}　発行日: {datetime.now().strftime('%Y年%m月%d日')}",
        font, 9, center=True, color="#6b7280"
    ))
    story.append(Spacer(1, 5 * mm))
    story.append(HRFlowable(width="100%", thickness=1,
                              color=rc.HexColor("#e5e7eb")))
    story.append(Spacer(1, 5 * mm))

    # PH
    story.append(_paragraph("■ PH 検査サマリー", font, 11))
    story.append(Spacer(1, 2 * mm))
    tot_ph = ph_stats.get("total") or 0
    pas_ph = ph_stats.get("pass_count") or 0
    story.append(_build_table([
        ["測定件数","合格件数","逸脱件数","合格率","平均PH"],
        [str(tot_ph), str(pas_ph), str(tot_ph - pas_ph),
         safe_rate(pas_ph, tot_ph),
         f"{ph_stats.get('avg_ph') or 0:.2f}"],
    ], [32] * 5, font))
    story.append(Spacer(1, 6 * mm))

    # DPD
    story.append(_paragraph("■ 水質検査（DPD）サマリー", font, 11))
    story.append(Spacer(1, 2 * mm))
    tot_w = water_stats.get("total") or 0
    pas_w = water_stats.get("pass_count") or 0
    story.append(_build_table([
        ["測定件数","合格件数","逸脱件数","合格率","平均DPD(mg/L)"],
        [str(tot_w), str(pas_w), str(tot_w - pas_w),
         safe_rate(pas_w, tot_w),
         f"{water_stats.get('avg_dpd') or 0:.2f}"],
    ], [32] * 5, font))
    story.append(Spacer(1, 6 * mm))

    # クレーム
    story.append(_paragraph("■ クレーム統計", font, 11))
    story.append(Spacer(1, 2 * mm))
    if c_stats:
        cdata = [["分類","件数"]]
        for r in c_stats:
            cdata.append([r.get("category",""), str(r.get("cnt", 0))])
        story.append(_build_table(cdata, [110, 40], font))
    else:
        story.append(_paragraph("この期間のクレームはありません", font, 9))

    story.append(Spacer(1, 12 * mm))
    story.append(_paragraph(
        f"本レポートは品質管理システムにより自動生成。"
        f"生成: {datetime.now().strftime('%Y/%m/%d %H:%M')}",
        font, 7, color="#9ca3af"
    ))
    doc.build(story)
    return buf.getvalue()


# ============================================================
#  PDF ダウンロードトリガー（エラー処理）
# ============================================================
def _dl_ph_pdf(recs: list, product: str,
                d_from: str, d_to: str, company: str) -> None:
    if not recs:
        st.warning("⚠️ 出力するデータがありません（日付を選択してください）")
        return
    try:
        data = generate_ph_pdf(recs, product, d_from, d_to, company)
        st.download_button(
            "⬇ PDF をダウンロード", data,
            file_name=f"PH検査書_{d_from}_{d_to}.pdf",
            mime="application/pdf", key="dl_ph_pdf"
        )
        st.toast("✅ PDF を生成しました", icon="📄")
    except Exception as e:
        logger.error("PH PDF error: %s", e)
        st.error(f"❌ PDF 生成に失敗しました。Excel をお試しください。\n詳細: {e}")


def _dl_bac_pdf(recs: list, d_from: str, d_to: str,
                 company: str = "株式会社丸実屋") -> None:
    """菌検査PDF を生成し session_state に保存（タブ外で表示するため）"""
    if not recs:
        st.warning("⚠️ 出力するデータがありません")
        return
    try:
        data = generate_bacteria_pdf(recs, d_from, d_to, company=company)
        st.session_state["_bac_pdf"] = (data, f"菌検査報告書_{d_from}_{d_to}.pdf")
        st.toast("✅ PDF を生成しました。上のダウンロードボタンをクリックしてください", icon="📄")
    except Exception as e:
        logger.error("Bacteria PDF error: %s", e)
        st.error(f"❌ PDF 生成に失敗しました: {e}")


def _dl_water_pdf(recs: list, d_from: str, d_to: str) -> None:
    if not recs:
        st.warning("⚠️ 出力するデータがありません")
        return
    try:
        data = generate_water_pdf(recs, d_from, d_to)
        st.download_button(
            "⬇ PDF をダウンロード", data,
            file_name=f"水質_{d_from}_{d_to}.pdf",
            mime="application/pdf", key="dl_water_pdf"
        )
        st.toast("✅ PDF を生成しました", icon="📄")
    except Exception as e:
        logger.error("Water PDF error: %s", e)
        st.error(f"❌ PDF 生成に失敗しました。\n詳細: {e}")


def _dl_monthly_pdf(tgt_month: str, company: str) -> None:
    try:
        parts = tgt_month.strip().split("-")
        if len(parts) != 2:
            raise ValueError("形式が正しくありません")
        y, m = parts
        df, dt = f"{y}-{m}-01", f"{y}-{m}-31"
        from database import get_water_stats, get_complaint_stats
        ph_s = get_ph_stats(date_from=df, date_to=dt)
        w_s  = get_water_stats(date_from=df, date_to=dt)
        c_s  = get_complaint_stats(date_from=df, date_to=dt)
        data = generate_monthly_pdf(ph_s, w_s, c_s, tgt_month, company)
        st.download_button(
            "⬇ 月次 PDF をダウンロード", data,
            file_name=f"月次レポート_{tgt_month}.pdf",
            mime="application/pdf", key="dl_mon_pdf"
        )
        st.toast("✅ 月次 PDF を生成しました", icon="📄")
    except ValueError as e:
        st.error(f"❌ 年月の形式が正しくありません（例: 2025-01）: {e}")
    except Exception as e:
        logger.error("Monthly PDF error: %s", e)
        st.error(f"❌ PDF 生成に失敗しました。\n詳細: {e}")


def _dl_monthly_excel(tgt_month: str) -> None:
    try:
        parts = tgt_month.strip().split("-")
        if len(parts) != 2:
            raise ValueError("形式が正しくありません")
        y, m = parts
        df, dt = f"{y}-{m}-01", f"{y}-{m}-31"
        data = monthly_excel(df, dt)
        st.download_button(
            "⬇ 月次 Excel をダウンロード", data,
            file_name=f"月次データ_{tgt_month}.xlsx",
            mime=_XLSX_MIME, key="dl_mon_xl"
        )
        st.toast("✅ 月次 Excel を生成しました", icon="📊")
    except ValueError as e:
        st.error(f"❌ 年月の形式が正しくありません（例: 2025-01）: {e}")
    except Exception as e:
        logger.error("Monthly Excel error: %s", e)
        st.error(f"❌ Excel 生成に失敗しました。\n詳細: {e}")


# ============================================================
#  UI ヘルパー
# ============================================================
def _badge(count: int, label: str) -> None:
    c = "#1a6ef5" if count > 0 else "#9ca3af"
    st.markdown(
        f'<span style="background:{c};color:white;padding:3px 14px;'
        f'border-radius:20px;font-size:13px;font-weight:600;">'
        f'📋 {label}：{count}件</span><br><br>',
        unsafe_allow_html=True
    )


def _preview(recs: list, cols: list, labels: list, n: int = 5) -> None:
    if not recs:
        return
    df = pd.DataFrame(recs)
    for c in ["is_deviation", "any_deviation"]:
        if c in df.columns:
            df[c] = df[c].apply(lambda x: "⚠️ 逸脱" if x else "✅ 合格")
    if "status" in df.columns:
        df["status"] = df["status"].map({
            "open": "🔴 未対応",
            "in_progress": "🟡 対応中",
            "closed": "🟢 完了"
        }).fillna(df["status"])
    exist = [c for c in cols if c in df.columns]
    rm    = dict(zip(exist, labels[:len(exist)]))
    with st.expander(f"📋 プレビュー（先頭 {n} 件）"):
        st.dataframe(df[exist].head(n).rename(columns=rm),
                     width='stretch', hide_index=True)


# ============================================================
#  重量検査 PDF 出力
# ============================================================
def generate_weight_pdf(recs: list[dict], d_from: str, d_to: str,
                         product: str = "全製品",
                         company: str = "株式会社丸実屋") -> bytes:
    """重量検査記録 PDF"""
    from reportlab.platypus import Spacer
    from reportlab.lib.units import mm

    buf  = io.BytesIO()
    font = _register_jp_font()
    doc  = _build_doc(buf, f"重量検査記録 {d_from}～{d_to}")
    story = []

    story.append(_paragraph("重 量 検 査 記 録", font, 16, center=True))
    story.append(Spacer(1, 3*mm))
    story.append(_paragraph(
        f"発行者: {company}　期間: {d_from} 〜 {d_to}　製品: {product}",
        font, 9, color="#6b7280"
    ))
    story.append(Spacer(1, 5*mm))

    if recs:
        tdata = [["日付","時刻","製品名","表示量(g)","実測(g)","差(g)","判定","記録者"]]
        for r in recs:
            tdata.append([
                r.get("record_date",""), str(r.get("record_time",""))[:5],
                (r.get("product_name","") or "")[:22],
                f"{r.get('nominal_g',0):.0f}", f"{r.get('measured_g',0):.1f}",
                f"{r.get('diff_g',0):+.1f}",
                "逸脱" if r.get("is_deviation") else "合格",
                r.get("worker_name",""),
            ])
        story.append(_build_table(tdata, [20,14,50,18,16,14,14,24], font))
        story.append(Spacer(1, 4*mm))
        total = len(recs)
        passed = sum(1 for r in recs if not r.get("is_deviation"))
        story.append(_paragraph(
            f"集計: {total}件　合格: {passed}件　逸脱: {total-passed}件",
            font, 9
        ))

    story.append(Spacer(1, 8*mm))
    story.append(_paragraph(
        f"生成: {datetime.now().strftime('%Y/%m/%d %H:%M')}",
        font, 7, color="#9ca3af"
    ))
    doc.build(story)
    return buf.getvalue()



# ============================================================
#  製造工程チェック項目定義（日報Excel/PDFで共用）
# ============================================================
_CHECK_ITEMS = [
    ("boil_check",    "boil_note",    "ボイル連続工程の確認"),
    ("expiry_check",  "expiry_note",  "賞味期限印字の抜取検査"),
    ("seal_check",    "seal_note",    "シール検査"),
    ("metal_check",   "metal_note",   "金属検知機の稼働状況"),
    ("print_check",   "print_note",   "箱詰め印字状況"),
    ("outside_check", "outside_note", "工場外周環境"),
]

# ============================================================
#  日報 Excel（A4縦対応・複合報告書形式）
# ============================================================
def daily_to_excel(recs: list, include_qc: bool = True) -> bytes:
    """
    製造環境記録 Excel（A4縦・顧客提出対応）
    
    全セクションを A-E の5列に統一:
      A : 項目名 / ラベル        (幅 46)
      B : 結果 / 値1             (幅 18)
      C : 処置内容 / 値2         (幅 32)
      D : 値3                    (幅 16)
      E : 判定                   (幅 12)
    承認欄は F・G 列（右上固定）
    """
    from database import (get_ph_records, get_bacteria_records,
                           get_water_records, get_weight_records)

    COMPANY = "株式会社丸実屋"
    NC = 5          # データ列数（A=1 〜 E=5）
    # 列幅: A    B     C     D     E     F(承認ラベル)  G(承認名)
    WIDTHS = [46, 18,   32,   16,   12,   14,           18]

    wb = _new_wb()

    for rec in recs:
        dt       = rec.get("record_date", "")
        author   = rec.get("author_name", "") or ""
        reviewer = (rec.get("approved_by", "") or
                    rec.get("reviewer_name", "") or "")

        ws = _new_ws(wb, f"環境記録_{dt}")
        _set_col_widths(ws, WIDTHS)

        row = 1

        # ─────────────────────────────────────────────────────
        # ① タイトル（A-E）＋ 承認欄ヘッダー（F-G）
        # ─────────────────────────────────────────────────────
        ws.row_dimensions[row].height = 22
        _merge_cell(ws, row, 1, row, NC,
                    "製 造 環 境 記 録 表",
                    bold=True, h="center", size=14,
                    fill_hex=_C["navy"], color=_C["navy_txt"])
        _cell(ws, row, NC+1, "作成者",
              bold=True, size=8, fill_hex=_C["light"], h="center")
        _cell(ws, row, NC+2, "確認者(工場長)",
              bold=True, size=8, fill_hex=_C["light"], h="center")
        row += 1

        # ② 基本情報行（A-E）＋ 承認者名（F-G）
        ws.row_dimensions[row].height = 16
        _cell(ws, row, 1, "発行者", bold=True, size=8,
              fill_hex=_C["light"], h="center")
        _merge_cell(ws, row, 2, row, 3, COMPANY, size=9)
        _cell(ws, row, 4, "記録日", bold=True, size=8,
              fill_hex=_C["light"], h="center")
        _cell(ws, row, 5, dt, size=9)
        _cell(ws, row, NC+1, author,   size=9, h="center")
        _cell(ws, row, NC+2, reviewer, size=9, h="center")
        row += 1

        # 空行
        ws.row_dimensions[row].height = 5
        row += 1

        # ─────────────────────────────────────────────────────
        # ③ 製造工程チェック
        # ─────────────────────────────────────────────────────
        ws.row_dimensions[row].height = 16
        _merge_cell(ws, row, 1, row, NC,
                    "■ 製造工程チェック",
                    bold=True, size=9,
                    fill_hex=_C["navy"], color=_C["navy_txt"])
        row += 1

        # ヘッダー行
        ws.row_dimensions[row].height = 14
        _cell(ws, row, 1, "チェック項目",
              bold=True, size=8, fill_hex=_C["light"], h="center")
        _cell(ws, row, 2, "結果",
              bold=True, size=8, fill_hex=_C["light"], h="center")
        _merge_cell(ws, row, 3, row, NC,
                    "処置内容（異常あり時）",
                    bold=True, size=8, fill_hex=_C["light"], h="center")
        row += 1

        # データ行（6項目）
        for ci, (ck, cn, lbl) in enumerate(_CHECK_ITEMS):
            ws.row_dimensions[row].height = 15
            has_issue = bool(rec.get(ck, 0))
            note      = rec.get(cn, "") or ""
            bg  = _C["red_bg"] if has_issue else (_C["gray"] if ci % 2 == 1 else _C["white"])
            fc  = _C["red_txt"] if has_issue else "000000"
            _cell(ws, row, 1, lbl,
                  size=8, fill_hex=bg)
            _cell(ws, row, 2,
                  "！異常あり" if has_issue else "○ 異常なし",
                  size=8, fill_hex=bg, h="center", color=fc, bold=has_issue)
            _merge_cell(ws, row, 3, row, NC, note,
                        size=8, fill_hex=bg)
            row += 1

        ws.row_dimensions[row].height = 5
        row += 1

        # ─────────────────────────────────────────────────────
        # ④ 品質検査データ（当日分）
        # ─────────────────────────────────────────────────────
        if include_qc:
            ph_d  = get_ph_records(date_from=dt, date_to=dt)
            bac_d = get_bacteria_records(date_from=dt, date_to=dt)
            wat_d = get_water_records(date_from=dt, date_to=dt)
            wgt_d = get_weight_records(date_from=dt, date_to=dt)

            def _qc_block(label, color_hex, h1, h2, h3, h4, data, val_fn, dev_fn):
                """
                QCブロック: 5列固定
                  A=h1, B=h2, C=h3, D=h4, E=判定
                """
                nonlocal row
                # セクションヘッダー
                ws.row_dimensions[row].height = 14
                _merge_cell(ws, row, 1, row, NC,
                            f"■ {label}",
                            bold=True, size=9,
                            fill_hex=color_hex, color=_C["navy_txt"])
                row += 1

                if not data:
                    ws.row_dimensions[row].height = 13
                    _merge_cell(ws, row, 1, row, NC, "未実施",
                                size=8, h="center",
                                fill_hex=_C["gray"], color="9E9E9E")
                    row += 2
                    return

                # 列ヘッダー
                ws.row_dimensions[row].height = 13
                _cell(ws, row, 1, h1, bold=True, size=8, fill_hex=_C["light"], h="center")
                _cell(ws, row, 2, h2, bold=True, size=8, fill_hex=_C["light"], h="center")
                _cell(ws, row, 3, h3, bold=True, size=8, fill_hex=_C["light"], h="center")
                _cell(ws, row, 4, h4, bold=True, size=8, fill_hex=_C["light"], h="center")
                _cell(ws, row, NC, "判定", bold=True, size=8, fill_hex=_C["light"], h="center")
                row += 1

                for ri, r_ in enumerate(data[:8]):
                    ws.row_dimensions[row].height = 13
                    is_dev = bool(dev_fn(r_))
                    bg = _C["red_bg"] if is_dev else (_C["gray"] if ri % 2 == 1 else _C["white"])
                    v1, v2, v3, v4 = val_fn(r_)
                    _cell(ws, row, 1, str(v1), size=8, fill_hex=bg)
                    _cell(ws, row, 2, str(v2), size=8, fill_hex=bg)
                    _cell(ws, row, 3, str(v3), size=8, fill_hex=bg, wrap=True)
                    _cell(ws, row, 4, str(v4), size=8, fill_hex=bg)
                    _cell(ws, row, NC,
                          "逸脱" if is_dev else "合格",
                          size=8, fill_hex=bg, h="center",
                          color=_C["red_txt"] if is_dev else "2e7d32", bold=is_dev)
                    row += 1

                ws.row_dimensions[row].height = 5
                row += 1

            _qc_block("PH記録", _C["ph_hdr"],
                      "時刻", "製品名", "PH値", "記録者",
                      ph_d,
                      lambda r: (
                          r.get("record_time", "")[:5],
                          (r.get("product_name", "") or "")[:22],
                          f"PH {float(r.get('ph_value', 0)):.1f}" if r.get("ph_value") else "",
                          r.get("worker_name", "") or "",
                      ),
                      lambda r: r.get("is_deviation"))

            _qc_block("菌検査", _C["bac_hdr"],
                      "検査日", "製品名", "検査結果", "記録者",
                      bac_d,
                      lambda r: (
                          r.get("record_date", ""),
                          (r.get("product_name", "") or "")[:20],
                          (r.get("results", "") or "")[:30],
                          r.get("worker_name", "") or "",
                      ),
                      lambda r: r.get("any_deviation"))

            _qc_block("水質検査(DPD)", _C["wat_hdr"],
                      "時刻", "場所", "DPD(mg/L)", "記録者",
                      wat_d,
                      lambda r: (
                          r.get("record_time", "")[:5],
                          r.get("location", "")[:20],
                          f"{float(r.get('dpd_value', 0)):.2f}" if r.get("dpd_value") is not None else "",
                          r.get("worker_name", "") or "",
                      ),
                      lambda r: r.get("is_deviation"))

            _qc_block("重量検査", _C["wgt_hdr"],
                      "時刻", "製品名", "実測(g)/表示(g)", "差(g)",
                      wgt_d,
                      lambda r: (
                          r.get("record_time", "")[:5],
                          (r.get("product_name", "") or "")[:20],
                          f"{float(r.get('measured_g', 0)):.1f} / {float(r.get('nominal_g', 0)):.0f}",
                          f"{float(r.get('diff_g', 0)):+.2f}",
                      ),
                      lambda r: r.get("is_deviation"))

        # ─────────────────────────────────────────────────────
        # ⑤ 記事・特記事項
        # ─────────────────────────────────────────────────────
        ws.row_dimensions[row].height = 15
        _merge_cell(ws, row, 1, row, NC,
                    "■ 記事・特記事項",
                    bold=True, size=9,
                    fill_hex=_C["navy"], color=_C["navy_txt"])
        row += 1

        ws.row_dimensions[row].height = 14
        _merge_cell(ws, row, 1, row, NC,
                    "その日起こったこと・外周環境・有害生物・ライン異常・機器メンテナンス等",
                    size=7, fill_hex=_C["light"], color="555555")
        ws.cell(row=row, column=1).alignment = _align(h="left", v="center", wrap=False)
        row += 1

        # 特記事項: 文字数に応じて行高を自動調整 (wrap_text=True)
        free_text = rec.get("free_note", "") or ""
        # 折り返し計算: 1行約30文字、1行15px、最低75px
        _estimated_lines = max(1, len(free_text) // 28 + free_text.count("\n") + 1)
        _row_h = max(75, _estimated_lines * 16)
        ws.row_dimensions[row].height = _row_h
        _merge_cell(ws, row, 1, row, NC, free_text, size=9)
        from openpyxl.styles import Alignment as _OXAlign
        ws.cell(row=row, column=1).alignment = _OXAlign(
            horizontal="left", vertical="top", wrap_text=True)
        row += 2

    # ─────────────────────────────────────────────────────────
    # QCデータ別シート（期間全体一覧）
    # ─────────────────────────────────────────────────────────
    if include_qc and recs:
        dates  = [r["record_date"] for r in recs]
        d_min, d_max = min(dates), max(dates)

        ph_all  = get_ph_records(date_from=d_min, date_to=d_max)
        bac_all = get_bacteria_records(date_from=d_min, date_to=d_max)
        wat_all = get_water_records(date_from=d_min, date_to=d_max)
        wgt_all = get_weight_records(date_from=d_min, date_to=d_max)

        def _extra_sheet(name, color_hex, headers, widths, data, val_fn, dev_fn):
            if not data:
                return
            ws2 = _new_ws(wb, name)
            _set_col_widths(ws2, widths)
            r2 = _title_row(ws2, 1, name, len(headers), color_hex)
            r2 = _header_row(ws2, r2, headers, color_hex=color_hex)
            for ri, rec_ in enumerate(data):
                is_dev = bool(dev_fn(rec_))
                r2 = _data_row(ws2, r2, val_fn(rec_), is_dev=is_dev)

        _extra_sheet("PH記録(期間)", _C["ph_hdr"],
                     ["日付","時刻","製品名","PH値","判定","記録者"],
                     [12,8,28,8,8,14], ph_all,
                     lambda r: [r.get("record_date",""), r.get("record_time",""),
                                 r.get("product_name",""),
                                 f"{float(r.get('ph_value',0)):.1f}" if r.get("ph_value") else "",
                                 "逸脱" if r.get("is_deviation") else "合格",
                                 r.get("worker_name","")],
                     lambda r: r.get("is_deviation"))

        _extra_sheet("菌検査(期間)", _C["bac_hdr"],
                     ["検査日","製品名","検査結果","判定","記録者"],
                     [12,28,50,8,14], bac_all,
                     lambda r: [r.get("record_date",""), r.get("product_name",""),
                                 r.get("results",""),
                                 "逸脱" if r.get("any_deviation") else "合格",
                                 r.get("worker_name","")],
                     lambda r: r.get("any_deviation"))

        _extra_sheet("水質検査(期間)", _C["wat_hdr"],
                     ["日付","時刻","場所","DPD(mg/L)","判定","記録者"],
                     [12,8,24,12,8,14], wat_all,
                     lambda r: [r.get("record_date",""), r.get("record_time",""),
                                 r.get("location",""),
                                 f"{float(r.get('dpd_value',0)):.2f}" if r.get("dpd_value") is not None else "",
                                 "逸脱" if r.get("is_deviation") else "合格",
                                 r.get("worker_name","")],
                     lambda r: r.get("is_deviation"))

        _extra_sheet("重量検査(期間)", _C["wgt_hdr"],
                     ["日付","時刻","製品名","表示(g)","実測(g)","差(g)","判定","記録者"],
                     [12,8,26,9,9,8,8,14], wgt_all,
                     lambda r: [r.get("record_date",""), r.get("record_time",""),
                                 r.get("product_name",""),
                                 f"{r.get('nominal_g',0):.0f}",
                                 f"{r.get('measured_g',0):.1f}",
                                 f"{r.get('diff_g',0):+.2f}",
                                 "逸脱" if r.get("is_deviation") else "合格",
                                 r.get("worker_name","")],
                     lambda r: r.get("is_deviation"))

    return _wb_to_bytes(wb)

def _safe_float(v, default=0.0):
    try:
        return float(v) if v not in (None, "", "N/A") else default
    except Exception:
        return default


def _qc_summary_for_date(record_date: str) -> dict:
    """指定日のQCデータをまとめて返す"""
    from database import (
        get_ph_records, get_bacteria_records,
        get_water_records, get_weight_records,
    )
    return {
        "ph":  get_ph_records(date_from=record_date, date_to=record_date),
        "bac": get_bacteria_records(date_from=record_date, date_to=record_date),
        "wat": get_water_records(date_from=record_date, date_to=record_date),
        "wgt": get_weight_records(date_from=record_date, date_to=record_date),
    }


# ============================================================
#  QCセクション（日報PDF用・フォント大きめ統一版）
# ============================================================
def _build_qc_section(qc: dict, font: str) -> list:
    """
    品質検査データを見やすいテーブルで返す（フォント8.5pt）。
    データがある検査のみ表示。最大5件/検査種別。
    """
    from reportlab.platypus import Spacer, Table, TableStyle, Paragraph
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rc
    from reportlab.lib.styles import ParagraphStyle

    elems = []
    FS    = 8.5   # データセル基本フォントサイズ
    FS_H  = 8.5   # ヘッダーフォントサイズ
    PAD   = 4     # セルパディング

    def _cell_ps(is_dev_cell=False):
        return ParagraphStyle("qc_c", fontName=font,
                               fontSize=FS, leading=FS + 2,
                               textColor=rc.HexColor("#c62828") if is_dev_cell
                               else rc.black)

    def _make_table(color_hex, headers, col_widths_mm, data_rows, dev_flags):
        """ヘッダー＋データ行テーブル。最終列＝判定（中央）。"""
        hdr_c = rc.HexColor(color_hex)
        rows  = [headers]
        for vals, is_dev in zip(data_rows, dev_flags):
            row = []
            for vi, v in enumerate(vals):
                last = (vi == len(vals) - 1)
                row.append(Paragraph(str(v),
                    _cell_ps(is_dev_cell=(is_dev and last))))
            rows.append(row)

        cw = [w * mm for w in col_widths_mm]
        t  = Table(rows, colWidths=cw, repeatRows=1)
        ts = [
            ("FONTNAME",      (0,0), (-1,-1), font),
            ("FONTSIZE",      (0,0), (-1,-1), FS),
            ("FONTSIZE",      (0,0), (-1,0),  FS_H),
            ("BACKGROUND",    (0,0), (-1,0),  hdr_c),
            ("TEXTCOLOR",     (0,0), (-1,0),  rc.white),
            ("GRID",          (0,0), (-1,-1), 0.4, rc.HexColor("#d0d0d0")),
            ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
            ("ALIGN",         (0,0), (-1,0),  "LEFT"),
            ("ALIGN",         (0,1), (-1,-1), "LEFT"),
            ("TOPPADDING",    (0,0), (-1,-1), PAD),
            ("BOTTOMPADDING", (0,0), (-1,-1), PAD),
            ("LEFTPADDING",   (0,0), (-1,-1), 5),
            # 判定列（最終列）は中央
            ("ALIGN",  (-1,0), (-1,-1), "CENTER"),
        ]
        for i, is_dev in enumerate(dev_flags, 1):
            bg = rc.HexColor("#ffebee") if is_dev \
                 else (rc.white if i % 2 == 1 else rc.HexColor("#f5f5f5"))
            ts.append(("BACKGROUND", (0,i), (-1,i), bg))
        t.setStyle(TableStyle(ts))
        return t

    def _summary_line(text, color):
        return _paragraph(text, font, 8, bold=False, color=color)

    # ── PH 記録 ─────────────────────────────────────────────
    ph = qc.get("ph", [])
    if ph:
        devs = sum(1 for r in ph if r.get("is_deviation"))
        avg  = sum(_safe_float(r.get("ph_value", 0)) for r in ph) / len(ph)
        elems.append(_summary_line(
            f"◆ PH記録  {len(ph)}件　合格 {len(ph)-devs}件　"
            f"逸脱 {devs}件　平均 PH {avg:.2f}", "#1565c0"))
        elems.append(Spacer(1, 1*mm))
        rows = [[r.get("record_time","")[:5],
                 (r.get("product_name","") or "")[:18],
                 f"PH {_safe_float(r.get('ph_value',0)):.1f}",
                 "逸脱" if r.get("is_deviation") else "合格"]
                for r in ph[:5]]
        dflg = [bool(r.get("is_deviation")) for r in ph[:5]]
        elems.append(_make_table("#1565c0",
            ["時刻","製品名","PH値","判定"], [16,100,18,16], rows, dflg))
    else:
        elems.append(_summary_line("◆ PH記録  ─  未実施", "#9e9e9e"))
    elems.append(Spacer(1, 2*mm))

    # ── 菌 検査 ─────────────────────────────────────────────
    bac = qc.get("bac", [])
    if bac:
        devs = sum(1 for r in bac if r.get("any_deviation"))
        elems.append(_summary_line(
            f"◆ 菌検査  {len(bac)}件　合格 {len(bac)-devs}件　逸脱 {devs}件",
            "#1b5e20"))
        elems.append(Spacer(1, 1*mm))
        rows = [[r.get("record_date",""),
                 (r.get("product_name","") or "")[:16],
                 (r.get("results","") or "")[:28],
                 "逸脱" if r.get("any_deviation") else "合格"]
                for r in bac[:5]]
        dflg = [bool(r.get("any_deviation")) for r in bac[:5]]
        elems.append(_make_table("#1b5e20",
            ["日付","製品名","検査結果","判定"], [18,56,60,16], rows, dflg))
    else:
        elems.append(_summary_line("◆ 菌検査  ─  未実施", "#9e9e9e"))
    elems.append(Spacer(1, 2*mm))

    # ── 水質検査 ────────────────────────────────────────────
    wat = qc.get("wat", [])
    if wat:
        devs = sum(1 for r in wat if r.get("is_deviation"))
        avg  = sum(_safe_float(r.get("dpd_value",0)) for r in wat) / len(wat)
        elems.append(_summary_line(
            f"◆ 水質検査  {len(wat)}件　合格 {len(wat)-devs}件　"
            f"逸脱 {devs}件　平均DPD {avg:.2f} mg/L", "#01579b"))
        elems.append(Spacer(1, 1*mm))
        rows = [[r.get("record_time","")[:5],
                 r.get("location","")[:18],
                 f"{_safe_float(r.get('dpd_value',0)):.2f} mg/L",
                 "逸脱" if r.get("is_deviation") else "合格"]
                for r in wat[:5]]
        dflg = [bool(r.get("is_deviation")) for r in wat[:5]]
        elems.append(_make_table("#01579b",
            ["時刻","場所","DPD値","判定"], [16,96,22,16], rows, dflg))
    else:
        elems.append(_summary_line("◆ 水質検査  ─  未実施", "#9e9e9e"))
    elems.append(Spacer(1, 2*mm))

    # ── 重量検査 ────────────────────────────────────────────
    wgt = qc.get("wgt", [])
    if wgt:
        devs = sum(1 for r in wgt if r.get("is_deviation"))
        elems.append(_summary_line(
            f"◆ 重量検査  {len(wgt)}件　合格 {len(wgt)-devs}件　逸脱 {devs}件",
            "#4a148c"))
        elems.append(Spacer(1, 1*mm))
        rows = [[r.get("record_time","")[:5],
                 (r.get("product_name","") or "")[:18],
                 f"{_safe_float(r.get('measured_g',0)):.1f} g",
                 "逸脱" if r.get("is_deviation") else "合格"]
                for r in wgt[:5]]
        dflg = [bool(r.get("is_deviation")) for r in wgt[:5]]
        elems.append(_make_table("#4a148c",
            ["時刻","製品名","実測値","判定"], [16,100,18,16], rows, dflg))
    else:
        elems.append(_summary_line("◆ 重量検査  ─  未実施", "#9e9e9e"))

    return elems


# ============================================================
#  共通: 確認者/作成者 承認テーブル（全PDF共用）
# ============================================================
def _make_sign_table(font, author: str, reviewer: str = ""):
    """
    確認者（左）/ 作成者（右）の2行承認テーブルを返す。
      行1: ラベル  (6mm・水色背景)
      行2: 氏名    (8mm・確認者=reviewer or 空欄、作成者=author)
    押印スペース行は設けない。
    """
    from reportlab.platypus import Table, TableStyle, Paragraph
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rc
    from reportlab.lib.styles import ParagraphStyle

    LIGHT = rc.HexColor("#e8eaf6")
    NAVY  = rc.HexColor("#1a3a6e")
    lbl_ps  = ParagraphStyle("_slbl", fontName=font, fontSize=5.8,
                              leading=7, alignment=1, textColor=NAVY)
    name_ps = ParagraphStyle("_snam", fontName=font, fontSize=9,
                              leading=10, alignment=1)

    tbl = Table(
        [
            [Paragraph("確認者", lbl_ps), Paragraph("作成者", lbl_ps)],
            [Paragraph(reviewer, name_ps) if reviewer else "",
             Paragraph(author,   name_ps) if author   else ""],
        ],
        colWidths=[23*mm, 23*mm],
        rowHeights=[6*mm, 8*mm],
    )
    tbl.setStyle(TableStyle([
        ("FONTNAME",      (0,0), (-1,-1), font),
        ("BACKGROUND",    (0,0), (-1,0),  LIGHT),
        ("ALIGN",         (0,0), (-1,-1), "CENTER"),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("GRID",          (0,0), (-1,-1), 0.7, rc.HexColor("#7986cb")),
        ("TOPPADDING",    (0,0), (-1,-1), 1),
        ("BOTTOMPADDING", (0,0), (-1,-1), 1),
    ]))
    return tbl


# ============================================================
#  日報 PDF story（A4縦・大フォント・押印欄付き）
# ============================================================
def _build_daily_story(rec: dict, font: str, company: str,
                        include_qc: bool = True) -> list:
    """
    製造環境記録 PDF story。

    レイアウト方針
    ─────────────
    ・有効幅 150mm（左右余白 15mm×2）
    ・タイトル 16pt、セクション見出し 10pt
    ・チェック表データ 9.5pt、行高 7mm
    ・QCデータ 8.5pt
    ・右上承認欄：ラベル行 6mm ＋ 氏名行 8mm（押印行なし）
    ・特記事項欄：最低 18mm 確保
    """
    from reportlab.platypus import (
        Spacer, HRFlowable, Table, TableStyle, Paragraph, KeepTogether
    )
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rc
    from reportlab.lib.styles import ParagraphStyle

    W       = 150 * mm   # 有効幅
    NAVY    = rc.HexColor("#1a3a6e")
    LIGHT   = rc.HexColor("#e8eaf6")
    GRAY    = rc.HexColor("#f5f5f5")
    RED_BG  = rc.HexColor("#ffebee")
    RED_TXT = rc.HexColor("#c62828")

    story = []
    dt       = rec.get("record_date", "")
    author   = rec.get("author_name",   "") or ""
    # 承認済みの場合は approved_by を確認者として使用
    approver = (rec.get("approved_by", "") or
                rec.get("reviewer_name", "") or "")
    approved_at = rec.get("approved_at", "") or ""

    # ══════════════════════════════════════════════════════════
    # ① タイトル ＋ 右上承認欄（2行：ラベル / 氏名）
    # ══════════════════════════════════════════════════════════
    sign_tbl = _make_sign_table(font, author, approver)

    title_tbl = Table(
        [[_paragraph("製 造 環 境 記 録 表", font, 16,
                      center=True, bold=True),
          sign_tbl]],
        colWidths=[104*mm, 46*mm],
    )
    title_tbl.setStyle(TableStyle([
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("ALIGN",         (1,0), (1,0),   "RIGHT"),
        ("LEFTPADDING",   (0,0), (-1,-1), 0),
        ("RIGHTPADDING",  (0,0), (-1,-1), 0),
        ("TOPPADDING",    (0,0), (-1,-1), 0),
        ("BOTTOMPADDING", (0,0), (-1,-1), 0),
    ]))
    story.append(title_tbl)
    story.append(Spacer(1, 2*mm))
    story.append(HRFlowable(width="100%", thickness=2.5, color=NAVY))
    story.append(Spacer(1, 2.5*mm))

    # ══════════════════════════════════════════════════════════
    # ② 基本情報（発行者 / 記録日）
    # ══════════════════════════════════════════════════════════
    info_tbl = Table(
        [["発行者", company, "記録日", dt]],
        colWidths=[14*mm, 76*mm, 14*mm, 46*mm],
    )
    info_tbl.setStyle(TableStyle([
        ("FONTNAME",      (0,0), (-1,-1), font),
        ("FONTSIZE",      (0,0), (-1,-1), 9.5),
        ("BACKGROUND",    (0,0), (0,0),   LIGHT),
        ("BACKGROUND",    (2,0), (2,0),   LIGHT),
        ("TEXTCOLOR",     (0,0), (0,0),   NAVY),
        ("TEXTCOLOR",     (2,0), (2,0),   NAVY),
        ("GRID",          (0,0), (-1,-1), 0.5, rc.HexColor("#9e9e9e")),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("ALIGN",         (0,0), (0,0),   "CENTER"),
        ("ALIGN",         (2,0), (2,0),   "CENTER"),
        ("TOPPADDING",    (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
        ("LEFTPADDING",   (0,0), (-1,-1), 5),
    ]))
    story.append(info_tbl)
    story.append(Spacer(1, 3*mm))

    # ══════════════════════════════════════════════════════════
    # ③ 製造工程チェック（9.5pt・行高 7mm）
    # ══════════════════════════════════════════════════════════
    story.append(_paragraph("■ 製造工程チェック", font, 10, bold=True, color="#1a3a6e"))
    story.append(Spacer(1, 1.5*mm))

    note_ps = ParagraphStyle("note_c", fontName=font, fontSize=9.5, leading=11.5)

    chk_rows = [["チェック項目", "結果", "処置内容（異常あり時）"]]
    for ck, cn, lbl in _CHECK_ITEMS:
        has_issue = bool(rec.get(ck, 0))
        note      = rec.get(cn, "") or ""
        chk_rows.append([
            lbl,
            "！異常あり" if has_issue else "○ 異常なし",
            Paragraph(note, note_ps),
        ])

    chk_tbl = Table(chk_rows, colWidths=[62*mm, 28*mm, 60*mm], repeatRows=1)
    chk_ts  = [
        ("FONTNAME",      (0,0), (-1,-1), font),
        ("FONTSIZE",      (0,0), (-1,-1), 9.5),
        ("FONTSIZE",      (0,0), (-1,0),  9),
        ("BACKGROUND",    (0,0), (-1,0),  NAVY),
        ("TEXTCOLOR",     (0,0), (-1,0),  rc.white),
        ("ALIGN",         (0,0), (-1,0),  "CENTER"),
        ("ALIGN",         (1,1), (1,-1),  "CENTER"),
        ("GRID",          (0,0), (-1,-1), 0.5, rc.HexColor("#bdbdbd")),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0,0), (-1,-1), [None]),   # 個別に設定
        ("TOPPADDING",    (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,0),  5),
        ("LEFTPADDING",   (0,0), (-1,-1), 6),
        ("MINROWHEIGHT",  (0,1), (-1,-1), 7*mm),
    ]
    for i in range(1, len(chk_rows)):
        has = bool(rec.get(_CHECK_ITEMS[i-1][0], 0))
        chk_ts.append(("BACKGROUND", (0,i), (-1,i),
                        RED_BG if has else (rc.white if i%2==1 else GRAY)))
        if has:
            chk_ts.append(("TEXTCOLOR", (1,i), (1,i), RED_TXT))
    chk_tbl.setStyle(TableStyle(chk_ts))
    story.append(chk_tbl)
    story.append(Spacer(1, 3*mm))

    # ══════════════════════════════════════════════════════════
    # ④ 品質検査データ（当日分）
    # ══════════════════════════════════════════════════════════
    if include_qc:
        story.append(_paragraph("■ 品質検査データ（当日分）", font, 10,
                                  bold=True, color="#1a3a6e"))
        story.append(Spacer(1, 1.5*mm))
        qc = _qc_summary_for_date(dt)
        story += _build_qc_section(qc, font)
        story.append(Spacer(1, 3*mm))

    # ══════════════════════════════════════════════════════════
    # ⑤ 記事・特記事項
    # ══════════════════════════════════════════════════════════
    story.append(_paragraph("■ 記事・特記事項", font, 10, bold=True, color="#1a3a6e"))
    story.append(Spacer(1, 1.5*mm))
    free_raw = rec.get("free_note", "") or ""
    # Paragraphで折り返し対応（枠からはみ出さない）
    _hint_ps = ParagraphStyle("_fhint", fontName=font, fontSize=8,
                               leading=10, textColor=NAVY)
    _body_ps = ParagraphStyle("_fbody", fontName=font, fontSize=9.5,
                               leading=13, wordWrap="CJK")
    free_tbl = Table(
        [[Paragraph("その日起こったこと・外周環境・有害生物・ライン異常・機器メンテナンス等",
                    _hint_ps)],
         [Paragraph(free_raw.replace("\n", "<br/>"), _body_ps)]],
        colWidths=[W],
    )
    free_tbl.setStyle(TableStyle([
        ("FONTNAME",      (0,0), (-1,-1), font),
        ("BACKGROUND",    (0,0), (0,0),   LIGHT),
        ("GRID",          (0,0), (-1,-1), 0.5, rc.HexColor("#9e9e9e")),
        ("VALIGN",        (0,0), (-1,-1), "TOP"),
        ("TOPPADDING",    (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (0,0),   4),
        ("BOTTOMPADDING", (0,1), (0,1),   10),
        ("LEFTPADDING",   (0,0), (-1,-1), 6),
        ("RIGHTPADDING",  (0,0), (-1,-1), 6),
        ("MINROWHEIGHT",  (0,1), (0,1),   18*mm),
    ]))
    story.append(free_tbl)
    story.append(Spacer(1, 4*mm))

    # フッター罫線
    story.append(HRFlowable(width="100%", thickness=0.6, color=rc.HexColor("#bdbdbd")))
    story.append(Spacer(1, 1.5*mm))
    story.append(_paragraph(
        f"発行者: {company}　　"
        f"生成日時: {datetime.now().strftime('%Y/%m/%d %H:%M')}",
        font, 7.5, color="#9e9e9e"
    ))
    return story


def generate_daily_pdf(rec: dict,
                        company: str = "株式会社丸実屋",
                        include_qc: bool = True) -> bytes:
    """1日分の製造環境記録 PDF（A4縦）"""
    from reportlab.platypus import SimpleDocTemplate
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm

    buf = io.BytesIO()
    font = _register_jp_font()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, title="製造環境記録表",
        topMargin=12*mm, bottomMargin=12*mm,
        leftMargin=15*mm, rightMargin=15*mm,
    )
    doc.build(_build_daily_story(rec, font, company, include_qc))
    return buf.getvalue()


def generate_daily_pdf_range(recs: list[dict],
                               d_from: str, d_to: str,
                               company: str = "株式会社丸実屋",
                               include_qc: bool = True) -> bytes:
    """複数日分の製造環境記録（1日1ページ）"""
    from reportlab.platypus import SimpleDocTemplate, PageBreak
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm

    if not recs:
        return b""
    buf  = io.BytesIO()
    font = _register_jp_font()
    doc  = SimpleDocTemplate(
        buf, pagesize=A4, title=f"製造環境記録表 {d_from}～{d_to}",
        topMargin=12*mm, bottomMargin=12*mm,
        leftMargin=15*mm, rightMargin=15*mm,
    )
    story = []
    for i, rec in enumerate(recs):
        story += _build_daily_story(rec, font, company, include_qc)
        if i < len(recs) - 1:
            story.append(PageBreak())
    doc.build(story)
    return buf.getvalue()


def _dl_daily_pdf(recs: list, d_from: str, d_to: str,
                   company: str = "株式会社丸実屋",
                   include_qc: bool = True) -> None:
    if not recs:
        st.warning("⚠️ 出力するデータがありません")
        return
    try:
        data = generate_daily_pdf_range(recs, d_from, d_to, company, include_qc)
        st.download_button(
            "⬇ PDF をダウンロード", data,
            file_name=f"製造環境記録_{d_from}_{d_to}.pdf",
            mime="application/pdf", key="dl_daily_pdf"
        )
        st.toast("✅ 製造環境記録 PDF を生成しました", icon="📘")
    except Exception as e:
        logger.error("Daily PDF error: %s", e)
        st.error(f"❌ PDF 生成に失敗しました。\\n詳細: {e}")


# ============================================================
#  社内共有 Excel
# ============================================================
def shared_to_excel(rec: dict, members: list) -> bytes:
    """社内共有情報 Excel（A4縦・PDF同等レイアウト）"""
    wb = _new_wb()
    ws = _new_ws(wb, "社内共有")
    SHARE_COL = "37474F"

    _set_col_widths(ws, [6, 18, 22, 22, 22, 22, 10])

    row = 1
    # タイトル
    ws.row_dimensions[row].height = 22
    cat = rec.get("category", "共有事項")
    _merge_cell(ws, row, 1, row, 6,
                f"社 内 共 有　【{cat}】",
                bold=True, h="center", size=13,
                fill_hex=SHARE_COL, color=_C["navy_txt"])
    row += 1

    # 基本情報
    for pairs, height in [
        ([("件名",     rec.get("title","")),
          ("発生日時", rec.get("incident_dt",""))], 14),
        ([("顧客名",   rec.get("customer","")),
          ("製品名",   rec.get("product_name",""))], 14),
        ([("発生場所", rec.get("location","")),
          ("作成日",   rec.get("created_at","")[:10] if rec.get("created_at") else "")], 14),
    ]:
        ws.row_dimensions[row].height = height
        col = 1
        for label, val in pairs:
            _cell(ws, row, col,   label, bold=True, fill_hex=_C["light"],
                  h="center", size=8)
            ws.merge_cells(start_row=row, start_column=col+1,
                           end_row=row,   end_column=col+2)
            c = ws.cell(row=row, column=col+1, value=val)
            c.font = _font(size=9); c.alignment = _align()
            c.border = _border(_THIN, _THIN, _THIN, _THIN)
            col += 3
        row += 1

    row += 1

    # 概要欄
    ws.row_dimensions[row].height = 14
    _merge_cell(ws, row, 1, row, 6, "■ 概要", bold=True,
                fill_hex=SHARE_COL, color=_C["navy_txt"], size=9)
    row += 1
    ws.row_dimensions[row].height = 80
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
    c = ws.cell(row=row, column=1, value=rec.get("summary",""))
    c.font = _font(size=9); c.alignment = _align(v="top", wrap=True)
    c.border = _border(_THIN, _THIN, _THIN, _THIN)
    row += 2

    # 確認欄（18マス上段苗字・下段チェック記入欄）
    ws.row_dimensions[row].height = 16
    _merge_cell(ws, row, 1, row, 6,
                "※内容を確認。理解した人は名前の下に「チェック」と記載。",
                bold=True, size=9,
                fill_hex="FFEBEE", color=_C["red_txt"])
    row += 1

    # 18名グリッド（6列 × 3段）  上段=苗字ラベル / 下段=チェック記入欄
    GRID_COLS = 6
    for batch_start in range(0, 18, GRID_COLS):
        # 上段: 苗字
        ws.row_dimensions[row].height = 16
        for ci in range(GRID_COLS):
            idx  = batch_start + ci
            name = members[idx]["last_name"] if idx < len(members) else ""
            _cell(ws, row, ci+1, name, bold=True, h="center",
                  fill_hex=_C["light"], size=9)
        row += 1
        # 下段: 「チェック」プレースホルダー付き空欄
        ws.row_dimensions[row].height = 20
        for ci in range(GRID_COLS):
            idx  = batch_start + ci
            placeholder = "チェック" if idx < len(members) else ""
            _cell(ws, row, ci+1, placeholder, fill_hex=_C["white"],
                  h="center", size=8, color="BBBBBB")
        row += 1

    return _wb_to_bytes(wb)


# ============================================================
#  社内共有 PDF（A4縦・写真対応）
# ============================================================
def generate_shared_pdf(rec: dict, members: list,
                         company: str = "株式会社丸実屋") -> bytes:
    """社内共有情報 PDF。写真2〜4枚・確認欄18マス付き。"""
    import io as _io
    from reportlab.platypus import (
        SimpleDocTemplate, Spacer, HRFlowable,
        Table, TableStyle, Image, Paragraph
    )
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rc
    from reportlab.lib.styles import ParagraphStyle

    buf  = _io.BytesIO()
    font = _register_jp_font()
    doc  = SimpleDocTemplate(
        buf, pagesize=A4, title="社内共有",
        topMargin=12*mm, bottomMargin=12*mm,
        leftMargin=15*mm, rightMargin=15*mm,
    )
    story = []
    NAVY_C = rc.HexColor("#37474F")
    W_FULL = 150*mm

    cat = rec.get("category", "共有事項")

    # ① タイトル
    story.append(_paragraph(f"社 内 共 有　【{cat}】",
                              font, 13, center=True, bold=True))
    story.append(Spacer(1, 1*mm))
    story.append(HRFlowable(width="100%", thickness=2, color=NAVY_C))
    story.append(Spacer(1, 2*mm))

    # ② 基本情報テーブル
    ps = ParagraphStyle("inf", fontName=font, fontSize=8.5, leading=11)
    def _p(t): return Paragraph(str(t or ""), ps)

    info_data = [
        ["件名",     _p(rec.get("title","")),
         "発生日時", _p(rec.get("incident_dt",""))],
        ["顧客名",   _p(rec.get("customer","")),
         "製品名",   _p(rec.get("product_name",""))],
        ["発生場所", _p(rec.get("location","")),
         "作成日",   _p((rec.get("created_at","") or "")[:10])],
    ]
    info_t = Table(info_data, colWidths=[16*mm, 52*mm, 16*mm, 52*mm])
    info_t.setStyle(TableStyle([
        ("FONTNAME",     (0,0), (-1,-1), font),
        ("FONTSIZE",     (0,0), (-1,-1), 8),
        ("BACKGROUND",   (0,0), (0,-1),  rc.HexColor("#eceff1")),
        ("BACKGROUND",   (2,0), (2,-1),  rc.HexColor("#eceff1")),
        ("TEXTCOLOR",    (0,0), (0,-1),  rc.HexColor("#37474F")),
        ("TEXTCOLOR",    (2,0), (2,-1),  rc.HexColor("#37474F")),
        ("GRID",         (0,0), (-1,-1), 0.4, rc.HexColor("#9e9e9e")),
        ("VALIGN",       (0,0), (-1,-1), "MIDDLE"),
        ("ALIGN",        (0,0), (0,-1),  "CENTER"),
        ("ALIGN",        (2,0), (2,-1),  "CENTER"),
        ("TOPPADDING",   (0,0), (-1,-1), 3),
        ("BOTTOMPADDING",(0,0), (-1,-1), 3),
        ("LEFTPADDING",  (0,0), (-1,-1), 4),
    ]))
    story.append(info_t)
    story.append(Spacer(1, 4*mm))

    # ③ 概要＋写真
    story.append(_paragraph("■ 概要", font, 9, bold=True, color="#37474F"))
    story.append(Spacer(1, 1*mm))

    # 概要テキスト
    summary_raw = rec.get("summary", "") or ""
    summ_ps = ParagraphStyle("sum", fontName=font, fontSize=8,
                               leading=11, spaceAfter=2)
    story.append(Paragraph(summary_raw.replace("\n","<br/>"), summ_ps))
    story.append(Spacer(1, 2*mm))

    # 写真（2列 × 最大2行 = 最大4枚）
    photos = []
    for key in ("photo1","photo2","photo3","photo4"):
        blob = rec.get(key)
        if blob:
            photos.append(blob)

    if photos:
        story.append(Spacer(1, 1*mm))
        ph_w = 65*mm
        ph_h = 48*mm
        # 2列グリッド
        photo_pairs = [photos[i:i+2] for i in range(0, len(photos), 2)]
        for pair in photo_pairs:
            row_imgs = []
            for blob in pair:
                try:
                    img_buf = io.BytesIO(blob)
                    img = Image(img_buf, width=ph_w, height=ph_h)
                    img.hAlign = "CENTER"
                    row_imgs.append(img)
                except Exception:
                    row_imgs.append(_paragraph("（写真読み込みエラー）", font, 8))
            while len(row_imgs) < 2:
                row_imgs.append("")
            ph_t = Table([row_imgs], colWidths=[75*mm, 75*mm])
            ph_t.setStyle(TableStyle([
                ("ALIGN",  (0,0), (-1,-1), "CENTER"),
                ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
                ("GRID",   (0,0), (-1,-1), 0.3, rc.HexColor("#e0e0e0")),
                ("TOPPADDING",    (0,0), (-1,-1), 2),
                ("BOTTOMPADDING", (0,0), (-1,-1), 2),
            ]))
            story.append(ph_t)
            story.append(Spacer(1, 2*mm))

    story.append(Spacer(1, 3*mm))

    # ④ 確認欄（赤文字注意書き）
    notice_ps = ParagraphStyle("notice", fontName=font, fontSize=8,
                                 leading=11, textColor=rc.HexColor("#c62828"))
    story.append(Paragraph(
        "※内容を確認。理解した人は名前の下に ✓ をいれる。",
        notice_ps
    ))
    story.append(Spacer(1, 2*mm))

    # 確認マス（18マス = 6列 × 3行、上段苗字・下段空欄）
    COLS = 6
    ROWS = 3
    total = COLS * ROWS  # 18

    header_row_data = []
    check_row_data  = []
    for idx in range(COLS):
        name = members[idx]["last_name"] if idx < len(members) else ""
        header_row_data.append(name)
        check_row_data.append("")

    grid_rows = []
    for batch in range(ROWS):
        names_row = []
        check_row = []
        for ci in range(COLS):
            idx = batch * COLS + ci
            name = members[idx]["last_name"] if idx < len(members) else ""
            names_row.append(name)
            check_row.append("")
        grid_rows.append(names_row)
        grid_rows.append(check_row)

    cw_each = W_FULL / COLS
    grid_t = Table(grid_rows, colWidths=[cw_each]*COLS)
    grid_s = [
        ("FONTNAME",      (0,0), (-1,-1), font),
        ("FONTSIZE",      (0,0), (-1,-1), 8),
        ("ALIGN",         (0,0), (-1,-1), "CENTER"),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("GRID",          (0,0), (-1,-1), 0.6, rc.HexColor("#616161")),
        ("TOPPADDING",    (0,0), (-1,-1), 3),
        ("BOTTOMPADDING", (0,0), (-1,-1), 3),
    ]
    # 苗字行（偶数インデックス 0,2,4）にLIGHT背景
    for bi in range(ROWS):
        name_row_idx = bi * 2
        chk_row_idx  = bi * 2 + 1
        grid_s.append(("BACKGROUND", (0,name_row_idx), (-1,name_row_idx),
                         rc.HexColor("#eceff1")))
        grid_s.append(("BOTTOMPADDING", (0,chk_row_idx), (-1,chk_row_idx), 10))
    grid_t.setStyle(TableStyle(grid_s))
    story.append(grid_t)

    # フッター
    story.append(Spacer(1, 3*mm))
    story.append(HRFlowable(width="100%", thickness=0.5,
                              color=rc.HexColor("#bdbdbd")))
    story.append(Spacer(1, 1*mm))
    story.append(_paragraph(
        f"発行者: {company}　　生成日時: {datetime.now().strftime('%Y/%m/%d %H:%M')}",
        font, 6.5, color="#9e9e9e"
    ))

    doc.build(story)
    return buf.getvalue()


# ============================================================
#  殺菌工程管理記録 — Excel 出力
# ============================================================
def sterilization_to_excel(
    summary_rows: list,
    meta: dict,
    company: str = "株式会社丸実屋",
) -> bytes:
    """殺菌工程管理記録 Excel
    承認欄（行1=ラベル、行2=氏名のみ・押印スペースなし）
      F1=確認者ラベル, G1=作成者ラベル
      F2=確認者名(確認後自動入力), G2=作成者名(自動入力)
    """
    from openpyxl.styles import Border, Side, Alignment

    STRL_HDR = "2E7D32"
    STRL_LT  = "E8F5E9"
    FAIL_BG  = "FFEBEE"
    FAIL_TXT = "C62828"
    result   = meta.get("result", "適合")
    is_fail  = result != "適合"
    author   = meta.get("author", "")
    reviewer = meta.get("reviewer", "")

    wb = _new_wb()
    ws = _new_ws(wb, "殺菌工程管理記録")

    # A=時刻, B=温度1, C=温度2, D=温度3, E=判定, F=確認者欄, G=作成者欄
    _set_col_widths(ws, [12, 18, 16, 16, 10, 20, 20])
    NC = 5

    med_s  = Side(style="medium", color="7986CB")
    thin_s = Side(style="thin",   color="7986CB")
    bdr_top    = Border(left=med_s, right=med_s, top=med_s,    bottom=thin_s)
    bdr_bottom = Border(left=med_s, right=med_s, top=thin_s,   bottom=med_s)

    r = 1
    # ── R1: タイトル(A―E) + 確認者ラベル(F) + 作成者ラベル(G) ──
    ws.row_dimensions[r].height = 18
    _merge_cell(ws, r, 1, r, NC, "殺 菌 工 程 管 理 記 録",
                bold=True, h="center", size=14,
                fill_hex=STRL_HDR, color=_C["navy_txt"])
    _cell(ws, r, 6, "確認者", bold=True, size=8, fill_hex=STRL_LT, h="center")
    _cell(ws, r, 7, "作成者", bold=True, size=8, fill_hex=STRL_LT, h="center")
    ws.cell(row=r, column=6).border = bdr_top
    ws.cell(row=r, column=7).border = bdr_top
    r += 1

    # ── R2: 氏名行(確認者=確認後自動入力, 作成者=自動入力) ──
    ws.row_dimensions[r].height = 22
    _cell(ws, r, 6, reviewer, size=10, h="center")
    _cell(ws, r, 7, author,   size=10, h="center")
    ws.cell(row=r, column=6).border = bdr_bottom
    ws.cell(row=r, column=7).border = bdr_bottom
    r += 1

    # ── 空行 ──
    ws.row_dimensions[r].height = 5
    r += 1

    # ── 発行者・製造日 ──
    ws.row_dimensions[r].height = 16
    _cell(ws, r, 1, "発行者",  bold=True, size=8, fill_hex=STRL_LT, h="center")
    _merge_cell(ws, r, 2, r, 3, company, size=9)
    _cell(ws, r, 4, "製造日",  bold=True, size=8, fill_hex=STRL_LT, h="center")
    _cell(ws, r, 5, meta.get("mfg_date", ""), size=9, h="center")
    r += 1

    # ── 判定対象・合格基準 ──
    ws.row_dimensions[r].height = 16
    _cell(ws, r, 1, "判定対象", bold=True, size=8, fill_hex=STRL_LT, h="center")
    _merge_cell(ws, r, 2, r, 3,
                f"{meta.get('start','')} 〜 {meta.get('end','')}", size=9)
    _cell(ws, r, 4, "合格基準", bold=True, size=8, fill_hex=STRL_LT, h="center")
    _cell(ws, r, 5, "80℃以上", size=9, h="center")
    r += 1

    ws.row_dimensions[r].height = 5
    r += 1

    # ── 判定結果（大きく） ──
    ws.row_dimensions[r].height = 30
    jdg_bg  = FAIL_BG if is_fail else "E8F5E9"
    jdg_txt = FAIL_TXT if is_fail else "1B5E20"
    _merge_cell(ws, r, 1, r, NC, f"判定結果：{result}",
                bold=True, size=16, h="center", fill_hex=jdg_bg, color=jdg_txt)
    r += 1

    # ── 統計サマリー（高さ=18） ──
    ws.row_dimensions[r].height = 18
    stats_txt = (
        f"温度1(殺菌槽)  最低: {meta.get('min_temp1', '─')} ℃  "
        f"最高: {meta.get('max_temp1', '─')} ℃  "
        f"平均: {meta.get('avg_temp1', '─')} ℃"
    )
    _merge_cell(ws, r, 1, r, NC, stats_txt, size=9, fill_hex=STRL_LT)
    ws.cell(row=r, column=1).alignment = Alignment(horizontal="left", vertical="center")
    r += 1

    ws.row_dimensions[r].height = 5
    r += 1

    # ── セクションヘッダー ──
    ws.row_dimensions[r].height = 14
    _merge_cell(ws, r, 1, r, NC,
                "■ 時間別温度記録（1時間ごとの代表値）",
                bold=True, size=9, fill_hex=STRL_HDR, color=_C["navy_txt"])
    r += 1

    # ── 列ヘッダー（wrap=True、高さ=30） ──
    ws.row_dimensions[r].height = 30
    for ci, htxt in enumerate(["時刻", "温度1(殺菌槽)℃", "温度2℃", "温度3℃", "判定"], 1):
        _cell(ws, r, ci, htxt, bold=True, size=8, fill_hex=STRL_LT, h="center")
        ws.cell(row=r, column=ci).alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True)
    r += 1

    # ── データ行 ──
    for ri, row_data in enumerate(summary_rows):
        ws.row_dimensions[r].height = 15
        t1    = row_data.get("temp1")
        below = t1 is not None and t1 < 80.0
        bg    = FAIL_BG if below else (_C["gray"] if ri % 2 == 1 else _C["white"])
        fc    = FAIL_TXT if below else "000000"
        _cell(ws, r, 1, row_data.get("time", ""), size=9, fill_hex=bg, h="center")
        for ci, key in enumerate(["temp1","temp2","temp3"], 2):
            v = row_data.get(key)
            s = f"{v:.1f}" if v is not None else "―"
            _cell(ws, r, ci, s, size=9, fill_hex=bg, h="center",
                  color=fc if ci == 2 else "000000")
        _cell(ws, r, 5, "不合格" if below else "合格",
              bold=below, size=9, fill_hex=bg, h="center",
              color=FAIL_TXT if below else "2e7d32")
        r += 1

    ws.row_dimensions[r].height = 5
    r += 1
    _merge_cell(ws, r, 1, r, NC,
                f"発行者: {company}  確認者: {reviewer or '未確認'}  作成者: {author}  "
                f"生成日時: {datetime.now().strftime('%Y/%m/%d %H:%M')}",
                size=7, color="9e9e9e")

    # シート2: 全データ
    ws2 = _new_ws(wb, "全データ")
    _set_col_widths(ws2, [18, 14, 14, 14, 8])
    r2 = _title_row(ws2, 1, "殺菌工程 全温度データ", 5, STRL_HDR)
    r2 = _header_row(ws2, r2,
                     ["時刻","温度1(殺菌槽)℃","温度2℃","温度3℃","判定"],
                     color_hex=STRL_HDR)
    for row_data in summary_rows:
        t1   = row_data.get("temp1")
        blow = t1 is not None and t1 < 80.0
        r2   = _data_row(ws2, r2, [
            row_data.get("time",""),
            f"{t1:.1f}" if t1 is not None else "",
            f"{row_data['temp2']:.1f}" if row_data.get("temp2") is not None else "",
            f"{row_data['temp3']:.1f}" if row_data.get("temp3") is not None else "",
            "不合格" if blow else "合格",
        ], is_dev=blow, dev_col=5)

    return _wb_to_bytes(wb)



def sterilization_to_pdf(
    summary_rows: list,
    meta: dict,
    company: str = "株式会社丸実屋",
) -> bytes:
    """殺菌工程管理記録 PDF（A4縦）"""
    from reportlab.platypus import SimpleDocTemplate, Spacer, HRFlowable, Table, TableStyle, Paragraph
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rc
    from reportlab.lib.styles import ParagraphStyle
    import io as _io

    font    = _register_jp_font()
    W       = 180 * mm
    NAVY    = rc.HexColor("#2e7d32")
    LIGHT   = rc.HexColor("#e8f5e9")
    RED_BG  = rc.HexColor("#ffebee")
    RED_TXT = rc.HexColor("#c62828")
    result  = meta.get("result", "適合")
    is_fail = result != "適合"

    story = []

    # ── 承認欄スタイル ──────────────────────────────────
    lbl_ps  = ParagraphStyle("stlbl", fontName=font, fontSize=5.8,
                              leading=7, alignment=1, textColor=NAVY)
    name_ps = ParagraphStyle("stnam", fontName=font, fontSize=8,
                              leading=9, alignment=1)

    sign_tbl = _make_sign_table(font, meta.get("author",""), meta.get("reviewer",""))

    title_tbl = Table(
        [[_paragraph("殺 菌 工 程 管 理 記 録", font, 15, center=True, bold=True),
          sign_tbl]],
        colWidths=[130*mm, 50*mm],
    )
    title_tbl.setStyle(TableStyle([
        ("VALIGN",       (0,0), (-1,-1), "MIDDLE"),
        ("ALIGN",        (1,0), (1,0),   "RIGHT"),
        ("LEFTPADDING",  (0,0), (-1,-1), 0),
        ("RIGHTPADDING", (0,0), (-1,-1), 0),
        ("TOPPADDING",   (0,0), (-1,-1), 0),
        ("BOTTOMPADDING",(0,0), (-1,-1), 0),
    ]))
    story.append(title_tbl)
    story.append(Spacer(1, 2*mm))
    story.append(HRFlowable(width="100%", thickness=2, color=NAVY))
    story.append(Spacer(1, 2*mm))

    # ── 基本情報 ────────────────────────────────────────
    info = Table(
        [["発行者", company, "製造日", meta.get("mfg_date","")],
         ["判定対象",
          f"{meta.get('start','')} 〜 {meta.get('end','')}",
          "合格基準", "80℃以上（温度1）"]],
        colWidths=[16*mm, 82*mm, 18*mm, 64*mm],
    )
    info.setStyle(TableStyle([
        ("FONTNAME",     (0,0), (-1,-1), font),
        ("FONTSIZE",     (0,0), (-1,-1), 9),
        ("BACKGROUND",   (0,0), (0,-1),  LIGHT),
        ("BACKGROUND",   (2,0), (2,-1),  LIGHT),
        ("GRID",         (0,0), (-1,-1), 0.5, rc.HexColor("#9e9e9e")),
        ("VALIGN",       (0,0), (-1,-1), "MIDDLE"),
        ("ALIGN",        (0,0), (0,-1),  "CENTER"),
        ("ALIGN",        (2,0), (2,-1),  "CENTER"),
        ("TOPPADDING",   (0,0), (-1,-1), 4),
        ("BOTTOMPADDING",(0,0), (-1,-1), 4),
        ("LEFTPADDING",  (0,0), (-1,-1), 5),
    ]))
    story.append(info)
    story.append(Spacer(1, 3*mm))

    # ── 判定結果（大きく）──────────────────────────────
    jdg_color = "#c62828" if is_fail else "#1b5e20"
    jdg_bg    = "#ffebee" if is_fail else "#e8f5e9"
    jdg_tbl = Table(
        [[_paragraph(f"判定結果：{result}", font, 18, center=True, bold=True,
                     color=jdg_color)]],
        colWidths=[W],
    )
    jdg_tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0,0), (0,0), rc.HexColor(jdg_bg)),
        ("GRID",          (0,0), (0,0), 1.0, rc.HexColor(jdg_color)),
        ("TOPPADDING",    (0,0), (0,0), 6),
        ("BOTTOMPADDING", (0,0), (0,0), 6),
    ]))
    story.append(jdg_tbl)
    story.append(Spacer(1, 2*mm))

    # 統計行
    stats = (
        f"温度1（殺菌槽）　最低: {meta.get('min_temp1','─')} ℃　"
        f"最高: {meta.get('max_temp1','─')} ℃　"
        f"平均: {meta.get('avg_temp1','─')} ℃"
    )
    story.append(_paragraph(stats, font, 9, color="#1b5e20"))
    story.append(Spacer(1, 3*mm))

    # ── 1時間ごとテーブル ────────────────────────────────
    story.append(_paragraph("■ 時間別温度記録（1時間ごとの代表値）",
                              font, 10, bold=True, color="#1b5e20"))
    story.append(Spacer(1, 1.5*mm))

    tbl_data = [["時刻", "温度1(殺菌槽)℃", "温度2 ℃", "温度3 ℃", "判定"]]
    for rd in summary_rows:
        t1   = rd.get("temp1")
        blow = t1 is not None and t1 < 80.0
        tbl_data.append([
            rd.get("time",""),
            f"{t1:.1f}" if t1 is not None else "─",
            f"{rd['temp2']:.1f}" if rd.get("temp2") is not None else "─",
            f"{rd['temp3']:.1f}" if rd.get("temp3") is not None else "─",
            "✗ 不合格" if blow else "合格",
        ])

    htbl = Table(tbl_data, colWidths=[22*mm, 40*mm, 40*mm, 40*mm, 18*mm], repeatRows=1)
    hts  = [
        ("FONTNAME",      (0,0), (-1,-1), font),
        ("FONTSIZE",      (0,0), (-1,-1), 9),
        ("BACKGROUND",    (0,0), (-1,0),  NAVY),
        ("TEXTCOLOR",     (0,0), (-1,0),  rc.white),
        ("ALIGN",         (0,0), (-1,-1), "CENTER"),
        ("GRID",          (0,0), (-1,-1), 0.4, rc.HexColor("#bdbdbd")),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("TOPPADDING",    (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
        ("MINROWHEIGHT",  (0,1), (-1,-1), 7*mm),
    ]
    for i, rd in enumerate(summary_rows, 1):
        t1   = rd.get("temp1")
        blow = t1 is not None and t1 < 80.0
        bg   = RED_BG if blow else (rc.white if i%2==1 else rc.HexColor("#f5f5f5"))
        hts.append(("BACKGROUND", (0,i), (-1,i), bg))
        if blow:
            hts += [("TEXTCOLOR", (1,i), (1,i), RED_TXT),
                    ("TEXTCOLOR", (4,i), (4,i), RED_TXT)]
    htbl.setStyle(TableStyle(hts))
    story.append(htbl)
    story.append(Spacer(1, 4*mm))

    # フッター
    story.append(HRFlowable(width="100%", thickness=0.6, color=rc.HexColor("#bdbdbd")))
    story.append(Spacer(1, 1.5*mm))
    story.append(_paragraph(
        f"発行者: {company}　　生成日時: {datetime.now().strftime('%Y/%m/%d %H:%M')}",
        font, 7.5, color="#9e9e9e"
    ))

    buf = _io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title="殺菌工程管理記録",
                             topMargin=12*mm, bottomMargin=12*mm,
                             leftMargin=15*mm, rightMargin=15*mm)
    doc.build(story)
    return buf.getvalue()


# ============================================================
#  発注管理 — PDF / Excel 出力
# ============================================================

def generate_po_pdf(po: dict, company_name: str = "株式会社丸実屋",
                    company_address: str = "",
                    company_tel: str = "",
                    company_fax: str = "",
                    company_email: str = "") -> bytes:
    """
    社外向け発注書 PDF を生成して bytes で返す。
    po dict keys:
      po_number, order_date, supplier, category, delivery_date,
      payment_terms, person_in_charge, note, subtotal, tax_rate, total,
      items: [{item_name, description, unit_price, quantity, unit, subtotal}]
    """
    from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle,
                                    Paragraph, Spacer, HRFlowable)
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib import colors as rc
    from reportlab.lib.styles import ParagraphStyle
    import io as _io

    font   = _register_jp_font()
    buf    = _io.BytesIO()
    W, H   = A4
    margin = 18 * mm

    doc = SimpleDocTemplate(buf, pagesize=A4,
                            leftMargin=margin, rightMargin=margin,
                            topMargin=14*mm, bottomMargin=14*mm)

    NAVY   = rc.HexColor("#1a3a6e")
    LIGHT  = rc.HexColor("#eef2fa")
    BORDER = rc.HexColor("#9ea8c0")
    story  = []

    def _ps(size=9, bold=False, align=0, color=None):
        from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
        al = [TA_LEFT, TA_CENTER, TA_RIGHT][align]
        tc = color or rc.black
        return ParagraphStyle("_", fontName=font, fontSize=size,
                               leading=size*1.4, alignment=al, textColor=tc)

    def _p(txt, size=9, bold=False, align=0, color=None):
        return Paragraph(str(txt), _ps(size, bold, align, color))

    pw = W - 2 * margin  # 有効幅

    # ── ヘッダー：会社名 + タイトル ─────────────────────────
    hdr = Table(
        [[_p(company_name, size=11, bold=True, color=NAVY),
          _p("発　注　書", size=20, bold=True, align=2, color=NAVY)]],
        colWidths=[pw * 0.55, pw * 0.45],
    )
    hdr.setStyle(TableStyle([
        ("VALIGN",        (0,0), (-1,-1), "BOTTOM"),
        ("LEFTPADDING",   (0,0), (-1,-1), 0),
        ("RIGHTPADDING",  (0,0), (-1,-1), 0),
        ("BOTTOMPADDING", (0,0), (-1,-1), 3),
    ]))
    story.append(hdr)
    # 住所・連絡先を複数行で表示
    if company_address:
        story.append(_p(company_address, size=8, color=rc.HexColor("#444444")))
    tel_fax = "  ".join(filter(None, [
        f"TEL: {company_tel}" if company_tel else "",
        f"FAX: {company_fax}" if company_fax else "",
    ]))
    if tel_fax:
        story.append(_p(tel_fax, size=8, color=rc.HexColor("#444444")))
    if company_email:
        story.append(_p(f"E-mail: {company_email}", size=8, color=rc.HexColor("#444444")))
    story.append(Spacer(1, 1*mm))
    story.append(HRFlowable(width="100%", thickness=2, color=NAVY, spaceAfter=4*mm))

    # ── 基本情報テーブル ─────────────────────────────────────
    items = po.get("items", [])
    tax_r = float(po.get("tax_rate", 0.10))
    tax_r_pct = int(tax_r * 100)

    def info_row(label, val):
        return [_p(label, size=8, bold=True, color=NAVY),
                _p(str(val), size=9)]

    info_data = [
        info_row("発注番号",     po.get("po_number", "")),
        info_row("発注日",       po.get("order_date", "")),
        info_row("宛先（取引先）", po.get("supplier", "")),
        info_row("納期希望",     po.get("delivery_date", "") or "要相談"),
        info_row("担当者",       po.get("person_in_charge", "")),
        info_row("カテゴリ",     po.get("category", "")),
    ]
    info_tbl = Table(info_data, colWidths=[pw * 0.22, pw * 0.78])
    info_tbl.setStyle(TableStyle([
        ("FONTNAME",      (0,0), (-1,-1), font),
        ("BACKGROUND",    (0,0), (0,-1),  LIGHT),
        ("GRID",          (0,0), (-1,-1), 0.4, BORDER),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("TOPPADDING",    (0,0), (-1,-1), 3),
        ("BOTTOMPADDING", (0,0), (-1,-1), 3),
        ("LEFTPADDING",   (0,0), (-1,-1), 6),
    ]))
    story.append(info_tbl)
    story.append(Spacer(1, 5*mm))

    # ── 明細テーブル ─────────────────────────────────────────
    story.append(_p("■ 発注明細", size=9, bold=True, color=NAVY))
    story.append(Spacer(1, 1.5*mm))

    hdrs = ["品名", "内容・仕様", "単位", "数量", "単価（円）", "小計（円）"]
    col_ws = [pw*0.22, pw*0.28, pw*0.08, pw*0.09, pw*0.16, pw*0.17]
    rows_data = [[_p(h, size=8, bold=True, align=1, color=NAVY) for h in hdrs]]
    for it in items:
        up  = float(it.get("unit_price", 0))
        qty = float(it.get("quantity", 1))
        sub = up * qty
        rows_data.append([
            _p(it.get("item_name", ""), size=9),
            _p(it.get("description", ""), size=8),
            _p(it.get("unit", "個"), size=9, align=1),
            _p(f"{qty:g}", size=9, align=2),
            _p(f"{up:,.0f}", size=9, align=2),
            _p(f"{sub:,.0f}", size=9, align=2),
        ])
    # 小計・消費税・合計
    rows_data.append(["", "", "", "", _p("小計", size=9, bold=True, align=2),
                       _p(f"{po.get('subtotal', 0):,.0f}", size=9, align=2)])
    rows_data.append(["", "", "", "", _p(f"消費税（{tax_r_pct}%）", size=9, align=2),
                       _p(f"{round(float(po.get('subtotal',0))*tax_r):,.0f}", size=9, align=2)])

    total_row = ["", "", "", "", _p("合計金額", size=10, bold=True, align=2, color=NAVY),
                  _p(f"¥{po.get('total', 0):,.0f}", size=10, bold=True, align=2, color=NAVY)]
    rows_data.append(total_row)

    item_tbl = Table(rows_data, colWidths=col_ws, repeatRows=1)
    n_items = len(items)
    style_cmds = [
        ("FONTNAME",      (0,0), (-1,-1), font),
        ("BACKGROUND",    (0,0), (-1,0),  NAVY),
        ("TEXTCOLOR",     (0,0), (-1,0),  rc.white),
        ("GRID",          (0,0), (-1, n_items), 0.4, BORDER),
        ("LINEBELOW",     (0,-1), (-1,-1), 1.2, NAVY),
        ("LINEBELOW",     (0,-2), (-1,-2), 0.4, BORDER),
        ("TOPPADDING",    (0,0), (-1,-1), 3),
        ("BOTTOMPADDING", (0,0), (-1,-1), 3),
        ("LEFTPADDING",   (0,0), (-1,-1), 4),
        ("ROWBACKGROUNDS",(0,1), (-1, n_items), [rc.white, rc.HexColor("#f5f7fc")]),
        ("BACKGROUND",    (4, n_items+1), (-1, n_items+2), LIGHT),
        ("BACKGROUND",    (4, n_items+3), (-1, n_items+3), rc.HexColor("#d9e4f5")),
    ]
    item_tbl.setStyle(TableStyle(style_cmds))
    story.append(item_tbl)
    story.append(Spacer(1, 4*mm))

    # ── 備考欄 ───────────────────────────────────────────────
    note = po.get("note", "")
    if note:
        story.append(_p("■ 備考", size=9, bold=True, color=NAVY))
        note_tbl = Table([[_p(note, size=9)]], colWidths=[pw])
        note_tbl.setStyle(TableStyle([
            ("GRID",    (0,0), (-1,-1), 0.4, BORDER),
            ("PADDING", (0,0), (-1,-1), 5),
        ]))
        story.append(note_tbl)
        story.append(Spacer(1, 3*mm))

    # ── フッター ─────────────────────────────────────────────
    story.append(HRFlowable(width="100%", thickness=0.5, color=BORDER))
    story.append(Spacer(1, 1*mm))
    story.append(_p(
        f"{company_name}　{company_address}　"
        f"{'TEL: ' + company_tel if company_tel else ''}　"
        f"{'FAX: ' + company_fax if company_fax else ''}　"
        f"{'E-mail: ' + company_email if company_email else ''}",
        size=7, color=rc.HexColor("#888888")
    ))

    doc.build(story)
    return buf.getvalue()


def generate_po_excel(po: dict, company_name: str = "株式会社丸実屋",
                      company_address: str = "",
                      company_tel: str = "",
                      company_fax: str = "",
                      company_email: str = "") -> bytes:
    """発注書 Excel 出力"""
    from openpyxl.styles import PatternFill, Border, Side, Alignment, Font
    from openpyxl.utils import get_column_letter

    PO_HDR  = "1a3a6e"
    PO_LT   = "eef2fa"
    PO_MID  = "d9e4f5"
    items   = po.get("items", [])
    tax_r   = float(po.get("tax_rate", 0.10))

    wb = _new_wb()
    ws = _new_ws(wb, "発注書")

    # 列幅: A=ラベル, B-E=値, F=品名, G=仕様, H=単位, I=数量, J=単価, K=小計
    col_widths = [14, 20, 14, 20, 10, 22, 28, 8, 8, 14, 14]
    for i, w in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    r = 1
    # ── タイトル ─────────────────────────────────────────────
    ws.row_dimensions[r].height = 28
    _merge_cell(ws, r, 1, r, 12, "発　注　書",
                bold=True, h="center", size=18,
                fill_hex=PO_HDR, color=_C["navy_txt"])
    r += 1
    ws.row_dimensions[r].height = 14
    _merge_cell(ws, r, 1, r, 12, company_name,
                size=9, h="center", fill_hex=PO_LT)
    r += 1
    if company_address:
        ws.row_dimensions[r].height = 12
        _merge_cell(ws, r, 1, r, 12, company_address, size=8, h="center")
        r += 1
    tel_fax = "  ".join(filter(None, [
        f"TEL: {company_tel}" if company_tel else "",
        f"FAX: {company_fax}" if company_fax else "",
    ]))
    if tel_fax:
        ws.row_dimensions[r].height = 12
        _merge_cell(ws, r, 1, r, 12, tel_fax, size=8, h="center")
        r += 1
    if company_email:
        ws.row_dimensions[r].height = 12
        _merge_cell(ws, r, 1, r, 12, f"E-mail: {company_email}", size=8, h="center")
        r += 1
    ws.row_dimensions[r].height = 4
    r += 1

    # ── 基本情報（左右2列） ──────────────────────────────────
    def _info(row, lbl1, val1, lbl2="", val2=""):
        ws.row_dimensions[row].height = 16
        _cell(ws, row, 1, lbl1, bold=True, size=8, fill_hex=PO_LT, h="center")
        _merge_cell(ws, row, 2, row, 4, val1, size=9)
        if lbl2:
            _cell(ws, row, 5, lbl2, bold=True, size=8, fill_hex=PO_LT, h="center")
            _merge_cell(ws, row, 6, row, 8, val2, size=9)

    _info(r, "発注番号", po.get("po_number",""),  "発注日",  po.get("order_date",""))
    r += 1
    _info(r, "取引先",   po.get("supplier",""),   "カテゴリ",po.get("category",""))
    r += 1
    _info(r, "納期希望", po.get("delivery_date","") or "要相談",
              "担当者",   po.get("person_in_charge",""))
    r += 1
    ws.row_dimensions[r].height = 4
    r += 1

    # ── 明細ヘッダー ─────────────────────────────────────────
    ws.row_dimensions[r].height = 18
    _merge_cell(ws, r, 1, r, 5, "品名",   bold=True, size=9, fill_hex=PO_HDR, color=_C["navy_txt"], h="center")
    _merge_cell(ws, r, 6, r, 8, "内容・仕様", bold=True, size=9, fill_hex=PO_HDR, color=_C["navy_txt"], h="center")
    _cell(ws, r,  9, "単位", bold=True, size=8, fill_hex=PO_HDR, color=_C["navy_txt"], h="center")
    _cell(ws, r, 10, "数量", bold=True, size=8, fill_hex=PO_HDR, color=_C["navy_txt"], h="center")
    _cell(ws, r, 11, "単価(円)", bold=True, size=8, fill_hex=PO_HDR, color=_C["navy_txt"], h="center")
    # 小計列追加
    ws.column_dimensions["L"].width = 14
    _cell(ws, r, 12, "小計(円)", bold=True, size=8, fill_hex=PO_HDR, color=_C["navy_txt"], h="center")
    r += 1

    # ── 明細行 ───────────────────────────────────────────────
    for idx, it in enumerate(items):
        bg = _C["white"] if idx % 2 == 0 else _C["gray"]
        ws.row_dimensions[r].height = 16
        up  = float(it.get("unit_price", 0))
        qty = float(it.get("quantity", 1))
        sub = up * qty
        _merge_cell(ws, r, 1, r, 5, it.get("item_name",""),  size=9, fill_hex=bg)
        _merge_cell(ws, r, 6, r, 8, it.get("description",""), size=8, fill_hex=bg)
        _cell(ws, r,  9, it.get("unit","個"), size=9, fill_hex=bg, h="center")
        _cell(ws, r, 10, f"{qty:g}", size=9, fill_hex=bg, h="right")
        _cell(ws, r, 11, f"{up:,.0f}", size=9, fill_hex=bg, h="right")
        _cell(ws, r, 12, f"{sub:,.0f}", size=9, fill_hex=bg, h="right")
        r += 1

    # 空行パディング（最低5行）
    pad = max(0, 5 - len(items))
    for _ in range(pad):
        ws.row_dimensions[r].height = 14
        _merge_cell(ws, r, 1, r, 12, "", fill_hex=_C["white"])
        r += 1

    # ── 合計エリア ───────────────────────────────────────────
    ws.row_dimensions[r].height = 5
    r += 1
    subtotal = float(po.get("subtotal", 0))
    tax_amt  = round(subtotal * tax_r)
    total    = float(po.get("total", 0))

    for lbl, val in [("小計", f"{subtotal:,.0f} 円"),
                      (f"消費税（{int(tax_r*100)}%）", f"{tax_amt:,.0f} 円")]:
        ws.row_dimensions[r].height = 16
        _merge_cell(ws, r, 8, r, 11, lbl, bold=True, size=9, fill_hex=PO_LT, h="right")
        _cell(ws, r, 12, val, size=9, h="right", fill_hex=PO_LT)
        r += 1

    ws.row_dimensions[r].height = 22
    _merge_cell(ws, r, 8, r, 11, "合計金額", bold=True, size=11,
                fill_hex=PO_MID, h="right")
    _cell(ws, r, 12, f"¥{total:,.0f}", bold=True, size=11,
          fill_hex=PO_MID, h="right")
    r += 1

    # ── 備考 ────────────────────────────────────────────────
    note = po.get("note","")
    if note:
        ws.row_dimensions[r].height = 5; r += 1
        _cell(ws, r, 1, "備考", bold=True, size=8, fill_hex=PO_LT, h="center")
        _merge_cell(ws, r, 2, r, 12, note, size=9); r += 1

    # ── フッター ─────────────────────────────────────────────
    ws.row_dimensions[r].height = 5; r += 1
    _merge_cell(ws, r, 1, r, 12,
                f"発行元: {company_name}  {company_address}  "
                f"{'TEL:'+company_tel+' ' if company_tel else ''}"
                f"{'FAX:'+company_fax+' ' if company_fax else ''}"
                f"{'E-mail:'+company_email+' ' if company_email else ''}"
                f"発行日時: {datetime.now().strftime('%Y/%m/%d %H:%M')}",
                size=7, color="9e9e9e")

    return _wb_to_bytes(wb)
