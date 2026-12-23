import hmac
import html
import re
import time
import uuid
import streamlit as st
from sqlalchemy.exc import IntegrityError

from db import (
    MODULE_LABELS,
    Order,
    Project,
    fetch_public_catalog,
    fetch_unlocked_projects_for_order,
    get_session_factory,
)
from payments import (
    build_project_kit_zip,
    build_upi_qr_and_link,
    decode_data_uri,
    encode_uploaded_image,
    encode_uploaded_pdf,
    send_unlock_email_if_configured,
)

# Customize your store brand name & tagline here
STORE_NAME = "STEM Project Lab"
STORE_TAGLINE = "School-to-College Exhibition & Competition Blueprints"

# Admin security settings
ADMIN_TIMEOUT_SECONDS = 30 * 60  # Auto-logout after 30 minutes of inactivity
MAX_LOGIN_ATTEMPTS = 5           # Lock login after 5 failed attempts
LOCKOUT_SECONDS = 60             # Cooldown duration in seconds

GRADE_OPTIONS = [
    "School (Grades 6-8)",
    "High School (Grades 9-12)",
    "College / Diploma",
]

SUBJECT_OPTIONS = [
    "Robotics",
    "IoT & Smart Systems",
    "Mechanical & Physics",
    "AI & Computer Vision",
    "Renewable Energy",
    "Core Electronics",
    "Chemistry & Bio-STEM",
    "Aeromodelling & Drones",
]

DIFFICULTY_OPTIONS = ["Basic", "Intermediate", "Hard"]

SUBJECT_VISUALS = {
    "Robotics": ("🤖", "linear-gradient(135deg, #1E3A8A 0%, #3B82F6 100%)"),
    "IoT & Smart Systems": ("📡", "linear-gradient(135deg, #0F766E 0%, #14B8A6 100%)"),
    "Renewable Energy & IoT": ("☀️", "linear-gradient(135deg, #047857 0%, #10B981 100%)"),
    "Renewable Energy": ("☀️", "linear-gradient(135deg, #047857 0%, #10B981 100%)"),
    "Mechanical & Physics": ("⚙️", "linear-gradient(135deg, #B45309 0%, #F59E0B 100%)"),
    "AI & Computer Vision": ("🧠", "linear-gradient(135deg, #5B21B6 0%, #8B5CF6 100%)"),
    "Core Electronics": ("🔌", "linear-gradient(135deg, #1D4ED8 0%, #06B6D4 100%)"),
    "Chemistry & Bio-STEM": ("🧬", "linear-gradient(135deg, #9D174D 0%, #EC4899 100%)"),
    "Aeromodelling & Drones": ("🛸", "linear-gradient(135deg, #334155 0%, #64748B 100%)"),
}

NAV_KEYS = ["Home", "Projects", "Cart", "Unlock", "Admin"]


def safe_get_secret(key: str, default: str = "") -> str:
    try:
        return str(st.secrets.get(key, default))
    except Exception:
        return default


def format_price(price: float) -> str:
    """Formats ₹0 as FREE, whole numbers cleanly without decimals, and fractional prices with paise."""
    if price <= 0:
        return "FREE"
    if float(price).is_integer():
        return f"₹{int(price):,}"
    return f"₹{price:,.2f}"


st.set_page_config(
    page_title=f"{STORE_NAME} | STEM Projects",
    page_icon="🔬",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    /* 1. Clear Streamlit's 60px fixed top toolbar so top nav is never cut off */
    [data-testid="stAppViewBlockContainer"],
    [data-testid="stMain"] .block-container,
    .block-container {
        padding-top: 4.5rem !important;
        padding-bottom: 3rem !important;
        padding-left: 1.5rem !important;
        padding-right: 1.5rem !important;
        max-width: 1220px !important;
    }

    /* 2. Top Brand Strip */
    .brand-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 0.5rem;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 0.7rem 1.1rem;
        margin-bottom: 0.6rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
    }
    .brand-left {
        display: flex;
        align-items: center;
        gap: 0.65rem;
    }
    .brand-logo {
        width: 38px;
        height: 38px;
        border-radius: 10px;
        background: linear-gradient(135deg, #1E3A8A, #2563EB);
        color: #FFFFFF;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.2rem;
        flex-shrink: 0;
    }
    .brand-title {
        font-size: 1.1rem;
        font-weight: 800;
        color: #0F172A;
        line-height: 1.15;
        margin: 0;
    }
    .brand-sub {
        font-size: 0.78rem;
        color: #64748B;
        margin: 0;
    }
    .brand-cart-chip {
        background: #EFF6FF;
        color: #1D4ED8;
        border: 1px solid #BFDBFE;
        font-weight: 700;
        font-size: 0.8rem;
        padding: 4px 12px;
        border-radius: 999px;
    }

    /* 3. Responsive Top Navigation Pill Bar */
    .st-key-nav_bar {
        background: #FFFFFF;
        padding: 6px;
        border-radius: 14px;
        border: 1px solid #CBD5E1;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
        margin-bottom: 1.1rem;
    }
    .st-key-nav_bar [data-testid="stPills"] > div,
    .st-key-nav_bar [role="radiogroup"] {
        display: flex !important;
        flex-wrap: wrap !important;
        gap: 6px !important;
        width: 100% !important;
    }
    .st-key-nav_bar button {
        flex: 1 1 0% !important;
        min-width: 120px !important;
        min-height: 42px !important;
        justify-content: center !important;
        border-radius: 10px !important;
        background-color: #F8FAFC !important;
        color: #1E293B !important;
        border: 1px solid #E2E8F0 !important;
        font-weight: 600 !important;
        font-size: 0.92rem !important;
        padding: 0.4rem 0.75rem !important;
        transition: all 0.15s ease-in-out !important;
    }
    .st-key-nav_bar button:hover {
        background-color: #EFF6FF !important;
        border-color: #60A5FA !important;
        color: #1D4ED8 !important;
    }
    .st-key-nav_bar button[aria-checked="true"],
    .st-key-nav_bar button[aria-pressed="true"],
    .st-key-nav_bar button[kind*="Active"] {
        background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%) !important;
        color: #FFFFFF !important;
        border-color: #1D4ED8 !important;
        box-shadow: 0 3px 10px rgba(37, 99, 235, 0.28) !important;
    }
    .st-key-nav_bar button[aria-checked="true"] *,
    .st-key-nav_bar button[aria-pressed="true"] *,
    .st-key-nav_bar button[kind*="Active"] * {
        color: #FFFFFF !important;
    }

    /* 4. Hero Section */
    .hero-box {
        background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 60%, #1D4ED8 100%);
        color: #FFFFFF;
        padding: 2rem 2rem;
        border-radius: 18px;
        margin-bottom: 1rem;
        box-shadow: 0 8px 24px rgba(15, 23, 42, 0.12);
    }
    .hero-kicker {
        display: inline-block;
        background: rgba(255, 255, 255, 0.15);
        color: #E0F2FE;
        font-size: 0.76rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        text-transform: uppercase;
        padding: 4px 12px;
        border-radius: 999px;
        margin-bottom: 0.65rem;
    }
    .hero-title {
        color: #FFFFFF !important;
        font-size: clamp(1.4rem, 2.6vw, 2.05rem);
        font-weight: 800;
        line-height: 1.25;
        margin: 0 0 0.55rem 0;
    }
    .hero-desc {
        color: #E2E8F0;
        font-size: clamp(0.92rem, 1.4vw, 1.05rem);
        line-height: 1.55;
        margin: 0 0 1rem 0;
        max-width: 780px;
    }
    .hero-chips {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
    }
    .hero-chip {
        background: rgba(15, 23, 42, 0.45);
        border: 1px solid rgba(255, 255, 255, 0.18);
        color: #F8FAFC;
        font-size: 0.8rem;
        padding: 5px 11px;
        border-radius: 8px;
    }

    /* 5. Project Card Cover Banners & Badges */
    .card-banner {
        position: relative;
        height: 125px;
        border-radius: 12px;
        padding: 0.85rem 1rem;
        color: #FFFFFF;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        margin-bottom: 0.75rem;
        overflow: hidden;
    }
    .card-banner-top {
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    .card-icon {
        font-size: 2rem;
        line-height: 1;
    }
    .price-pill {
        background: #FFFFFF;
        color: #0F172A;
        font-weight: 800;
        font-size: 0.95rem;
        padding: 4px 12px;
        border-radius: 999px;
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.18);
    }
    .card-banner-sub {
        font-size: 0.8rem;
        font-weight: 600;
        color: rgba(255, 255, 255, 0.92);
    }
    .photo-price-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        margin: 0.35rem 0 0.45rem 0;
    }
    .badge-pill {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-right: 5px;
        margin-bottom: 5px;
        background: #EFF6FF;
        color: #1D4ED8;
        border: 1px solid #DBEAFE;
    }
    .diff-basic { background: #F0FDF4; color: #15803D; border-color: #BBF7D0; }
    .diff-intermediate { background: #FEF3C7; color: #B45309; border-color: #FDE68A; }
    .diff-hard { background: #FEF2F2; color: #B91C1C; border-color: #FECACA; }

    .inc-pill {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 6px;
        font-size: 0.73rem;
        font-weight: 500;
        margin-right: 5px;
        margin-bottom: 5px;
        background: #F8FAFC;
        color: #334155;
        border: 1px solid #E2E8F0;
    }
    .proj-title {
        font-size: 1.08rem;
        font-weight: 700;
        color: #0F172A;
        line-height: 1.35;
        margin: 0.2rem 0 0.45rem 0;
    }
    .proj-brief {
        font-size: 0.88rem;
        color: #475569;
        line-height: 1.5;
        margin-bottom: 0.65rem;
    }
    .meta-strip {
        font-size: 0.78rem;
        color: #64748B;
        background: #F8FAFC;
        border-radius: 8px;
        padding: 6px 10px;
        margin: 0.4rem 0 0.7rem 0;
        border: 1px solid #F1F5F9;
    }
    .step-num {
        display: inline-block;
        background: #EFF6FF;
        color: #2563EB;
        font-weight: 800;
        font-size: 0.78rem;
        padding: 3px 9px;
        border-radius: 999px;
        margin-bottom: 0.4rem;
    }
    .admin-active-strip {
        background: #FEF2F2;
        border: 1px solid #FECACA;
        color: #991B1B;
        padding: 0.45rem 0.9rem;
        border-radius: 10px;
        font-size: 0.84rem;
        font-weight: 600;
    }

    [data-testid="stImage"] img {
        border-radius: 10px;
    }

    /* 6. Tablet & Mobile Breakpoints */
    @media (max-width: 768px) {
        [data-testid="stAppViewBlockContainer"],
        [data-testid="stMain"] .block-container,
        .block-container {
            padding-top: 4.15rem !important;
            padding-left: 0.8rem !important;
            padding-right: 0.8rem !important;
            padding-bottom: 2.2rem !important;
        }
        .brand-bar {
            padding: 0.6rem 0.85rem;
        }
        .brand-sub {
            display: none;
        }
        .st-key-nav_bar {
            padding: 5px;
        }
        .st-key-nav_bar button {
            flex: 1 1 calc(33.33% - 6px) !important;
            min-width: 92px !important;
            min-height: 39px !important;
            font-size: 0.81rem !important;
            padding: 0.3rem 0.4rem !important;
        }
        .hero-box {
            padding: 1.35rem 1.15rem;
            border-radius: 14px;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Session state initialization
if "cart" not in st.session_state:
    st.session_state.cart = {}
if "active_page" not in st.session_state:
    st.session_state.active_page = "Home"
if "nav_bar" not in st.session_state:
    st.session_state.nav_bar = "Home"
if "pending_order_code" not in st.session_state:
    st.session_state.pending_order_code = None


def switch_page(page_key: str):
    st.session_state._goto_page = page_key


def logout_admin(redirect_home: bool = True):
    """Clears all admin authentication state and returns to public view."""
    st.session_state.is_admin_authed = False
    st.session_state.pop("admin_last_active", None)
    st.session_state._admin_logged_out_toast = True
    if redirect_home:
        switch_page("Home")


# Enforce 30-minute admin inactivity timeout before rendering navigation
if st.session_state.get("is_admin_authed"):
    last_active = st.session_state.get("admin_last_active", time.time())
    if time.time() - last_active > ADMIN_TIMEOUT_SECONDS:
        st.session_state.is_admin_authed = False
        st.session_state.pop("admin_last_active", None)
        st.session_state._admin_expired_notice = True
    else:
        st.session_state.admin_last_active = time.time()

# Sync programmatic page jumps BEFORE rendering the nav widget
if st.session_state.get("_goto_page"):
    target_page = st.session_state.pop("_goto_page")
    st.session_state.active_page = target_page
    st.session_state.nav_bar = target_page


def _on_nav_change():
    chosen = st.session_state.get("nav_bar")
    if chosen is None:
        st.session_state.nav_bar = st.session_state.active_page
    else:
        st.session_state.active_page = chosen


def parse_titled_links(raw_text: str) -> list[dict]:
    items = []
    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        if "|" in line:
            t_part, u_part = line.split("|", 1)
            items.append({"title": t_part.strip() or u_part.strip(), "url": u_part.strip()})
        else:
            items.append({"title": line, "url": line})
    return items


def format_titled_links(items: list[dict]) -> str:
    return "\n".join(f"{i.get('title', '')} | {i.get('url', '')}" for i in (items or []))


def diff_badge_class(difficulty: str) -> str:
    d = difficulty.lower()
    if "basic" in d:
        return "badge-pill diff-basic"
    if "hard" in d:
        return "badge-pill diff-hard"
    return "badge-pill diff-intermediate"


if st.session_state.pop("_admin_logged_out_toast", False):
    st.toast("Logged out of Admin securely.", icon="🔒")

if st.session_state.pop("_admin_expired_notice", False):
    st.warning("Admin session timed out after 30 minutes of inactivity. Please sign in again.")

catalog = fetch_public_catalog()
cart_count = len(st.session_state.cart)
cart_sum = sum(i["price_inr"] for i in st.session_state.cart.values())

# Top Brand Header
cart_summary_text = f"🛒 {cart_count} item(s) • {format_price(cart_sum) if cart_sum > 0 else '₹0'}" if cart_count else "🛒 Cart Empty"
st.markdown(
    f"""
    <div class="brand-bar">
        <div class="brand-left">
            <div class="brand-logo">🔬</div>
            <div>
                <p class="brand-title">{html.escape(STORE_NAME)}</p>
                <p class="brand-sub">{html.escape(STORE_TAGLINE)}</p>
            </div>
        </div>
        <div class="brand-cart-chip">{html.escape(cart_summary_text)}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Persistent global logout strip whenever Admin is unlocked (even while browsing Home/Projects)
if st.session_state.get("is_admin_authed") and st.session_state.active_page != "Admin":
    adm_bar_l, adm_bar_r = st.columns([3.8, 1.2])
    with adm_bar_l:
        st.markdown(
            "<div class='admin-active-strip'>🛡️ Admin Session Active — remember to log out on shared devices.</div>",
            unsafe_allow_html=True,
        )
    with adm_bar_r:
        if st.button("🚪 Logout Admin", key="global_admin_logout", use_container_width=True):
            logout_admin(redirect_home=False)
            st.rerun()

# Responsive Top Navigation Pill Bar
admin_nav_label = "⚙️ Admin (Active)" if st.session_state.get("is_admin_authed") else "⚙️ Admin"
nav_labels = {
    "Home": "🏠 Home",
    "Projects": f"🔬 Projects ({len(catalog)})",
    "Cart": f"🛒 Cart ({cart_count})",
    "Unlock": "🔓 Unlock Kit",
    "Admin": admin_nav_label,
}

st.pills(
    "Main Navigation",
    options=NAV_KEYS,
    format_func=lambda k: nav_labels[k],
    selection_mode="single",
    key="nav_bar",
    on_change=_on_nav_change,
    label_visibility="collapsed",
)


@st.dialog("Project Overview & Included Deliverables", width="large")
def show_project_brief_modal(proj: dict):
    d_cls = diff_badge_class(proj["difficulty"])
    price_txt = format_price(proj["price_inr"])
    st.markdown(
        f"<span class='badge-pill'>{html.escape(proj['grade_level'])}</span>"
        f"<span class='badge-pill'>{html.escape(proj['subject'])}</span>"
        f"<span class='{d_cls}'>{html.escape(proj['difficulty'])}</span>",
        unsafe_allow_html=True,
    )
    st.subheader(proj["title"])
    img_src = decode_data_uri(proj.get("thumbnail_data", ""))
    if img_src:
        st.image(img_src, use_container_width=True)

    st.write(proj["short_brief"])
    c1, c2 = st.columns(2)
    c1.metric("Digital Blueprint Price", price_txt)
    c2.metric("Est. Hardware Build Cost", proj["est_hardware_cost"])
    st.caption(f"🏆 **Recommended Expos:** {proj['expo_tags']}")

    bullets = "\n".join(f"- ✅ **{b}**" for b in proj["included_badges"])
    st.info(f"🔒 **Unlocked after checkout verification:**\n{bullets}")

    if proj["id"] in st.session_state.cart:
        m1, m2 = st.columns(2)
        if m1.button("Go to Cart & Checkout →", type="primary", use_container_width=True):
            switch_page("Cart")
            st.rerun()
        if m2.button("Remove from Cart", use_container_width=True):
            del st.session_state.cart[proj["id"]]
            st.rerun()
    else:
        if st.button(f"Add to Cart — {price_txt}", type="primary", use_container_width=True):
            st.session_state.cart[proj["id"]] = proj
            st.rerun()


def render_project_card(proj: dict, key_prefix: str):
    """Renders a uniform, responsive project card across Home and Projects pages."""
    icon, grad = SUBJECT_VISUALS.get(
        proj["subject"], ("🔧", "linear-gradient(135deg, #1E293B 0%, #3B82F6 100%)")
    )
    d_cls = diff_badge_class(proj["difficulty"])
    img_src = decode_data_uri(proj.get("thumbnail_data", ""))
    price_txt = format_price(proj["price_inr"])

    with st.container(border=True):
        if img_src:
            st.image(img_src, use_container_width=True)
            st.markdown(
                f"""
                <div class="photo-price-row">
                    <div>
                        <span class="badge-pill">{html.escape(proj['grade_level'])}</span>
                        <span class="{d_cls}">{html.escape(proj['difficulty'])}</span>
                    </div>
                    <span class="price-pill" style="background:#EFF6FF; color:#1D4ED8; box-shadow:none; border:1px solid #BFDBFE;">
                        {html.escape(price_txt)}
                    </span>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f"""
                <div class="card-banner" style="background: {grad};">
                    <div class="card-banner-top">
                        <span class="card-icon">{icon}</span>
                        <span class="price-pill">{html.escape(price_txt)}</span>
                    </div>
                    <div class="card-banner-sub">{html.escape(proj['subject'])} • {html.escape(proj['grade_level'])}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown(
                f"<span class='badge-pill'>{html.escape(proj['grade_level'])}</span>"
                f"<span class='{d_cls}'>{html.escape(proj['difficulty'])}</span>",
                unsafe_allow_html=True,
            )

        brief_txt = proj["short_brief"]
        if len(brief_txt) > 155:
            brief_txt = brief_txt[:152].rstrip() + "..."

        inc_html = "".join(f"<span class='inc-pill'>🔒 {html.escape(b)}</span>" for b in proj["included_badges"])
        st.markdown(
            f"""
            <div class="proj-title">{html.escape(proj['title'])}</div>
            <div class="proj-brief">{html.escape(brief_txt)}</div>
            <div>{inc_html}</div>
            <div class="meta-strip">
                🛠️ Est. Hardware: <b>{html.escape(proj['est_hardware_cost'])}</b><br>
                🏆 {html.escape(proj['expo_tags'])}
            </div>
            """,
            unsafe_allow_html=True,
        )

        b1, b2 = st.columns(2)
        if b1.button("View Details", key=f"{key_prefix}_det_{proj['id']}", use_container_width=True):
            show_project_brief_modal(proj)
        if proj["id"] in st.session_state.cart:
            if b2.button("✓ In Cart", key=f"{key_prefix}_rem_{proj['id']}", use_container_width=True):
                del st.session_state.cart[proj["id"]]
                st.rerun()
        else:
            if b2.button(
                f"Add • {price_txt}",
                key=f"{key_prefix}_add_{proj['id']}",
                type="primary",
                use_container_width=True,
            ):
                st.session_state.cart[proj["id"]] = proj
                st.rerun()


active = st.session_state.active_page

# =====================================================================
# 1. HOME PAGE
# =====================================================================
if active == "Home":
    st.markdown(
        """
        <div class="hero-box">
            <div class="hero-kicker">🏆 School &amp; College Exhibition Ready</div>
            <h1 class="hero-title">Competition-Ready STEM &amp; Engineering Project Kits</h1>
            <p class="hero-desc">
                Explore tested working-model blueprints across Robotics, IoT, Mechanical Physics, AI, and Clean Energy.
                Select your project, pay via direct UPI QR, and unlock complete manuals, BOMs, circuit diagrams, code, and guides.
            </p>
            <div class="hero-chips">
                <span class="hero-chip">🎓 Grades 6–12 &amp; College</span>
                <span class="hero-chip">📦 Modular Build Packages</span>
                <span class="hero-chip">💳 Direct UPI QR Checkout</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    cta1, cta2 = st.columns(2)
    if cta1.button("🔬 Browse All STEM Projects →", type="primary", use_container_width=True):
        switch_page("Projects")
        st.rerun()
    if cta2.button("🔓 Already Paid? Unlock Your Kit", use_container_width=True):
        switch_page("Unlock")
        st.rerun()

    st.markdown("#### Quick Jump by Student Level")
    lvl_cols = st.columns(3)
    level_cards = [
        ("🎒 School (Grades 6–8)", "Working science models, hydraulics & beginner sensors", "School"),
        ("🧪 High School (Grades 9–12)", "Arduino, IoT automation, solar trackers & Inspire MANAK", "High School"),
        ("🎓 College / Diploma", "ESP32, Edge AI vision, robotics & symposium prototypes", "College"),
    ]
    for col, (l_title, l_desc, l_keyword) in zip(lvl_cols, level_cards):
        with col:
            with st.container(border=True):
                st.markdown(f"**{l_title}**")
                st.caption(l_desc)
                if st.button(f"Explore {l_keyword} →", key=f"jmp_{l_keyword}", use_container_width=True):
                    st.session_state.preset_search = l_keyword
                    switch_page("Projects")
                    st.rerun()

    st.markdown("#### How It Works")
    s1, s2, s3 = st.columns(3)
    with s1:
        with st.container(border=True):
            st.markdown("<span class='step-num'>STEP 01</span>", unsafe_allow_html=True)
            st.markdown("**Pick Your Project**")
            st.caption("Filter by grade level, subject category, or difficulty and review the included deliverables list.")
    with s2:
        with st.container(border=True):
            st.markdown("<span class='step-num'>STEP 02</span>", unsafe_allow_html=True)
            st.markdown("**Scan Exact-Amount UPI QR**")
            st.caption("Pay directly using GPay, PhonePe, Paytm, or BHIM and submit your 12-digit UPI UTR reference.")
    with s3:
        with st.container(border=True):
            st.markdown("<span class='step-num'>STEP 03</span>", unsafe_allow_html=True)
            st.markdown("**Download Full Build Kit**")
            st.caption("Unlock your BOM, step-by-step manuals, diagrams, code, videos, and troubleshooting guide.")

    if catalog:
        st.markdown("#### Featured Project Blueprints")
        feat_items = catalog[:3]
        cols = st.columns(len(feat_items))
        for idx, proj in enumerate(feat_items):
            with cols[idx]:
                render_project_card(proj, key_prefix="home")

# =====================================================================
# 2. PROJECTS CATALOG PAGE
# =====================================================================
elif active == "Projects":
    st.subheader("🔬 STEM Projects Catalog")

    all_grades = sorted({p["grade_level"] for p in catalog})
    all_subjects = sorted({p["subject"] for p in catalog})
    default_kw = st.session_state.pop("preset_search", "")

    with st.container(border=True):
        r1_c1, r1_c2 = st.columns([2.2, 1])
        search_q = r1_c1.text_input(
            "Search by keyword, topic, or competition",
            value=default_kw,
            placeholder="e.g., Hydraulic, Solar, Inspire, Robotics, School...",
        )
        sort_by = r1_c2.selectbox(
            "Sort Projects",
            ["Newest First", "Price: Low to High", "Price: High to Low"],
        )

        r2_c1, r2_c2, r2_c3 = st.columns(3)
        sel_grades = r2_c1.multiselect("Grade Level", all_grades)
        sel_subjects = r2_c2.multiselect("Subject Category", all_subjects)
        sel_diffs = r2_c3.multiselect("Difficulty Level", DIFFICULTY_OPTIONS)

    filtered = [
        p for p in catalog
        if (not sel_grades or p["grade_level"] in sel_grades)
        and (not sel_subjects or p["subject"] in sel_subjects)
        and (not sel_diffs or p["difficulty"] in sel_diffs)
        and (
            not search_q
            or search_q.lower().strip()
            in f"{p['title']} {p['short_brief']} {p['subject']} {p['grade_level']} {p['expo_tags']}".lower()
        )
    ]

    if sort_by == "Price: Low to High":
        filtered.sort(key=lambda x: x["price_inr"])
    elif sort_by == "Price: High to Low":
        filtered.sort(key=lambda x: x["price_inr"], reverse=True)

    st.caption(f"Showing **{len(filtered)}** of **{len(catalog)}** project(s)")

    if not filtered:
        with st.container(border=True):
            st.info("No projects match your current search or filter selection. Clear one of the filters above to see all projects.")
    else:
        for row_start in range(0, len(filtered), 2):
            cols = st.columns(2)
            for offset, proj in enumerate(filtered[row_start : row_start + 2]):
                with cols[offset]:
                    render_project_card(proj, key_prefix="cat")

# =====================================================================
# 3. CART & UPI QR CHECKOUT (HANDLES ANY CUSTOM PRICE + ₹0 FREE KITS)
# =====================================================================
elif active == "Cart":
    st.subheader("🛒 Your Cart & Direct UPI Checkout")

    if not st.session_state.cart:
        with st.container(border=True):
            st.info("Your cart is empty right now. Browse the catalog and add one or more project blueprints.")
            if st.button("Browse STEM Projects →", type="primary"):
                switch_page("Projects")
                st.rerun()
    else:
        if not st.session_state.pending_order_code:
            st.session_state.pending_order_code = f"STEM-{uuid.uuid4().hex[:6].upper()}"

        order_code = st.session_state.pending_order_code
        cart_items = list(st.session_state.cart.values())
        total_inr = round(sum(float(i["price_inr"]) for i in cart_items), 2)

        left_col, right_col = st.columns([1.1, 1])

        with left_col:
            st.markdown("#### 1. Order Summary")
            for item in cart_items:
                with st.container(border=True):
                    ic1, ic2 = st.columns([3.5, 1])
                    with ic1:
                        st.markdown(f"**{item['title']}**")
                        st.caption(f"{item['grade_level']} • {item['subject']} • **{format_price(item['price_inr'])}**")
                        st.caption("Includes: " + ", ".join(item["included_badges"]))
                    with ic2:
                        if st.button("Remove", key=f"cdel_{item['id']}", use_container_width=True):
                            del st.session_state.cart[item["id"]]
                            st.rerun()

            with st.container(border=True):
                st.metric("Total Payable Amount", "FREE (₹0)" if total_inr <= 0 else f"₹{total_inr:,.2f}")
                st.caption(f"Order Reference ID: `{order_code}`")

        with right_col:
            if total_inr <= 0:
                st.markdown("#### 2. Instant Free Unlock")
                with st.form("free_claim_form"):
                    st.caption("No payment required for free blueprints. Enter your details below to unlock immediately:")
                    buyer_name = st.text_input("Your Full Name *")
                    buyer_email = st.text_input("Email Address (used to access your files) *")
                    buyer_phone = st.text_input("WhatsApp / Phone Number *")

                    if st.form_submit_button("🔓 Claim Free Project Kit Now", type="primary", use_container_width=True):
                        clean_email = buyer_email.strip().lower()
                        if not (buyer_name.strip() and "@" in clean_email and len(buyer_phone.strip()) >= 8):
                            st.error("Please fill in your full name, a valid email address, and phone number.")
                        else:
                            factory = get_session_factory()
                            with factory() as session:
                                session.add(
                                    Order(
                                        order_code=order_code,
                                        buyer_name=buyer_name.strip(),
                                        buyer_email=clean_email,
                                        buyer_phone=buyer_phone.strip(),
                                        project_ids=[i["id"] for i in cart_items],
                                        project_titles=[i["title"] for i in cart_items],
                                        total_amount=0.0,
                                        utr_number=f"FREE-{order_code}",
                                        payment_note="Free Blueprint Claim",
                                        status="APPROVED",
                                    )
                                )
                                session.commit()
                            st.session_state.last_submitted_order = (order_code, clean_email)
                            st.session_state.cart = {}
                            st.session_state.pending_order_code = None
                            switch_page("Unlock")
                            st.rerun()
            else:
                st.markdown("#### 2. Pay via UPI QR & Submit UTR")
                if safe_get_secret("upi_id", "yourupiid@okaxis") == "yourupiid@okaxis":
                    st.warning("Demo UPI ID (`yourupiid@okaxis`) is active. Add your real `upi_id` in Streamlit Secrets.")

                qr_png, upi_uri = build_upi_qr_and_link(total_inr, order_code)
                with st.container(border=True):
                    st.markdown(
                        f"**Scan & Pay Exact Amount:** `₹{total_inr:,.2f}`  |  **Ref:** `{order_code}`"
                    )
                    qc1, qc2, qc3 = st.columns([0.4, 1.2, 0.4])
                    with qc2:
                        st.image(qr_png, caption=f"UPI QR • {order_code}", use_container_width=True)
                    st.link_button("📱 Tap to Pay in UPI App (Mobile)", upi_uri, use_container_width=True)
                    st.caption(
                        "💡 After paying in GPay, PhonePe, Paytm, or BHIM, copy the **12-digit UPI Transaction ID / UTR** from your payment receipt and enter it below."
                    )

                with st.form("utr_submit_form"):
                    buyer_name = st.text_input("Your Full Name *")
                    buyer_email = st.text_input("Email Address (used to unlock your files) *")
                    buyer_phone = st.text_input("WhatsApp / Phone Number *")
                    utr_number = st.text_input("12-Digit UPI UTR / Reference Number *", placeholder="e.g., 435618294012")
                    payment_note = st.text_input("UPI App Used / Optional Note", placeholder="e.g., Paid via PhonePe")

                    if st.form_submit_button("✅ Submit Payment for Verification", type="primary", use_container_width=True):
                        clean_utr = utr_number.strip()
                        clean_email = buyer_email.strip().lower()
                        if not (buyer_name.strip() and "@" in clean_email and len(buyer_phone.strip()) >= 8):
                            st.error("Please fill in your full name, a valid email address, and phone number.")
                        elif not re.fullmatch(r"[A-Za-z0-9]{10,22}", clean_utr):
                            st.error("Please enter a valid 12-digit alphanumeric UPI UTR / Transaction ID.")
                        else:
                            factory = get_session_factory()
                            try:
                                with factory() as session:
                                    session.add(
                                        Order(
                                            order_code=order_code,
                                            buyer_name=buyer_name.strip(),
                                            buyer_email=clean_email,
                                            buyer_phone=buyer_phone.strip(),
                                            project_ids=[i["id"] for i in cart_items],
                                            project_titles=[i["title"] for i in cart_items],
                                            total_amount=total_inr,
                                            utr_number=clean_utr,
                                            payment_note=payment_note.strip(),
                                            status="PENDING",
                                        )
                                    )
                                    session.commit()
                                st.session_state.last_submitted_order = (order_code, clean_email)
                                st.session_state.cart = {}
                                st.session_state.pending_order_code = None
                                switch_page("Unlock")
                                st.rerun()
                            except IntegrityError:
                                st.error("This UTR number was already submitted. Check your order status in Unlock Kit.")

# =====================================================================
# 4. UNLOCK PURCHASES (BUYER VAULT)
# =====================================================================
elif active == "Unlock":
    st.subheader("🔓 Unlock & Download Purchased Project Kits")
    def_code, def_email = st.session_state.get("last_submitted_order", ("", ""))
    if def_code:
        st.success(
            f"Order **{def_code}** recorded! Save your Order ID (`{def_code}`) to access your files below."
        )

    with st.container(border=True):
        u1, u2 = st.columns(2)
        lookup_code = u1.text_input("Order ID", value=def_code, placeholder="e.g., STEM-A1B2C3")
        lookup_email = u2.text_input("Registered Email Address", value=def_email, placeholder="you@example.com")
        check_btn = st.button("🔓 Access My Unlocked Kit", type="primary", use_container_width=True)

    if check_btn or (lookup_code and lookup_email):
        order, unlocked_projects = fetch_unlocked_projects_for_order(lookup_code, lookup_email)
        if not order:
            st.error("No order found matching that Order ID and Email Address.")
        elif order.status == "PENDING":
            st.warning(
                f"⏳ Order **{order.order_code}** (UTR: `{order.utr_number}`, Amount: `₹{order.total_amount:,.2f}`) "
                "is awaiting admin verification. Please refresh shortly."
            )
        elif order.status == "REJECTED":
            st.error(
                f"Order **{order.order_code}** could not be matched to a valid payment for UTR `{order.utr_number}`. "
                "Please contact support with your payment screenshot."
            )
        else:
            st.success(f"✅ Verified! Showing {len(unlocked_projects)} unlocked project kit(s) for **{order.buyer_name}**.")
            for proj in unlocked_projects:
                mods = proj.vault_modules or {}
                active_keys = [k for k in MODULE_LABELS if k in mods]

                with st.container(border=True):
                    h1, h2 = st.columns([2.6, 1.2])
                    h1.markdown(f"### {proj.title}")
                    h2.download_button(
                        "⬇ Download Complete Kit (.zip)",
                        data=build_project_kit_zip(proj),
                        file_name=f"STEM_Kit_{proj.id}.zip",
                        mime="application/zip",
                        type="primary",
                        use_container_width=True,
                        key=f"zip_{proj.id}",
                    )

                    if active_keys:
                        tabs = st.tabs([MODULE_LABELS[k] for k in active_keys])
                        for tab_ui, m_key in zip(tabs, active_keys):
                            with tab_ui:
                                data = mods[m_key]
                                if m_key == "bom":
                                    st.markdown(data.get("markdown", ""))
                                elif m_key == "manual":
                                    if data.get("pdf_b64"):
                                        st.download_button(
                                            f"📄 Download {data.get('pdf_name') or 'Manual.pdf'}",
                                            data=decode_data_uri(data["pdf_b64"]),
                                            file_name=data.get("pdf_name") or "Manual.pdf",
                                            mime="application/pdf",
                                            key=f"pdf_{proj.id}",
                                        )
                                    if data.get("pdf_url"):
                                        st.link_button("📂 Open Full Manual / CAD / Drive Folder", data["pdf_url"])
                                    st.markdown(data.get("markdown", ""))
                                elif m_key == "code":
                                    if data.get("repo_url"):
                                        st.link_button("💻 Open Full Code Repository / Folder", data["repo_url"])
                                    st.code(data.get("source", ""), language=data.get("language", "cpp"))
                                elif m_key == "circuit":
                                    c_img = decode_data_uri(data.get("diagram_data", ""))
                                    if c_img:
                                        st.image(c_img, use_container_width=True)
                                    st.markdown(data.get("notes", ""))
                                elif m_key == "troubleshooting":
                                    st.markdown(data.get("markdown", ""))
                                elif m_key == "videos":
                                    for v in data:
                                        st.markdown(f"**🎬 {v['title']}**")
                                        url = v["url"]
                                        if any(host in url for host in ["youtube.com", "youtu.be", ".mp4", "vimeo.com"]):
                                            st.video(url)
                                        st.link_button(f"Open Video: {v['title']}", url)
                                elif m_key == "resources":
                                    for r in data:
                                        st.markdown(f"- 🔗 **[{r['title']}]({r['url']})**")

# =====================================================================
# 5. ADMIN CMS — SECURE LOGIN, LOGOUT, ORDER APPROVAL & PROJECT CMS
# =====================================================================
elif active == "Admin":
    expected_pwd = safe_get_secret("admin_password", "").strip()

    if not st.session_state.get("is_admin_authed"):
        _, login_col, _ = st.columns([1, 1.4, 1])
        with login_col:
            with st.container(border=True):
                st.subheader("⚙️ Seller Admin Sign In")
                st.caption("Restricted to store administrator for approving UPI payments and publishing projects.")

                if not expected_pwd:
                    st.error(
                        "Admin password is not configured in Secrets yet. "
                        "Open **Streamlit Cloud → App Settings → Secrets** and set `admin_password`."
                    )
                    st.stop()

                lock_until = st.session_state.get("admin_lock_until", 0.0)
                remaining_lock = int(lock_until - time.time())
                if remaining_lock > 0:
                    st.error(f"Too many failed attempts. Please wait {remaining_lock} seconds before trying again.")
                    st.stop()

                with st.form("admin_login_form", clear_on_submit=True):
                    pwd = st.text_input("Admin Password", type="password")
                    login_submitted = st.form_submit_button(
                        "🔒 Sign In to Admin CMS", type="primary", use_container_width=True
                    )
                    if login_submitted:
                        if hmac.compare_digest(pwd, expected_pwd):
                            st.session_state.is_admin_authed = True
                            st.session_state.admin_last_active = time.time()
                            st.session_state.admin_fail_count = 0
                            st.session_state.admin_lock_until = 0.0
                            st.rerun()
                        else:
                            fails = st.session_state.get("admin_fail_count", 0) + 1
                            if fails >= MAX_LOGIN_ATTEMPTS:
                                st.session_state.admin_lock_until = time.time() + LOCKOUT_SECONDS
                                st.session_state.admin_fail_count = 0
                                st.error(f"Too many incorrect attempts. Locked for {LOCKOUT_SECONDS} seconds.")
                            else:
                                st.session_state.admin_fail_count = fails
                                st.error(f"Incorrect password ({MAX_LOGIN_ATTEMPTS - fails} attempt(s) left).")
        st.stop()

    # Admin Header with Dedicated Logout Button
    top_a1, top_a2 = st.columns([3.4, 1.1])
    with top_a1:
        st.subheader("⚙️ Seller Admin CMS")
        st.caption("Auto-locks after 30 minutes of inactivity.")
    with top_a2:
        if st.button("🚪 Logout Admin", type="primary", use_container_width=True):
            logout_admin(redirect_home=True)
            st.rerun()

    # Live configuration health alerts so misconfigured Cloud Secrets are obvious
    active_db_url = safe_get_secret("database_url", "sqlite:///stem_store_local.db").strip()
    if active_db_url.startswith("sqlite"):
        st.warning(
            "⚠️ **Temporary SQLite Database Active:** Set `database_url` to your Neon/Supabase PostgreSQL string "
            "in **Streamlit Cloud → App Settings → Secrets** so projects and orders persist across cloud restarts."
        )
    if expected_pwd == "ChangeThisStrongPassword123!":
        st.error(
            "⚠️ **Default Password Detected:** Change `admin_password` in **Streamlit Cloud → App Settings → Secrets** "
            "immediately because `ChangeThisStrongPassword123!` was previously committed to Git."
        )

    factory = get_session_factory()
    adm_orders, adm_cms = st.tabs(["1. Verify UPI Orders", "2. Add / Edit / Delete Projects"])

    with adm_orders:
        with factory() as session:
            orders = session.query(Order).order_by(Order.created_at.desc()).all()
        if not orders:
            st.info("No customer orders submitted yet.")
        else:
            pending_cnt = sum(1 for o in orders if o.status == "PENDING")
            approved_rev = sum(o.total_amount for o in orders if o.status == "APPROVED")
            m1, m2, m3 = st.columns(3)
            m1.metric("Pending Verifications", str(pending_cnt))
            m2.metric("Total Orders", str(len(orders)))
            m3.metric("Approved Revenue", f"₹{approved_rev:,.2f}")

            for o in orders:
                icon = "🟡 PENDING" if o.status == "PENDING" else ("🟢 APPROVED" if o.status == "APPROVED" else "🔴 REJECTED")
                with st.expander(
                    f"{icon} | {o.order_code} | {format_price(o.total_amount)} | UTR: {o.utr_number} | {o.buyer_name}",
                    expanded=(o.status == "PENDING"),
                ):
                    st.write(f"**Buyer:** {o.buyer_name} (`{o.buyer_email}` | 📞 `{o.buyer_phone}`)")
                    st.write(f"**Projects:** {', '.join(o.project_titles)}")
                    st.write(f"**UTR Reference:** `{o.utr_number}`  |  **Note:** {o.payment_note or '—'}")
                    b1, b2 = st.columns(2)
                    if b1.button("✅ Approve & Unlock", key=f"ok_{o.id}", type="primary", use_container_width=True):
                        with factory() as session:
                            rec = session.get(Order, o.id)
                            rec.status = "APPROVED"
                            session.commit()
                        send_unlock_email_if_configured(o.buyer_email, o.buyer_name, o.order_code, o.project_titles)
                        st.rerun()
                    if b2.button("❌ Reject UTR", key=f"no_{o.id}", use_container_width=True):
                        with factory() as session:
                            rec = session.get(Order, o.id)
                            rec.status = "REJECTED"
                            session.commit()
                        st.rerun()

    with adm_cms:
        with factory() as session:
            all_db_projects = session.query(Project).order_by(Project.id.desc()).all()
        proj_lookup = {f"✏️ Edit #{p.id}: {p.title}": p for p in all_db_projects}

        action_label = st.selectbox(
            "Choose Action (Create a new project or edit/delete an existing one)",
            ["➕ Create New Project"] + list(proj_lookup.keys()),
        )
        editing_proj = proj_lookup.get(action_label)
        fk = f"p_{editing_proj.id}" if editing_proj else "p_new"
        existing_mods = (editing_proj.vault_modules or {}) if editing_proj else {}

        if editing_proj:
            if st.button(f"🗑️ Permanently Delete '{editing_proj.title}'", type="secondary"):
                with factory() as session:
                    obj = session.get(Project, editing_proj.id)
                    session.delete(obj)
                    session.commit()
                st.success("Project deleted.")
                st.rerun()

        default_mod_keys = list(existing_mods.keys()) if editing_proj else ["bom", "manual"]
        chosen_modules = st.multiselect(
            "Step A — Pick ONLY the deliverables included in this project (fields update automatically below):",
            options=list(MODULE_LABELS.keys()),
            default=default_mod_keys,
            format_func=lambda k: MODULE_LABELS[k],
            key=f"mods_{fk}",
        )

        with st.form(f"cms_form_{fk}"):
            st.markdown("#### Step B — Public Storefront Details (Visible Before Payment)")
            title = st.text_input("Project Title *", value=editing_proj.title if editing_proj else "")

            grades = list(dict.fromkeys(GRADE_OPTIONS + ([editing_proj.grade_level] if editing_proj else [])))
            subjects = list(dict.fromkeys(SUBJECT_OPTIONS + ([editing_proj.subject] if editing_proj else [])))

            r1a, r1b = st.columns(2)
            grade_level = r1a.selectbox(
                "Grade Level",
                grades,
                index=grades.index(editing_proj.grade_level) if editing_proj else 0,
            )
            subject = r1b.selectbox(
                "Subject Category",
                subjects,
                index=subjects.index(editing_proj.subject) if editing_proj else 0,
            )

            r2a, r2b = st.columns(2)
            difficulty = r2a.selectbox(
                "Difficulty",
                DIFFICULTY_OPTIONS,
                index=DIFFICULTY_OPTIONS.index(editing_proj.difficulty)
                if (editing_proj and editing_proj.difficulty in DIFFICULTY_OPTIONS)
                else 0,
            )
            # Unrestricted custom pricing: set ₹0 for Free, ₹1 for test, or any custom amount
            price_inr = r2b.number_input(
                "Digital Blueprint Price (₹) — set 0 for Free",
                min_value=0.0,
                value=max(0.0, float(editing_proj.price_inr)) if editing_proj else 99.0,
                step=1.0,
            )

            r3a, r3b = st.columns(2)
            est_hw = r3a.text_input(
                "Estimated Hardware Build Cost",
                value=editing_proj.est_hardware_cost if editing_proj else "₹600 – ₹1,200",
            )
            expo_tags = r3b.text_input(
                "Target Competitions / Expos",
                value=editing_proj.expo_tags if editing_proj else "Science Exhibition, Inspire MANAK, Tech Fest",
            )

            short_brief = st.text_area(
                "Public Brief Description *",
                value=editing_proj.short_brief if editing_proj else "",
            )
            thumb_file = st.file_uploader(
                "Upload / Replace Cover Photo (Optional JPG/PNG)",
                type=["png", "jpg", "jpeg", "webp"],
            )

            st.divider()
            st.markdown("#### Step C — Locked Buyer Deliverables (Only Selected Modules Shown)")

            if "bom" in chosen_modules:
                st.markdown("**📦 Bill of Materials**")
                bom_md = st.text_area(
                    "Parts List (Markdown table or bullet list)",
                    value=existing_mods.get("bom", {}).get("markdown", ""),
                )

            if "manual" in chosen_modules:
                st.markdown("**📘 Build Manual & Step-by-Step Guidance**")
                manual_md = st.text_area(
                    "Assembly & Presentation Steps",
                    value=existing_mods.get("manual", {}).get("markdown", ""),
                )
                manual_pdf_file = st.file_uploader("Optional PDF Manual (under 2 MB)", type=["pdf"])
                manual_pdf_url = st.text_input(
                    "Or Google Drive Share Link for Large PDF Manual / 3D STL Files",
                    value=existing_mods.get("manual", {}).get("pdf_url", ""),
                )

            if "code" in chosen_modules:
                st.markdown("**💻 Source Code**")
                langs = ["cpp", "python", "c", "javascript"]
                cur_lang = existing_mods.get("code", {}).get("language", "cpp")
                code_lang = st.selectbox(
                    "Programming Language",
                    langs,
                    index=langs.index(cur_lang) if cur_lang in langs else 0,
                )
                code_src = st.text_area(
                    "Source Code",
                    height=180,
                    value=existing_mods.get("code", {}).get("source", ""),
                )
                code_repo = st.text_input(
                    "Optional GitHub / Drive Link (for multi-file software projects)",
                    value=existing_mods.get("code", {}).get("repo_url", ""),
                )

            if "circuit" in chosen_modules:
                st.markdown("**🔌 Circuit / Mechanical Technical Diagram**")
                circuit_file = st.file_uploader(
                    "Upload Diagram / Schematic Image (PNG/JPG)",
                    type=["png", "jpg", "jpeg", "webp"],
                )
                circuit_notes = st.text_area(
                    "Pin Connections or Technical Blueprint Notes",
                    value=existing_mods.get("circuit", {}).get("notes", ""),
                )

            if "troubleshooting" in chosen_modules:
                st.markdown("**🛠️ Troubleshooting & Viva Questions**")
                trouble_md = st.text_area(
                    "Common Fixes & Judge Q&A Tips",
                    value=existing_mods.get("troubleshooting", {}).get("markdown", ""),
                )

            if "videos" in chosen_modules:
                st.markdown("**🎬 Reference Videos**")
                videos_raw = st.text_area(
                    "One video per line formatted as: Video Title | https://youtu.be/...",
                    placeholder="Working Prototype Demo | https://youtu.be/abc123",
                    value=format_titled_links(existing_mods.get("videos", [])),
                )

            if "resources" in chosen_modules:
                st.markdown("**🔗 Articles, Websites & Datasheets**")
                resources_raw = st.text_area(
                    "One link per line formatted as: Article or Website Name | https://...",
                    placeholder="Sensor Datasheet | https://...",
                    value=format_titled_links(existing_mods.get("resources", [])),
                )

            save_label = "Save Changes to Project" if editing_proj else "Publish New Project"
            if st.form_submit_button(save_label, type="primary", use_container_width=True):
                if not (title.strip() and short_brief.strip() and chosen_modules):
                    st.error("Please enter a Title, Public Brief, and select at least one Deliverable module.")
                else:
                    new_vault = {}
                    pdf_err = ""

                    if "bom" in chosen_modules:
                        new_vault["bom"] = {"markdown": bom_md.strip()}
                    if "manual" in chosen_modules:
                        prev_man = existing_mods.get("manual", {})
                        pdf_b64, pdf_name = prev_man.get("pdf_b64", ""), prev_man.get("pdf_name", "")
                        if manual_pdf_file:
                            encoded_pdf, pdf_err = encode_uploaded_pdf(manual_pdf_file)
                            if not pdf_err:
                                pdf_b64, pdf_name = encoded_pdf, manual_pdf_file.name
                        new_vault["manual"] = {
                            "markdown": manual_md.strip(),
                            "pdf_url": manual_pdf_url.strip(),
                            "pdf_b64": pdf_b64,
                            "pdf_name": pdf_name,
                        }
                    if "code" in chosen_modules:
                        new_vault["code"] = {"language": code_lang, "source": code_src, "repo_url": code_repo.strip()}
                    if "circuit" in chosen_modules:
                        prev_diag = existing_mods.get("circuit", {}).get("diagram_data", "")
                        diag_data = encode_uploaded_image(circuit_file, max_px=1400) if circuit_file else prev_diag
                        new_vault["circuit"] = {"diagram_data": diag_data, "notes": circuit_notes.strip()}
                    if "troubleshooting" in chosen_modules:
                        new_vault["troubleshooting"] = {"markdown": trouble_md.strip()}
                    if "videos" in chosen_modules:
                        new_vault["videos"] = parse_titled_links(videos_raw)
                    if "resources" in chosen_modules:
                        new_vault["resources"] = parse_titled_links(resources_raw)

                    if pdf_err:
                        st.error(pdf_err)
                    else:
                        thumb_data = (
                            encode_uploaded_image(thumb_file)
                            if thumb_file
                            else (editing_proj.thumbnail_data if editing_proj else "")
                        )
                        with factory() as session:
                            target = session.get(Project, editing_proj.id) if editing_proj else Project()
                            target.title = title.strip()
                            target.grade_level = grade_level
                            target.subject = subject
                            target.difficulty = difficulty
                            target.price_inr = float(price_inr)
                            target.est_hardware_cost = est_hw.strip()
                            target.expo_tags = expo_tags.strip()
                            target.short_brief = short_brief.strip()
                            target.thumbnail_data = thumb_data
                            target.vault_modules = new_vault
                            if not editing_proj:
                                session.add(target)
                            session.commit()
                        st.success(f"Saved '{title}'! Check the Projects tab to preview it.")
                        st.rerun()
