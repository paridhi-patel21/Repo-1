"""
Meridian Trust — Secure Banking Demo
=========================================================
BioAuthentic: a second authentication factor that checks not just WHAT
you type (the password) but HOW you type it (dwell/flight time rhythm),
using an IsolationForest anomaly detector per user.

Two "pages", switched via session state (no real routing needed):
  1. Landing / sign-in / open-account page
  2. Dashboard page shown after a successful, rhythm-verified login

Run with:  streamlit run app.py
"""
import hashlib

import bcrypt
import numpy as np
import streamlit as st
from sklearn.ensemble import IsolationForest

from database import user_exists, create_user, get_user, load_model, log_attempt
from feature_extraction import events_to_features
from keystroke_component import keystroke_input

SAMPLES_REQUIRED = 5  # typing repetitions collected during enrollment

st.set_page_config(page_title="Meridian Trust — Secure Banking", page_icon="🏦", layout="centered")

# ----------------------------------------------------------------------- #
# Shared branding: fonts + component styling, used on every page
# ----------------------------------------------------------------------- #
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Fraunces:wght@600;700&family=Inter:wght@400;500;600&family=IBM+Plex+Mono:wght@500&display=swap');

    html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

    .meridian-header {
        background: linear-gradient(135deg, #0B2545 0%, #13315C 100%);
        padding: 26px 32px;
        border-radius: 14px;
        margin-bottom: 22px;
        color: white;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
    }
    .meridian-header h1 {
        font-family: 'Fraunces', serif;
        font-weight: 700;
        font-size: 1.9rem;
        margin: 0;
        letter-spacing: 0.3px;
    }
    .meridian-header p {
        font-family: 'Inter', sans-serif;
        opacity: 0.78;
        margin: 8px 0 0 0;
        font-size: 0.9rem;
        max-width: 480px;
    }
    .meridian-navlinks {
        font-size: 0.85rem;
        opacity: 0.85;
        white-space: nowrap;
    }
    .meridian-score { font-family: 'IBM Plex Mono', monospace; }
    .meridian-balance { font-family: 'IBM Plex Mono', monospace; font-size: 1.6rem; color: #0B2545; }

    div.stButton > button {
        background-color: #0B2545;
        color: white;
        border-radius: 8px;
        border: none;
        font-weight: 600;
        padding: 0.5rem 1.3rem;
    }
    div.stButton > button:hover { background-color: #13315C; color: white; }
    </style>
    """,
    unsafe_allow_html=True,
)

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.logged_in_user = None
    st.session_state.last_score = None
if "login_attempt" not in st.session_state:
    st.session_state.login_attempt = 0


def fake_balance(username: str, label: str) -> float:
    """Deterministic fake balance so the same user always sees the same numbers."""
    h = int(hashlib.sha256(f"{username}:{label}".encode()).hexdigest(), 16)
    return 800 + (h % 4_200_000) / 100


# ======================================================================= #
# DASHBOARD — shown after a rhythm-verified login
# ======================================================================= #
def render_dashboard():
    username = st.session_state.logged_in_user

    top_left, top_right = st.columns([4, 1])
    with top_left:
        st.markdown(
            """
            <div class="meridian-header" style="margin-bottom:18px;">
                <div><h1>🏦 Meridian Trust</h1></div>
                <div class="meridian-navlinks">Accounts &nbsp;•&nbsp; Transfers &nbsp;•&nbsp; Cards &nbsp;•&nbsp; Support</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with top_right:
        st.write("")
        if st.button("Sign out", use_container_width=True):
            st.session_state.logged_in = False
            st.session_state.logged_in_user = None
            st.session_state.last_score = None
            st.session_state.login_attempt += 1
            st.session_state.login_username = ""
            st.rerun()

    st.markdown(f"### Good to see you, {username} 👋")
    if st.session_state.last_score is not None:
        st.caption(
            f'<span class="meridian-score">Verified by keystroke dynamics — rhythm match score {st.session_state.last_score:.3f}</span>',
            unsafe_allow_html=True,
        )

    checking = fake_balance(username, "checking")
    savings = fake_balance(username, "savings")

    c1, c2, c3 = st.columns(3)
    with c1:
        with st.container(border=True):
            st.caption("Checking •••• 4821")
            st.markdown(f'<div class="meridian-balance">${checking:,.2f}</div>', unsafe_allow_html=True)
    with c2:
        with st.container(border=True):
            st.caption("Savings •••• 7734")
            st.markdown(f'<div class="meridian-balance">${savings:,.2f}</div>', unsafe_allow_html=True)
    with c3:
        with st.container(border=True):
            st.caption("Security status")
            st.markdown('<div class="meridian-balance" style="font-size:1.2rem;">✅ Verified</div>', unsafe_allow_html=True)

    st.write("")
    st.markdown("#### Quick actions")
    actions = ["💸 Transfer money", "🧾 Pay a bill", "📄 Statements", "🔒 Lock card"]
    cols = st.columns(len(actions))
    for col, label in zip(cols, actions):
        with col:
            if st.button(label, use_container_width=True, key=f"action_{label}"):
                st.toast(f"{label} — this is a demo, no real action is taken.")


# ======================================================================= #
# AUTH PAGE — sign in / open an account (shown when logged out)
# ======================================================================= #
def render_auth():
    st.markdown(
        """
        <div class="meridian-header">
            <div>
                <h1>🏦 Meridian Trust</h1>
                <p>Your typing rhythm is part of your signature. Every sign-in is
                checked twice — once for what you know, once for how you type it.</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_signin, tab_register = st.tabs(["Sign in", "Open an account"])

    # --------------------------- SIGN IN --------------------------- #
    with tab_signin:
        with st.container(border=True):
            st.caption("Enter your username, then type your password the way you normally would.")
            username = st.text_input("Username", key="login_username")

            if username:
                payload = keystroke_input(
                    label="Password",
                    submit_label="Sign in",
                    key=f"login_capture_{st.session_state.login_attempt}",
                )

                if payload is not None:
                    typed = payload.get("value")
                    events = payload.get("events", [])
                    user_doc = get_user(username)

                    if user_doc is None:
                        st.error("We couldn't find that username.")
                        st.session_state.login_attempt += 1
                    else:
                        password_ok = bcrypt.checkpw(
                            typed.encode("utf-8"), user_doc["password_hash"].encode("utf-8")
                        )
                        if not password_ok:
                            log_attempt(username, "REJECTED_PASSWORD", 0.0, False)
                            st.error("Incorrect password.")
                            st.session_state.login_attempt += 1
                        else:
                            features, error = events_to_features(events, len(typed))
                            if error:
                                st.warning(error)
                                st.session_state.login_attempt += 1
                            else:
                                model = load_model(user_doc)
                                X = np.array(features).reshape(1, -1)
                                prediction = model.predict(X)[0]  # 1 = normal, -1 = anomaly
                                score = float(model.decision_function(X)[0])

                                if prediction == 1:
                                    log_attempt(username, "ACCEPTED", score, True)
                                    st.session_state.logged_in = True
                                    st.session_state.logged_in_user = username
                                    st.session_state.last_score = score
                                    st.session_state.login_attempt += 1
                                    st.rerun()  # "redirect" to the dashboard
                                else:
                                    log_attempt(username, "FLAGGED_ANOMALY", score, True)
                                    st.error(
                                        f"Password correct, but this doesn't match {username}'s "
                                        f"enrolled typing rhythm. Flagged as possible credential "
                                        f"theft — access denied."
                                    )
                                    st.caption(
                                        f'<span class="meridian-score">Rhythm match score: {score:.3f}</span>',
                                        unsafe_allow_html=True,
                                    )
                                    st.session_state.login_attempt += 1

    # ------------------------ OPEN ACCOUNT ------------------------ #
    with tab_register:
        with st.container(border=True):
            st.caption("Choose your credentials, then type your password a few times so Meridian Trust can learn your typing rhythm.")

            if "reg_started" not in st.session_state:
                st.session_state.reg_started = False
                st.session_state.reg_username = ""
                st.session_state.reg_password = ""
                st.session_state.reg_samples = []

            if not st.session_state.reg_started:
                username = st.text_input("Choose a username", key="reg_username_input")
                password = st.text_input("Choose a password", type="password", key="reg_password_input")
                if st.button("Continue") and username and password:
                    if user_exists(username):
                        st.error("That username is already registered.")
                    else:
                        st.session_state.reg_started = True
                        st.session_state.reg_username = username
                        st.session_state.reg_password = password
                        st.session_state.reg_samples = []
                        st.rerun()

            else:
                username = st.session_state.reg_username
                password = st.session_state.reg_password
                n_collected = len(st.session_state.reg_samples)

                st.write(f"**Typing rhythm enrollment — {n_collected}/{SAMPLES_REQUIRED}**")
                st.progress(n_collected / SAMPLES_REQUIRED)

                if n_collected < SAMPLES_REQUIRED:
                    payload = keystroke_input(
                        label=f"Retype your password ({n_collected + 1}/{SAMPLES_REQUIRED})",
                        submit_label="Submit",
                        key=f"reg_capture_{n_collected}",
                    )
                    if payload is not None:
                        typed = payload.get("value")
                        events = payload.get("events", [])
                        if typed != password:
                            st.warning("That didn't match your chosen password — please retype it.")
                        else:
                            features, error = events_to_features(events, len(password))
                            if error:
                                st.warning(error)
                            else:
                                st.session_state.reg_samples.append(features)
                                st.rerun()
                else:
                    st.success("Enough samples collected.")
                    if st.button("Finish opening account"):
                        X = np.array(st.session_state.reg_samples)
                        model = IsolationForest(n_estimators=200, contamination=0.15, random_state=42)
                        model.fit(X)

                        pw_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
                        create_user(username, pw_hash, model)

                        st.success(f"Account '{username}' created. Head to the Sign in tab to try it out.")
                        st.session_state.reg_started = False
                        st.session_state.reg_samples = []
                        st.session_state.reg_username = ""
                        st.session_state.reg_password = ""
                    if st.button("Start over"):
                        st.session_state.reg_started = False
                        st.session_state.reg_samples = []
                        st.rerun()


# ----------------------------------------------------------------------- #
# Router
# ----------------------------------------------------------------------- #
if st.session_state.logged_in:
    render_dashboard()
else:
    render_auth()