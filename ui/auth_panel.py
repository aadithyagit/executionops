"""Sidebar authentication and RBAC session widget for ExecutionOps."""

from __future__ import annotations

import streamlit as st

from src.auth import AuthenticatedUser, Role, ROLE_PERMISSIONS, authenticate_user, ensure_users_table
from src.database import DEFAULT_DB_PATH


def render_auth_sidebar() -> AuthenticatedUser:
    """Render demo-safe RBAC sign-in/role status in sidebar and return active user."""
    ensure_users_table(DEFAULT_DB_PATH)

    if "eo_user" not in st.session_state:
        # Default session to read-only Viewer so least-privilege applies before sign-in
        st.session_state["eo_user"] = AuthenticatedUser(
            username="guest-viewer",
            display_name="Guest Viewer",
            role=Role.VIEWER.value,
            permissions=ROLE_PERMISSIONS[Role.VIEWER.value],
        )

    user: AuthenticatedUser = st.session_state["eo_user"]

    with st.sidebar.expander(f"🔐 Session: {user.role.upper()}", expanded=False):
        st.caption(f"Signed in as **{user.display_name}** (`{user.username}`)")
        st.caption("Demo accounts (local only): `viewer` / `operator` / `approver`")
        uname = st.text_input("Username", key="eo_login_user", placeholder="approver")
        pwd = st.text_input("Password", type="password", key="eo_login_pass", placeholder="env-configured demo pass")
        c1, c2 = st.columns(2)
        if c1.button("Sign In", use_container_width=True):
            authed = authenticate_user(uname, pwd, db_path=DEFAULT_DB_PATH)
            if authed:
                st.session_state["eo_user"] = authed
                st.success(f"Authenticated as {authed.role}.")
                st.rerun()
            else:
                st.error("Invalid credentials.")
        if c2.button("Reset Viewer", use_container_width=True):
            st.session_state["eo_user"] = AuthenticatedUser(
                username="guest-viewer",
                display_name="Guest Viewer",
                role=Role.VIEWER.value,
                permissions=ROLE_PERMISSIONS[Role.VIEWER.value],
            )
            st.rerun()

    return st.session_state["eo_user"]
