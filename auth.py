"""
auth.py  v3
───────────
変更点:
  ・password_hash カラムを使った bcrypt 照合に統一（ログイン問題を修正）
  ・セッションキーを定数で管理（typo バグ防止）
  ・ログアウト時にセッションを完全クリア
  ・パスワード変更 / ユーザー削除は database.py の関数を呼ぶだけ
"""

import streamlit as st
import logging

logger = logging.getLogger(__name__)

# ── セッションキー定数 ───────────────────────────────────
_K_LOGGED  = "qc_logged"
_K_UID     = "qc_uid"
_K_UNAME   = "qc_uname"        # username (ログインID)
_K_DNAME   = "qc_dname"        # display_name (表示名)
_K_ADMIN   = "qc_is_admin"     # True / False
_K_PAGE    = "page"


# ============================================================
#  ログイン画面
# ============================================================
def login_page() -> None:
    """未ログイン時に呼ぶ。フォーム送信後 st.rerun() で画面を切り替える。"""
    # ログイン画面のスタイル
    # ※ [data-testid="stSidebar"] に display:none を使わない
    #   → ログイン後もCSSが残留してサイドバーが消えるバグの原因になるため
    #   → width:0 + overflow:hidden でサイドバーを視覚的に隠す（残留しても安全）
    st.markdown("""
    <style>
        [data-testid="stSidebar"] {
            width: 0px !important;
            min-width: 0px !important;
            overflow: hidden !important;
            visibility: hidden !important;
        }
        #MainMenu, footer, header { visibility: hidden; }
        [data-testid="stAppViewContainer"] {
            background: linear-gradient(135deg,#e8f0fe 0%,#e8f5e9 100%);
        }
    </style>
    """, unsafe_allow_html=True)

    _, col, _ = st.columns([1, 1.1, 1])
    with col:
        st.markdown("""
        <div style="text-align:center;padding:48px 0 28px;">
            <div style="font-size:60px;line-height:1;">🏭</div>
            <h1 style="font-size:22px;font-weight:800;color:#111827;margin:14px 0 4px;">
                品質管理システム
            </h1>
            <p style="font-size:11px;color:#9ca3af;letter-spacing:.1em;margin:0;">
                FOOD QUALITY CONTROL PRO  v3.0
            </p>
        </div>
        """, unsafe_allow_html=True)

        # ── フォーム ──
        with st.form("login_form", clear_on_submit=False):
            username = st.text_input("👤 ユーザーID", placeholder="例: admin",
                                     key="lf_user")
            password = st.text_input("🔑 パスワード", type="password",
                                     placeholder="パスワードを入力",
                                     key="lf_pass")
            submit = st.form_submit_button("🔐  ログイン",
                                           width='stretch',
                                           type="primary")

        if submit:
            _do_login(username, password)

        st.markdown("""
        <div style="text-align:center;margin-top:18px;padding:12px 16px;
             background:rgba(255,255,255,.75);border-radius:10px;
             font-size:12px;color:#6b7280;line-height:2;">
            初期アカウント：<b>admin</b> / <b>admin1234</b>
        </div>
        """, unsafe_allow_html=True)


def _do_login(username: str, password: str) -> None:
    """ログイン処理本体"""
    if not username or not username.strip():
        st.error("ユーザーIDを入力してください")
        return
    if not password:
        st.error("パスワードを入力してください")
        return

    from database import get_user_by_username, bcrypt_verify, update_last_login

    user = get_user_by_username(username.strip())
    if user is None:
        st.error("❌ ユーザーIDまたはパスワードが違います")
        return

    if not bcrypt_verify(password, user["password_hash"]):
        st.error("❌ ユーザーIDまたはパスワードが違います")
        return

    # ── ログイン成功 ──
    st.session_state[_K_LOGGED] = True
    st.session_state[_K_UID]    = user["id"]
    st.session_state[_K_UNAME]  = user["username"]
    st.session_state[_K_DNAME]  = user["display_name"]
    st.session_state[_K_ADMIN]  = bool(user["is_admin"])
    if _K_PAGE not in st.session_state:
        st.session_state[_K_PAGE] = "dashboard"

    try:
        update_last_login(user["id"])
    except Exception:
        pass

    st.rerun()


# ============================================================
#  ガード関数（各ページの先頭で呼ぶ）
# ============================================================
def require_login() -> None:
    """未ログインならログイン画面を表示して処理を止める"""
    if not st.session_state.get(_K_LOGGED, False):
        login_page()
        st.stop()


def require_admin() -> None:
    """管理者権限がなければエラーを表示して止める"""
    if not st.session_state.get(_K_ADMIN, False):
        st.error("⛔ 管理者のみ使用できます")
        st.stop()


# ============================================================
#  セッション情報取得
# ============================================================
def is_admin() -> bool:
    return bool(st.session_state.get(_K_ADMIN, False))


def is_logged_in() -> bool:
    return bool(st.session_state.get(_K_LOGGED, False))


def current_uid() -> int:
    return st.session_state.get(_K_UID, 0)


def current_uname() -> str:
    return st.session_state.get(_K_UNAME, "")


def current_display_name() -> str:
    return st.session_state.get(_K_DNAME, "")


# ============================================================
#  ログアウト
# ============================================================
def logout() -> None:
    for k in [_K_LOGGED, _K_UID, _K_UNAME, _K_DNAME, _K_ADMIN, _K_PAGE]:
        st.session_state.pop(k, None)
    st.rerun()


# ============================================================
#  自分のパスワード変更
# ============================================================
def change_own_password(old_pw: str, new_pw: str) -> tuple[bool, str]:
    if not old_pw or not new_pw:
        return False, "パスワードを入力してください"
    if len(new_pw) < 4:
        return False, "新パスワードは 4 文字以上にしてください"

    from database import get_user_by_username, bcrypt_verify, update_user

    user = get_user_by_username(current_uname())
    if not user:
        return False, "ユーザー情報が取得できません"
    if not bcrypt_verify(old_pw, user["password_hash"]):
        return False, "現在のパスワードが違います"

    ok, msg = update_user(
        user["id"], user["display_name"],
        user["is_admin"], user.get("email", ""),
        new_password=new_pw
    )
    return ok, msg
