import base64
from contextlib import contextmanager
import csv
import datetime as dt
import functools
import hmac
import html
import importlib
import inspect as _py_inspect
import io
from pathlib import Path
import re
import time
import uuid
from PIL import Image, ImageChops
import streamlit as st
from sqlalchemy.exc import IntegrityError

import db as _db_mod
import payments as _payments_mod

_REQUIRED_DB_NAMES = (
    "IST",
    "MODULE_LABELS",
    "Coupon",
    "Order",
    "Project",
    "clear_catalog_cache",
    "evaluate_coupon",
    "fetch_live_projects_by_ids",
    "fetch_public_catalog",
    "fetch_unlocked_projects_for_order",
    "get_secret",
    "get_session_factory",
    "search_and_filter_catalog",
)
if not all(hasattr(_db_mod, name) for name in _REQUIRED_DB_NAMES):
    _db_mod = importlib.reload(_db_mod)
    _missing = [name for name in _REQUIRED_DB_NAMES if not hasattr(_db_mod, name)]
    if _missing:
        st.error(
            f"`db.py` on GitHub is still on an older version (missing: {', '.join(_missing)}). "
            "Please commit the updated `db.py` file in your repository."
        )
        st.stop()

if (
    not hasattr(_payments_mod, "send_telegram_order_alert")
    or "has_screenshot" not in _py_inspect.signature(_payments_mod.send_telegram_order_alert).parameters
):
    _payments_mod = importlib.reload(_payments_mod)

from db import (
    IST,
    MODULE_LABELS,
    Coupon,
    Order,
    Project,
    clear_catalog_cache,
    evaluate_coupon,
    fetch_live_projects_by_ids,
    fetch_public_catalog,
    fetch_unlocked_projects_for_order,
    get_secret,
    get_session_factory,
    search_and_filter_catalog,
)
from payments import (
    build_project_kit_zip,
    build_upi_qr_and_link,
    decode_data_uri,
    encode_uploaded_image,
    encode_uploaded_pdf,
    send_telegram_order_alert,
    send_telegram_test_alert,
    send_unlock_email_if_configured,
)

# Brand configuration
STORE_NAME = get_secret("store_name", "Projectx").strip() or "Projectx"
STORE_TAGLINE = (
    get_secret("store_tagline", "Ready-to-Build Projects, Reports & Blueprints Across Every Domain").strip()
    or "Ready-to-Build Projects, Reports & Blueprints Across Every Domain"
)

# Admin security settings (10-minute inactivity timeout)
ADMIN_TIMEOUT_SECONDS = 10 * 60
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 60
CARDS_PER_PAGE = 12

GRADE_OPTIONS = [
    "School (Classes 6–10)",
    "Senior Secondary (Classes 11–12)",
    "Diploma & Polytechnic",
    "Undergraduate / Degree / B.Tech",
    "Postgraduate / MBA / Masters",
    "Open / Competition & Portfolio",
]

SUBJECT_OPTIONS = [
    "Software, Web & App Development",
    "AI, Data Science & Machine Learning",
    "Electronics, IoT & Robotics",
    "Mechanical, Civil & Core Engineering",
    "Business, MBA & Management",
    "Commerce, Finance & Economics",
    "Science, Bio, Agri & Environment",
    "Arts, Design, Media & Humanities",
    "School Working Models & Crafts",
]

DIFFICULTY_OPTIONS = ["Basic", "Intermediate", "Hard"]

SUBJECT_VISUALS = {
    "Software, Web & App Development": ("💻", "linear-gradient(135deg, #162A44 0%, #2563EB 100%)"),
    "AI, Data Science & Machine Learning": ("🧠", "linear-gradient(135deg, #312E81 0%, #7C3AED 100%)"),
    "AI & Computer Vision": ("🧠", "linear-gradient(135deg, #312E81 0%, #7C3AED 100%)"),
    "Electronics, IoT & Robotics": ("📡", "linear-gradient(135deg, #0F766E 0%, #14B8A6 100%)"),
    "Robotics": ("🤖", "linear-gradient(135deg, #162A44 0%, #3B82F6 100%)"),
    "IoT & Smart Systems": ("📡", "linear-gradient(135deg, #0F766E 0%, #14B8A6 100%)"),
    "Core Electronics": ("🔌", "linear-gradient(135deg, #1D4ED8 0%, #06B6D4 100%)"),
    "Mechanical, Civil & Core Engineering": ("⚙️", "linear-gradient(135deg, #926F25 0%, #C59F49 100%)"),
    "Mechanical & Physics": ("⚙️", "linear-gradient(135deg, #926F25 0%, #C59F49 100%)"),
    "Business, MBA & Management": ("📊", "linear-gradient(135deg, #162A44 0%, #334155 100%)"),
    "Commerce, Finance & Economics": ("💼", "linear-gradient(135deg, #065F46 0%, #10B981 100%)"),
    "Science, Bio, Agri & Environment": ("🌱", "linear-gradient(135deg, #047857 0%, #22C55E 100%)"),
    "Renewable Energy": ("☀️", "linear-gradient(135deg, #047857 0%, #10B981 100%)"),
    "Renewable Energy & IoT": ("☀️", "linear-gradient(135deg, #047857 0%, #10B981 100%)"),
    "Chemistry & Bio-STEM": ("🧬", "linear-gradient(135deg, #9D174D 0%, #EC4899 100%)"),
    "Arts, Design, Media & Humanities": ("🎨", "linear-gradient(135deg, #9D174D 0%, #F43F5E 100%)"),
    "School Working Models & Crafts": ("🔬", "linear-gradient(135deg, #182B49 0%, #0284C7 100%)"),
    "Aeromodelling & Drones": ("🛸", "linear-gradient(135deg, #334155 0%, #64748B 100%)"),
}


@functools.lru_cache(maxsize=1)
def load_brand_assets() -> tuple[str, str, Image.Image | str]:
    """Loads logo.png from the repo, auto-trims white padding, and extracts the owl icon."""
    base_dir = Path(__file__).resolve().parent
    candidates = [
        base_dir / "logo.png",
        base_dir / "Logo.png",
        base_dir / "logo.webp",
        base_dir / "logo.jpg",
        base_dir / "logo.jpeg",
        base_dir / "assets" / "logo.png",
    ]
    logo_path = next((p for p in candidates if p.is_file()), None)
    if not logo_path:
        return "", "", "🦉"

    try:
        raw_img = Image.open(logo_path).convert("RGBA")
        white_bg = Image.new("RGBA", raw_img.size, (255, 255, 255, 255))
        composited = Image.alpha_composite(white_bg, raw_img).convert("RGB")

        ref_white = Image.new("RGB", composited.size, (255, 255, 255))
        diff = ImageChops.difference(composited, ref_white)
        mask = diff.convert("L").point(lambda p: 255 if p > 14 else 0)
        bbox = mask.getbbox()
        if bbox:
            pad = 8
            left = max(0, bbox[0] - pad)
            top = max(0, bbox[1] - pad)
            right = min(composited.width, bbox[2] + pad)
            bottom = min(composited.height, bbox[3] + pad)
            trimmed = composited.crop((left, top, right, bottom))
            trimmed_mask = mask.crop((left, top, right, bottom))
        else:
            trimmed = composited
            trimmed_mask = mask

        tw, th = trimmed.size
        seen_ink = False
        split_x = None
        for x in range(0, int(tw * 0.48)):
            col_has_ink = trimmed_mask.crop((x, 0, x + 1, th)).getbbox() is not None
            if col_has_ink:
                seen_ink = True
            elif seen_ink and x > int(tw * 0.10):
                gap_end = min(tw, x + 4)
                if trimmed_mask.crop((x, 0, gap_end, th)).getbbox() is None:
                    split_x = x
                    break

        icon_crop = trimmed.crop((0, 0, split_x, th)) if split_x else trimmed
        side = max(icon_crop.width, icon_crop.height) + 12
        sq_icon = Image.new("RGB", (side, side), (255, 255, 255))
        sq_icon.paste(
            icon_crop,
            ((side - icon_crop.width) // 2, (side - icon_crop.height) // 2),
        )
        sq_icon.thumbnail((128, 128), Image.Resampling.LANCZOS)

        icon_buf = io.BytesIO()
        sq_icon.save(icon_buf, format="PNG", optimize=True)
        owl_b64 = f"data:image/png;base64,{base64.b64encode(icon_buf.getvalue()).decode('utf-8')}"

        target_h = 96
        if trimmed.height > target_h:
            ratio = target_h / float(trimmed.height)
            trimmed = trimmed.resize(
                (max(1, int(trimmed.width * ratio)), target_h),
                Image.Resampling.LANCZOS,
            )
        buf = io.BytesIO()
        trimmed.save(buf, format="PNG", optimize=True)
        lockup_b64 = f"data:image/png;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}"
        return lockup_b64, owl_b64, sq_icon
    except Exception:
        return "", "", "🦉"


BRAND_LOGO_URI, BRAND_OWL_URI, BRAND_FAVICON = load_brand_assets()


@contextmanager
def projectx_loader(title: str, subtitle: str = "Syncing schematics, codebases & project deliverables..."):
    """Renders an aesthetic Projectx blueprint loader card during database/vault operations."""
    slot = st.empty()
    emblem = (
        f'<img src="{BRAND_OWL_URI}" class="px-loader-owl" alt="owl" />'
        if BRAND_OWL_URI
        else '<span style="font-size:1.45rem;">🦉</span>'
    )
    slot.markdown(
        f"""
        <div class="px-inline-loader">
            <div class="px-loader-ring-wrap">
                <div class="px-loader-ring"></div>
                <div class="px-loader-center">{emblem}</div>
            </div>
            <div style="flex:1;">
                <div class="px-loader-title">{html.escape(title)}</div>
                <div class="px-loader-sub">{html.escape(subtitle)}</div>
                <div class="px-shimmer-track"><div class="px-shimmer-fill"></div></div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    try:
        yield
    finally:
        slot.empty()


def format_price(price: float) -> str:
    if price <= 0:
        return "FREE"
    if float(price).is_integer():
        return f"₹{int(price):,}"
    return f"₹{price:,.2f}"


def format_ist_timestamp(utc_dt: dt.datetime | None) -> str:
    if not utc_dt:
        return "—"
    aware_utc = utc_dt.replace(tzinfo=dt.timezone.utc) if utc_dt.tzinfo is None else utc_dt
    return aware_utc.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")


def is_secret_admin_url() -> bool:
    custom_key = get_secret("admin_route_key", "").strip()
    param_val = str(st.query_params.get("admin", "")).strip()
    if custom_key:
        return hmac.compare_digest(param_val, custom_key)
    return param_val.lower() in {"1", "true", "yes", "open"}


def build_orders_csv_bytes(orders_list: list[Order]) -> bytes:
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow([
        "Order ID",
        "Created At (IST)",
        "Status",
        "Buyer Name",
        "Buyer Email",
        "Buyer Phone",
        "Projects Purchased",
        "Coupon Code",
        "Discount (INR)",
        "Expected / Paid Amount (INR)",
        "12-Digit UTR / Reference",
        "Screenshot Attached",
        "Buyer Note",
        "Admin Verification Remark",
    ])
    for o in orders_list:
        writer.writerow([
            o.order_code,
            format_ist_timestamp(o.created_at),
            o.status,
            o.buyer_name,
            o.buyer_email,
            o.buyer_phone,
            " | ".join(o.project_titles or []),
            o.coupon_code or "",
            f"{float(o.discount_amount or 0.0):.2f}",
            f"{float(o.total_amount or 0.0):.2f}",
            o.utr_number,
            "Yes" if o.payment_screenshot else "No",
            o.payment_note or "",
            o.admin_remark or "",
        ])
    return buf.getvalue().encode("utf-8")


st.set_page_config(
    page_title=f"{STORE_NAME} | All-Domain Project Marketplace",
    page_icon=BRAND_FAVICON,
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    /* 1. Clear Streamlit top header cleanly */
    [data-testid="stAppViewBlockContainer"],
    [data-testid="stMain"] .block-container,
    .block-container {
        padding-top: 4.3rem !important;
        padding-bottom: 3rem !important;
        padding-left: 1.5rem !important;
        padding-right: 1.5rem !important;
        max-width: 1220px !important;
    }

    /* 2. Aesthetic Projectx Blueprint Splash Overlay (First Visit per Session) */
    @keyframes pxSplashDismiss {
        0%   { opacity: 1; visibility: visible; }
        74%  { opacity: 1; visibility: visible; transform: scale(1); }
        100% { opacity: 0; visibility: hidden; transform: scale(1.015); pointer-events: none; }
    }
    @keyframes pxOrbitSpin {
        0%   { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
    }
    @keyframes pxOrbitReverse {
        0%   { transform: rotate(360deg); }
        100% { transform: rotate(0deg); }
    }
    @keyframes pxProgressSweep {
        0%   { width: 8%; }
        55%  { width: 76%; }
        100% { width: 100%; }
    }
    @keyframes pxShimmerSlide {
        0%   { transform: translateX(-100%); }
        100% { transform: translateX(220%); }
    }
    @keyframes pxCardFadeUp {
        from { opacity: 0; transform: translateY(8px); }
        to   { opacity: 1; transform: translateY(0); }
    }

    .px-splash-overlay {
        position: fixed;
        inset: 0;
        z-index: 999999;
        display: flex;
        align-items: center;
        justify-content: center;
        background-color: #0E1B2E;
        background-image:
            radial-gradient(circle at 50% 42%, rgba(36, 64, 107, 0.55) 0%, rgba(14, 27, 46, 0.96) 72%),
            linear-gradient(rgba(184, 151, 71, 0.08) 1px, transparent 1px),
            linear-gradient(90deg, rgba(184, 151, 71, 0.08) 1px, transparent 1px);
        background-size: 100% 100%, 34px 34px, 34px 34px;
        animation: pxSplashDismiss 1.45s cubic-bezier(0.22, 1, 0.36, 1) forwards;
        pointer-events: none;
    }
    .px-splash-card {
        background: rgba(22, 42, 68, 0.86);
        backdrop-filter: blur(12px);
        border: 1px solid rgba(184, 151, 71, 0.42);
        border-radius: 22px;
        padding: 2rem 2.3rem;
        text-align: center;
        max-width: 410px;
        width: 88%;
        box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
    }
    .px-orbital-stage {
        position: relative;
        width: 88px;
        height: 88px;
        margin: 0 auto 1.05rem auto;
        display: flex;
        align-items: center;
        justify-content: center;
    }
    .px-ring-outer {
        position: absolute;
        inset: 0;
        border-radius: 50%;
        border: 2.5px dashed rgba(226, 192, 110, 0.7);
        animation: pxOrbitSpin 4.5s linear infinite;
    }
    .px-ring-inner {
        position: absolute;
        inset: 9px;
        border-radius: 50%;
        border: 2.5px solid transparent;
        border-top-color: #E2C06E;
        border-right-color: #60A5FA;
        animation: pxOrbitReverse 1.3s linear infinite;
    }
    .px-owl-badge {
        width: 52px;
        height: 52px;
        border-radius: 50%;
        background: #FFFFFF;
        display: flex;
        align-items: center;
        justify-content: center;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.25);
        overflow: hidden;
    }
    .px-owl-badge img {
        width: 42px;
        height: 42px;
        object-fit: contain;
    }
    .px-splash-title {
        color: #FFFFFF;
        font-size: 1.35rem;
        font-weight: 800;
        letter-spacing: 0.02em;
        margin: 0 0 0.3rem 0;
    }
    .px-splash-sub {
        color: #CBD5E1;
        font-size: 0.83rem;
        margin: 0 0 1rem 0;
    }
    .px-splash-bar-bg {
        height: 6px;
        width: 100%;
        background: rgba(255, 255, 255, 0.12);
        border-radius: 999px;
        overflow: hidden;
        margin-bottom: 0.65rem;
    }
    .px-splash-bar-fill {
        height: 100%;
        background: linear-gradient(90deg, #B89747 0%, #FDE68A 50%, #38BDF8 100%);
        border-radius: 999px;
        animation: pxProgressSweep 1.15s ease-out forwards;
    }
    .px-splash-tags {
        display: flex;
        justify-content: center;
        gap: 8px;
        flex-wrap: wrap;
        font-size: 0.71rem;
        color: #FDE68A;
        font-weight: 600;
    }

    /* 3. Inline Projectx Action Loader (Checkout & Vault Decryption) */
    .px-inline-loader {
        display: flex;
        align-items: center;
        gap: 1rem;
        background: linear-gradient(135deg, #102038 0%, #182B49 100%);
        border: 1px solid rgba(184, 151, 71, 0.48);
        border-radius: 14px;
        padding: 1rem 1.2rem;
        margin: 0.65rem 0;
        color: #FFFFFF;
        box-shadow: 0 8px 20px rgba(22, 42, 68, 0.16);
    }
    .px-loader-ring-wrap {
        position: relative;
        width: 50px;
        height: 50px;
        flex-shrink: 0;
        display: flex;
        align-items: center;
        justify-content: center;
    }
    .px-loader-ring {
        position: absolute;
        inset: 0;
        border-radius: 50%;
        border: 2.5px solid rgba(255, 255, 255, 0.14);
        border-top-color: #E2C06E;
        border-right-color: #38BDF8;
        animation: pxOrbitSpin 0.95s linear infinite;
    }
    .px-loader-center {
        width: 34px;
        height: 34px;
        border-radius: 50%;
        background: #FFFFFF;
        display: flex;
        align-items: center;
        justify-content: center;
        overflow: hidden;
    }
    .px-loader-owl {
        width: 28px;
        height: 28px;
        object-fit: contain;
    }
    .px-loader-title {
        font-size: 0.95rem;
        font-weight: 700;
        color: #FFFFFF;
        margin-bottom: 2px;
    }
    .px-loader-sub {
        font-size: 0.78rem;
        color: #CBD5E1;
        margin-bottom: 7px;
    }
    .px-shimmer-track {
        height: 5px;
        width: 100%;
        background: rgba(255, 255, 255, 0.14);
        border-radius: 999px;
        overflow: hidden;
        position: relative;
    }
    .px-shimmer-fill {
        width: 45%;
        height: 100%;
        border-radius: 999px;
        background: linear-gradient(90deg, transparent, #E2C06E, #38BDF8, transparent);
        animation: pxShimmerSlide 1.1s infinite linear;
    }

    /* 4. Top-left collapsed Left Menu button styled in Projectx Navy & Gold */
    [data-testid="stExpandSidebarButton"],
    [data-testid="stSidebarCollapsedControl"] button,
    [data-testid="collapsedControl"] button {
        width: auto !important;
        min-height: 38px !important;
        padding: 4px 14px !important;
        border-radius: 999px !important;
        background: #182B49 !important;
        color: #FFFFFF !important;
        border: 1px solid #243E66 !important;
        box-shadow: 0 3px 10px rgba(22, 42, 68, 0.18) !important;
        display: inline-flex !important;
        align-items: center !important;
        gap: 5px !important;
    }
    [data-testid="stExpandSidebarButton"]:hover,
    [data-testid="stSidebarCollapsedControl"] button:hover,
    [data-testid="collapsedControl"] button:hover {
        background: #243E66 !important;
        border-color: #B89747 !important;
    }
    [data-testid="stExpandSidebarButton"] svg,
    [data-testid="stSidebarCollapsedControl"] button svg,
    [data-testid="collapsedControl"] button svg {
        fill: #FFFFFF !important;
        color: #FFFFFF !important;
    }
    [data-testid="stExpandSidebarButton"]::after,
    [data-testid="stSidebarCollapsedControl"] button::after,
    [data-testid="collapsedControl"] button::after {
        content: "Menu";
        font-size: 0.84rem;
        font-weight: 700;
        color: #FFFFFF;
    }

    /* 5. Left Slide-Out Sidebar Styling */
    [data-testid="stSidebar"] {
        background-color: #FFFFFF !important;
        border-right: 1px solid #E2E8F0 !important;
    }
    [data-testid="stSidebar"] [data-testid="stButton"] button {
        justify-content: flex-start !important;
        text-align: left !important;
        padding: 0.55rem 0.9rem !important;
        border-radius: 10px !important;
        font-weight: 600 !important;
        min-height: 43px !important;
    }
    .sidebar-brand {
        padding: 0.25rem 0 0.85rem 0;
        border-bottom: 1px solid #E2E8F0;
        margin-bottom: 0.85rem;
    }
    .sidebar-logo-lockup {
        height: 38px;
        width: auto;
        max-width: 100%;
        object-fit: contain;
        display: block;
        margin-bottom: 6px;
    }
    .sidebar-brand-title { font-size: 1.2rem; font-weight: 800; color: #162A44; margin: 0; }
    .sidebar-brand-sub { font-size: 0.76rem; color: #64748B; margin: 2px 0 0 0; line-height: 1.35; }

    /* 6. Compact Top Brand Strip */
    .brand-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 0.6rem;
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 0.65rem 1.15rem;
        margin-bottom: 1rem;
        box-shadow: 0 1px 3px rgba(22, 42, 68, 0.05);
    }
    .brand-left { display: flex; align-items: center; gap: 0.8rem; flex-wrap: wrap; }
    .brand-logo-lockup { height: 40px; width: auto; object-fit: contain; display: block; }
    .brand-divider { width: 1px; height: 24px; background: #CBD5E1; display: inline-block; }
    .brand-logo-fallback {
        width: 38px; height: 38px; border-radius: 10px;
        background: linear-gradient(135deg, #162A44, #243E66);
        border: 1px solid #B89747;
        color: #FFFFFF; display: flex; align-items: center; justify-content: center;
        font-size: 1.2rem; flex-shrink: 0;
    }
    .brand-title { font-size: 1.12rem; font-weight: 800; color: #162A44; line-height: 1.15; margin: 0; }
    .brand-sub { font-size: 0.8rem; color: #64748B; margin: 0; }
    .menu-hint-chip {
        background: #F8FAFC; color: #162A44; border: 1px solid #CBD5E1;
        font-weight: 600; font-size: 0.78rem; padding: 5px 12px; border-radius: 999px;
    }

    /* 7. Hero & Smooth Animated Cards */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
        animation: pxCardFadeUp 0.26s ease-out;
    }
    div[data-testid="stVerticalBlockBorderWrapper"]:hover {
        border-color: rgba(184, 151, 71, 0.55) !important;
        box-shadow: 0 6px 18px rgba(22, 42, 68, 0.08);
    }

    .hero-box {
        background-color: #142642;
        background-image:
            radial-gradient(circle at 85% 20%, rgba(184, 151, 71, 0.20) 0%, transparent 45%),
            linear-gradient(135deg, #0F1D31 0%, #182B49 60%, #24406B 100%);
        color: #FFFFFF; padding: 1.95rem 2rem; border-radius: 18px; margin-bottom: 1rem;
        box-shadow: 0 8px 24px rgba(22, 42, 68, 0.14);
        border: 1px solid rgba(184, 151, 71, 0.28);
    }
    .hero-kicker {
        display: inline-block;
        background: rgba(184, 151, 71, 0.22);
        border: 1px solid rgba(226, 192, 110, 0.45);
        color: #FDE68A;
        font-size: 0.75rem; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase;
        padding: 4px 12px; border-radius: 999px; margin-bottom: 0.65rem;
    }
    .hero-title {
        color: #FFFFFF !important; font-size: clamp(1.35rem, 2.5vw, 2rem);
        font-weight: 800; line-height: 1.25; margin: 0 0 0.5rem 0;
    }
    .hero-desc {
        color: #E2E8F0; font-size: clamp(0.9rem, 1.35vw, 1.03rem);
        line-height: 1.55; margin: 0 0 0.95rem 0; max-width: 790px;
    }
    .hero-chips { display: flex; flex-wrap: wrap; gap: 8px; }
    .hero-chip {
        background: rgba(15, 29, 49, 0.52); border: 1px solid rgba(255, 255, 255, 0.18);
        color: #F8FAFC; font-size: 0.79rem; padding: 4px 11px; border-radius: 8px;
    }

    .card-banner {
        position: relative; height: 120px; border-radius: 12px; padding: 0.8rem 1rem;
        color: #FFFFFF; display: flex; flex-direction: column; justify-content: space-between;
        margin-bottom: 0.7rem; overflow: hidden;
    }
    .card-banner-top { display: flex; justify-content: space-between; align-items: center; }
    .card-icon { font-size: 1.9rem; line-height: 1; }
    .price-pill {
        background: #FFFFFF; color: #162A44; font-weight: 800; font-size: 0.92rem;
        padding: 4px 12px; border-radius: 999px; box-shadow: 0 2px 8px rgba(0, 0, 0, 0.16);
    }
    .card-banner-sub { font-size: 0.78rem; font-weight: 600; color: rgba(255, 255, 255, 0.92); }
    .photo-price-row {
        display: flex; justify-content: space-between; align-items: center;
        flex-wrap: wrap; gap: 6px; margin: 0.35rem 0 0.45rem 0;
    }
    .badge-pill {
        display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 0.74rem;
        font-weight: 600; margin-right: 5px; margin-bottom: 5px;
        background: #F1F5F9; color: #182B49; border: 1px solid #CBD5E1;
    }
    .diff-basic { background: #F0FDF4; color: #15803D; border-color: #BBF7D0; }
    .diff-intermediate { background: #FEF9E7; color: #926F25; border-color: #F3E0B0; }
    .diff-hard { background: #FEF2F2; color: #B91C1C; border-color: #FECACA; }

    .inc-pill {
        display: inline-block; padding: 2px 8px; border-radius: 6px; font-size: 0.72rem;
        font-weight: 500; margin-right: 5px; margin-bottom: 5px;
        background: #F8FAFC; color: #334155; border: 1px solid #E2E8F0;
    }
    .proj-title { font-size: 1.06rem; font-weight: 700; color: #162A44; line-height: 1.35; margin: 0.2rem 0 0.4rem 0; }
    .proj-brief { font-size: 0.87rem; color: #475569; line-height: 1.5; margin-bottom: 0.6rem; }
    .meta-strip {
        font-size: 0.77rem; color: #64748B; background: #F8FAFC; border-radius: 8px;
        padding: 6px 10px; margin: 0.35rem 0 0.65rem 0; border: 1px solid #F1F5F9;
    }
    .step-num {
        display: inline-block; background: #FEF9E7; color: #926F25; border: 1px solid #F3E0B0;
        font-weight: 800; font-size: 0.76rem; padding: 3px 9px; border-radius: 999px; margin-bottom: 0.35rem;
    }
    .exact-pay-guard {
        background: #FEF9E7;
        border: 1px solid #F3E0B0;
        color: #785A1A;
        border-radius: 10px;
        padding: 8px 11px;
        font-size: 0.8rem;
        font-weight: 600;
        margin-top: 0.45rem;
    }

    [data-testid="stImage"] img { border-radius: 10px; }

    @media (max-width: 768px) {
        [data-testid="stAppViewBlockContainer"],
        [data-testid="stMain"] .block-container,
        .block-container {
            padding-top: 4.05rem !important; padding-left: 0.8rem !important;
            padding-right: 0.8rem !important; padding-bottom: 2.2rem !important;
        }
        .brand-bar { padding: 0.55rem 0.85rem; }
        .brand-logo-lockup { height: 32px; }
        .brand-divider, .brand-sub { display: none; }
        .hero-box { padding: 1.3rem 1.15rem; border-radius: 14px; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# First-visit Projectx Blueprint Splash Overlay (pure CSS auto-dissolve, zero server latency)
if not st.session_state.get("px_splash_rendered"):
    st.session_state.px_splash_rendered = True
    owl_splash_html = (
        f'<img src="{BRAND_OWL_URI}" alt="{html.escape(STORE_NAME)}" />'
        if BRAND_OWL_URI
        else '<span style="font-size:1.8rem;">🦉</span>'
    )
    st.markdown(
        f"""
        <div class="px-splash-overlay">
            <div class="px-splash-card">
                <div class="px-orbital-stage">
                    <div class="px-ring-outer"></div>
                    <div class="px-ring-inner"></div>
                    <div class="px-owl-badge">{owl_splash_html}</div>
                </div>
                <p class="px-splash-title">{html.escape(STORE_NAME)} Workspace</p>
                <p class="px-splash-sub">Indexing Blueprints, Source Code, Schematics &amp; Reports...</p>
                <div class="px-splash-bar-bg"><div class="px-splash-bar-fill"></div></div>
                <div class="px-splash-tags">
                    <span>⚙️ Engineering</span> • <span>💻 Software &amp; AI</span> • <span>📊 MBA &amp; Research</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

# Session state initialization
if "cart" not in st.session_state:
    st.session_state.cart = {}
if "active_page" not in st.session_state:
    st.session_state.active_page = "Home"
if "pending_order_code" not in st.session_state:
    st.session_state.pending_order_code = None
if "applied_coupon_code" not in st.session_state:
    st.session_state.applied_coupon_code = ""
if "catalog_page_idx" not in st.session_state:
    st.session_state.catalog_page_idx = 0

if st.session_state.active_page in {"Downloads", "Unlock"}:
    st.session_state.active_page = "Access"


def switch_page(page_key: str):
    st.session_state.active_page = page_key


def logout_admin(redirect_home: bool = True):
    st.session_state.is_admin_authed = False
    st.session_state.pop("admin_last_active", None)
    st.session_state.pop("_admin_url_routed", None)
    st.query_params.clear()
    st.session_state._admin_logged_out_toast = True
    if redirect_home:
        switch_page("Home")


if st.session_state.get("is_admin_authed"):
    last_active = st.session_state.get("admin_last_active", time.time())
    if time.time() - last_active > ADMIN_TIMEOUT_SECONDS:
        st.session_state.is_admin_authed = False
        st.session_state.pop("admin_last_active", None)
        st.session_state.pop("_admin_url_routed", None)
        st.query_params.clear()
        st.session_state._admin_expired_notice = True
    else:
        st.session_state.admin_last_active = time.time()

url_triggers_admin = is_secret_admin_url()
admin_visible = bool(st.session_state.get("is_admin_authed") or url_triggers_admin)

if url_triggers_admin and not st.session_state.get("_admin_url_routed"):
    st.session_state._admin_url_routed = True
    st.session_state.active_page = "Admin"

if st.session_state.active_page == "Admin" and not admin_visible:
    st.session_state.active_page = "Home"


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


def render_brand_left_html() -> str:
    if BRAND_LOGO_URI:
        return (
            f'<div class="brand-left">'
            f'<img src="{BRAND_LOGO_URI}" alt="{html.escape(STORE_NAME)}" class="brand-logo-lockup" />'
            f'<span class="brand-divider"></span>'
            f'<p class="brand-sub">{html.escape(STORE_TAGLINE)}</p>'
            f"</div>"
        )
    return (
        f'<div class="brand-left">'
        f'<div class="brand-logo-fallback">🦉</div>'
        f"<div>"
        f'<p class="brand-title">{html.escape(STORE_NAME)}</p>'
        f'<p class="brand-sub">{html.escape(STORE_TAGLINE)}</p>'
        f"</div></div>"
    )


if st.session_state.pop("_admin_logged_out_toast", False):
    st.toast("Logged out securely.", icon="🔒")

if st.session_state.pop("_admin_expired_notice", False):
    st.warning("Session timed out after 10 minutes of inactivity.")

catalog = fetch_public_catalog()
catalog_by_id = {p["id"]: p for p in catalog}

if st.session_state.cart:
    st.session_state.cart = {
        pid: catalog_by_id[pid] for pid in list(st.session_state.cart.keys()) if pid in catalog_by_id
    }

cart_count = len(st.session_state.cart)
cart_sum = round(sum(float(i["price_inr"]) for i in st.session_state.cart.values()), 2)
active = st.session_state.active_page

# =====================================================================
# LEFT SLIDE-OUT SIDEBAR MENU (NO PUBLIC ADMIN TAB)
# =====================================================================
with st.sidebar:
    if BRAND_LOGO_URI:
        st.markdown(
            f"""
            <div class="sidebar-brand">
                <img src="{BRAND_LOGO_URI}" alt="{html.escape(STORE_NAME)}" class="sidebar-logo-lockup" />
                <p class="sidebar-brand-sub">{html.escape(STORE_TAGLINE)}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""
            <div class="sidebar-brand">
                <p class="sidebar-brand-title">🦉 {html.escape(STORE_NAME)}</p>
                <p class="sidebar-brand-sub">{html.escape(STORE_TAGLINE)}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    menu_items = [
        ("Home", "🏠  Home"),
        ("Projects", f"🧭  Explore Projects ({len(catalog)})"),
        ("Cart", f"🛒  Cart ({cart_count})" if cart_count == 0 else f"🛒  Cart ({cart_count} • {format_price(cart_sum)})"),
        ("Access", "🎓  Access My Projects"),
    ]

    for page_key, label in menu_items:
        is_curr = active == page_key
        if st.button(
            label,
            key=f"side_nav_{page_key}",
            type="primary" if is_curr else "secondary",
            use_container_width=True,
        ):
            switch_page(page_key)
            st.rerun()

    if admin_visible:
        st.divider()
        if st.button(
            "⚙️  Admin Panel",
            key="side_nav_admin",
            type="primary" if active == "Admin" else "secondary",
            use_container_width=True,
        ):
            switch_page("Admin")
            st.rerun()
        if st.session_state.get("is_admin_authed"):
            if st.button("🚪  Logout Admin", key="side_logout_admin", use_container_width=True):
                logout_admin(redirect_home=True)
                st.rerun()

    st.divider()
    st.caption(
        f"💡 **{html.escape(STORE_NAME)}:** Browse projects across any domain, pay the exact amount via UPI QR, "
        "and open your verified deliverables in **Access My Projects**."
    )

# =====================================================================
# COMPACT TOP BRAND HEADER
# =====================================================================
brand_left_markup = render_brand_left_html()

if cart_count > 0 and active != "Cart":
    hdr_l, hdr_r = st.columns([3.8, 1.2])
    with hdr_l:
        st.markdown(
            f'<div class="brand-bar" style="margin-bottom:0.4rem;">{brand_left_markup}</div>',
            unsafe_allow_html=True,
        )
    with hdr_r:
        if st.button(
            f"🛒 Checkout ({cart_count} • {format_price(cart_sum)})",
            type="primary",
            use_container_width=True,
        ):
            switch_page("Cart")
            st.rerun()
else:
    st.markdown(
        f"""
        <div class="brand-bar">
            {brand_left_markup}
            <div class="menu-hint-chip">☰ Open top-left Menu to navigate</div>
        </div>
        """,
        unsafe_allow_html=True,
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
    c1.metric("Project Package Price", price_txt)
    c2.metric("Est. Build / Material Cost", proj["est_hardware_cost"])
    st.caption(f"🏆 **Ideal For:** {proj['expo_tags']}")

    bullets = "\n".join(f"- ✅ **{b}**" for b in proj["included_badges"])
    st.info(f"🔒 **Unlocked in Access My Projects after verification:**\n{bullets}")

    if proj["id"] in st.session_state.cart:
        m1, m2 = st.columns(2)
        if m1.button("Go to Cart & Checkout →", type="primary", use_container_width=True):
            switch_page("Cart")
            st.rerun()
        if m2.button("Remove from Cart", use_container_width=True):
            del st.session_state.cart[proj["id"]]
            st.toast("Removed from cart.")
            st.rerun()
    else:
        if st.button(f"Add to Cart — {price_txt}", type="primary", use_container_width=True):
            st.session_state.cart[proj["id"]] = proj
            st.toast(f"Added '{proj['title'][:32]}...' to cart!", icon="🛒")
            st.rerun()


def render_project_card(proj: dict, key_prefix: str):
    icon, grad = SUBJECT_VISUALS.get(
        proj["subject"], ("🦉", "linear-gradient(135deg, #162A44 0%, #24406B 100%)")
    )
    d_cls = diff_badge_class(proj["difficulty"])
    img_src = decode_data_uri(proj.get("thumbnail_data", ""))
    price_txt = format_price(proj["price_inr"])

    hw_val = proj["est_hardware_cost"] or "—"
    is_digital = any(w in hw_val.lower() for w in ["digital", "software", "₹0", "report", "n/a", "none"])
    cost_label = f"💻 Format: <b>{html.escape(hw_val)}</b>" if is_digital else f"🛠️ Est. Build Cost: <b>{html.escape(hw_val)}</b>"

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
                    <span class="price-pill" style="background:#F1F5F9; color:#182B49; box-shadow:none; border:1px solid #CBD5E1;">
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
                    <div class="card-banner-sub">{html.escape(proj['subject'])}</div>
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
        if len(brief_txt) > 150:
            brief_txt = brief_txt[:147].rstrip() + "..."

        inc_html = "".join(f"<span class='inc-pill'>🔒 {html.escape(b)}</span>" for b in proj["included_badges"])
        st.markdown(
            f"""
            <div class="proj-title">{html.escape(proj['title'])}</div>
            <div class="proj-brief">{html.escape(brief_txt)}</div>
            <div>{inc_html}</div>
            <div class="meta-strip">
                {cost_label}<br>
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
                st.toast("Removed from cart.")
                st.rerun()
        else:
            if b2.button(
                f"Add • {price_txt}",
                key=f"{key_prefix}_add_{proj['id']}",
                type="primary",
                use_container_width=True,
            ):
                st.session_state.cart[proj["id"]] = proj
                st.toast("Added to cart!", icon="🛒")
                st.rerun()


# =====================================================================
# 1. HOME PAGE
# =====================================================================
if active == "Home":
    st.markdown(
        f"""
        <div class="hero-box">
            <div class="hero-kicker">🎓 {html.escape(STORE_NAME)} • All-Domain Project Marketplace</div>
            <h1 class="hero-title">Complete Projects, Working Models &amp; Blueprints Across Every Domain</h1>
            <p class="hero-desc">
                Discover ready-to-build projects across Software &amp; AI, Electronics &amp; IoT, Core Engineering,
                MBA &amp; Business, Commerce, Science, Arts, and School Exhibitions — complete with manuals, code,
                reports, diagrams, and viva guides.
            </p>
            <div class="hero-chips">
                <span class="hero-chip">💻 Tech, Business, Science &amp; Arts</span>
                <span class="hero-chip">🎓 School to Postgraduate</span>
                <span class="hero-chip">⚡ Verified UPI QR Checkout</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("home_quick_search_form"):
        hs1, hs2 = st.columns([3.5, 1.1])
        home_kw = hs1.text_input(
            "Quick Project Search",
            placeholder="Search any topic, domain, or keyword (e.g., AI, MBA Finance, Solar, Python, School Model)...",
            label_visibility="collapsed",
        )
        if hs2.form_submit_button("🔍 Find Projects", type="primary", use_container_width=True):
            st.session_state.preset_search = home_kw.strip()
            st.session_state.catalog_page_idx = 0
            switch_page("Projects")
            st.rerun()

    cta1, cta2 = st.columns(2)
    if cta1.button("🧭 Explore Full Project Catalog →", use_container_width=True):
        switch_page("Projects")
        st.rerun()
    if cta2.button("🎓 Already Paid? Access My Projects", use_container_width=True):
        switch_page("Access")
        st.rerun()

    st.markdown("#### Browse by Academic / Audience Level")
    lvl_cols = st.columns(3)
    level_cards = [
        ("🎒 School & Exhibitions", "Working science models, crafts, Inspire MANAK & Olympiad builds", "School"),
        ("🎓 Degree, B.Tech & Diploma", "Software apps, AI/ML, IoT, mechanical prototypes & mini/final projects", "Undergraduate"),
        ("📊 MBA, Commerce & Research", "Business case studies, financial models, datasets, reports & presentations", "MBA"),
    ]
    for col, (l_title, l_desc, l_keyword) in zip(lvl_cols, level_cards):
        with col:
            with st.container(border=True):
                st.markdown(f"**{l_title}**")
                st.caption(l_desc)
                if st.button(f"Explore {l_keyword} →", key=f"jmp_{l_keyword}", use_container_width=True):
                    st.session_state.preset_search = l_keyword
                    st.session_state.catalog_page_idx = 0
                    switch_page("Projects")
                    st.rerun()

    st.markdown("#### How It Works")
    s1, s2, s3 = st.columns(3)
    with s1:
        with st.container(border=True):
            st.markdown("<span class='step-num'>STEP 01</span>", unsafe_allow_html=True)
            st.markdown("**Search Any Keyword or Domain**")
            st.caption("Find projects by topic, skill level, stream, or competition and check the included deliverables.")
    with s2:
        with st.container(border=True):
            st.markdown("<span class='step-num'>STEP 02</span>", unsafe_allow_html=True)
            st.markdown("**Pay Exact Amount via UPI QR**")
            st.caption("Scan the exact-amount UPI QR, optionally attach your payment screenshot, and submit your 12-digit UTR.")
    with s3:
        with st.container(border=True):
            st.markdown("<span class='step-num'>STEP 03</span>", unsafe_allow_html=True)
            st.markdown("**Open Access My Projects**")
            st.caption("Once amount & UTR verification succeeds, download your complete guides, code, diagrams, and videos.")

    if catalog:
        st.markdown("#### Latest Featured Projects")
        feat_items = catalog[:3]
        cols = st.columns(len(feat_items))
        for idx, proj in enumerate(feat_items):
            with cols[idx]:
                render_project_card(proj, key_prefix="home")

# =====================================================================
# 2. EXPLORE PROJECTS PAGE (FAST FRAGMENT + SMART KEYWORD SEARCH)
# =====================================================================
elif active == "Projects":
    st.subheader("🧭 Explore Projects")

    @st.fragment
    def render_fast_catalog_explorer():
        all_grades = sorted({p["grade_level"] for p in catalog})
        all_subjects = sorted({p["subject"] for p in catalog})

        if "preset_search" in st.session_state:
            st.session_state.cat_search_box = st.session_state.pop("preset_search")

        with st.container(border=True):
            r1_c1, r1_c2 = st.columns([2.3, 1])
            search_q = r1_c1.text_input(
                "Smart Keyword Search (supports topics, synonyms & typos)",
                key="cat_search_box",
                placeholder="Try 'solar arduino', 'mba finance', 'python web', 'hydraulic', 'free'...",
            )
            sort_options = ["Best Match / Newest", "Price: Low to High", "Price: High to Low"]
            sort_by = r1_c2.selectbox("Sort By", sort_options, key="cat_sort_box")

            r2_c1, r2_c2, r2_c3 = st.columns(3)
            sel_grades = r2_c1.multiselect("Level / Audience", all_grades, key="cat_grades_box")
            sel_subjects = r2_c2.multiselect("Domain / Category", all_subjects, key="cat_subj_box")
            sel_diffs = r2_c3.multiselect("Complexity", DIFFICULTY_OPTIONS, key="cat_diff_box")

            if search_q or sel_grades or sel_subjects or sel_diffs:
                if st.button("✕ Clear All Search & Filters", key="btn_clear_filters"):
                    st.session_state.cat_search_box = ""
                    st.session_state.cat_grades_box = []
                    st.session_state.cat_subj_box = []
                    st.session_state.cat_diff_box = []
                    st.session_state.catalog_page_idx = 0
                    st.rerun(scope="fragment")

        filtered = search_and_filter_catalog(
            catalog=catalog,
            search_q=search_q,
            sel_grades=sel_grades,
            sel_subjects=sel_subjects,
            sel_diffs=sel_diffs,
            sort_by=sort_by,
        )

        total_matches = len(filtered)
        max_page = max(0, (total_matches - 1) // CARDS_PER_PAGE)
        curr_page = min(st.session_state.get("catalog_page_idx", 0), max_page)
        st.session_state.catalog_page_idx = curr_page

        if search_q.strip():
            st.caption(f"🔍 Found **{total_matches}** matching project(s) for **'{search_q.strip()}'**")
        else:
            st.caption(f"Showing **{total_matches}** project(s)")

        if not filtered:
            with st.container(border=True):
                st.info(
                    "No exact matches found for those filters. Try a broader keyword (e.g., 'IoT', 'Business', 'Python', 'School') "
                    "or clear one of the category dropdowns above."
                )
        else:
            start_i = curr_page * CARDS_PER_PAGE
            page_slice = filtered[start_i : start_i + CARDS_PER_PAGE]

            for row_start in range(0, len(page_slice), 2):
                cols = st.columns(2)
                for offset, proj in enumerate(page_slice[row_start : row_start + 2]):
                    with cols[offset]:
                        render_project_card(proj, key_prefix="cat")

            if total_matches > CARDS_PER_PAGE:
                p_prev, p_info, p_next = st.columns([1, 2, 1])
                if p_prev.button("← Previous Page", disabled=(curr_page == 0), use_container_width=True):
                    st.session_state.catalog_page_idx = curr_page - 1
                    st.rerun(scope="fragment")
                p_info.markdown(
                    f"<div style='text-align:center;padding-top:8px;color:#475569;font-size:0.9rem;'>"
                    f"Page <b>{curr_page + 1}</b> of <b>{max_page + 1}</b></div>",
                    unsafe_allow_html=True,
                )
                if p_next.button("Next Page →", disabled=(curr_page >= max_page), use_container_width=True):
                    st.session_state.catalog_page_idx = curr_page + 1
                    st.rerun(scope="fragment")

    render_fast_catalog_explorer()

# =====================================================================
# 3. CART & HARDENED CHECKOUT (EXACT-AMOUNT GUARD + SCREENSHOT UPLOAD)
# =====================================================================
elif active == "Cart":
    st.subheader("🛒 Your Cart & Direct UPI Checkout")

    if st.session_state.cart:
        live_rows = fetch_live_projects_by_ids(list(st.session_state.cart.keys()))
        st.session_state.cart = {p["id"]: p for p in live_rows}

    if not st.session_state.cart:
        st.session_state.applied_coupon_code = ""
        with st.container(border=True):
            st.info("Your cart is empty right now. Explore the catalog and add one or more projects.")
            if st.button("🧭 Explore Projects →", type="primary"):
                switch_page("Projects")
                st.rerun()
    else:
        if not st.session_state.pending_order_code:
            st.session_state.pending_order_code = f"PRJX-{uuid.uuid4().hex[:6].upper()}"

        order_code = st.session_state.pending_order_code
        cart_items = list(st.session_state.cart.values())
        subtotal_inr = round(sum(float(i["price_inr"]) for i in cart_items), 2)

        active_coupon_code = st.session_state.get("applied_coupon_code", "")
        discount_inr = 0.0
        coupon_feedback = None
        if active_coupon_code and subtotal_inr > 0:
            coupon_eval = evaluate_coupon(active_coupon_code, subtotal_inr)
            if coupon_eval["valid"]:
                discount_inr = coupon_eval["discount"]
                coupon_feedback = ("success", coupon_eval["message"])
            else:
                st.session_state.applied_coupon_code = ""
                active_coupon_code = ""
                coupon_feedback = ("warning", coupon_eval["message"])

        final_inr = round(max(0.0, subtotal_inr - discount_inr), 2)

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

            if subtotal_inr > 0:
                with st.container(border=True):
                    st.markdown("**🏷️ Have a Promo or Institution Coupon Code?**")
                    cp1, cp2 = st.columns([2.2, 1])
                    entered_code = cp1.text_input(
                        "Coupon Code",
                        value=active_coupon_code,
                        placeholder="e.g., EXPO20",
                        label_visibility="collapsed",
                    )
                    if active_coupon_code:
                        if cp2.button("Remove Coupon", use_container_width=True):
                            st.session_state.applied_coupon_code = ""
                            st.rerun()
                    else:
                        if cp2.button("Apply Coupon", use_container_width=True):
                            res = evaluate_coupon(entered_code, subtotal_inr)
                            if res["valid"]:
                                st.session_state.applied_coupon_code = res["code"]
                                st.rerun()
                            else:
                                st.error(res["message"])

                    if coupon_feedback:
                        kind, msg = coupon_feedback
                        if kind == "success":
                            st.success(msg)
                        else:
                            st.warning(msg)

            with st.container(border=True):
                if discount_inr > 0:
                    st.write(f"Subtotal: `₹{subtotal_inr:,.2f}`")
                    st.write(f"Coupon (`{active_coupon_code}`): `- ₹{discount_inr:,.2f}`")
                st.metric("Final Payable Amount", "FREE (₹0)" if final_inr <= 0 else f"₹{final_inr:,.2f}")
                st.caption(f"Order Reference ID: `{order_code}`")

        with right_col:
            if final_inr <= 0:
                st.markdown("#### 2. Instant Free Access")
                with st.form("free_claim_form"):
                    st.caption("No payment required. Enter your details below to open your project files immediately:")
                    buyer_name = st.text_input("Your Full Name *")
                    buyer_email = st.text_input("Email Address (used to access your projects) *")
                    buyer_phone = st.text_input("WhatsApp / Phone Number *")

                    if st.form_submit_button("🎓 Claim & Access My Projects", type="primary", use_container_width=True):
                        clean_email = buyer_email.strip().lower()
                        if not (buyer_name.strip() and "@" in clean_email and len(buyer_phone.strip()) >= 8):
                            st.error("Please fill in your full name, a valid email address, and phone number.")
                        else:
                            with projectx_loader("Preparing Your Free Projectx Package..."):
                                requested_ids = [i["id"] for i in cart_items]
                                factory = get_session_factory()
                                with factory() as session:
                                    db_projs = session.query(Project).filter(Project.id.in_(requested_ids)).all()
                                    if len(db_projs) != len(requested_ids):
                                        clear_catalog_cache()
                                        st.error("One of the items in your cart was updated. Refreshing...")
                                        st.rerun()

                                    srv_sub = round(sum(float(p.price_inr) for p in db_projs), 2)
                                    srv_disc = 0.0
                                    used_code = ""
                                    if active_coupon_code and srv_sub > 0:
                                        c_chk = evaluate_coupon(active_coupon_code, srv_sub, session=session)
                                        if not c_chk["valid"]:
                                            st.error(c_chk["message"])
                                            st.session_state.applied_coupon_code = ""
                                            st.stop()
                                        srv_disc = c_chk["discount"]
                                        used_code = c_chk["code"]
                                        c_obj = session.get(Coupon, c_chk["coupon_id"])
                                        if c_obj:
                                            c_obj.used_count = int(c_obj.used_count or 0) + 1

                                    srv_final = round(max(0.0, srv_sub - srv_disc), 2)
                                    if srv_final > 0.0:
                                        clear_catalog_cache()
                                        st.warning("Cart price updated on server. Please review the new total.")
                                        st.rerun()

                                    titles_list = [p.title for p in db_projs]
                                    free_utr = f"FREE-{order_code}"
                                    session.add(
                                        Order(
                                            order_code=order_code,
                                            buyer_name=buyer_name.strip(),
                                            buyer_email=clean_email,
                                            buyer_phone=buyer_phone.strip(),
                                            project_ids=[p.id for p in db_projs],
                                            project_titles=titles_list,
                                            total_amount=0.0,
                                            coupon_code=used_code,
                                            discount_amount=srv_disc,
                                            utr_number=free_utr,
                                            payment_note="Free Project Claim" + (f" ({used_code})" if used_code else ""),
                                            status="APPROVED",
                                        )
                                    )
                                    session.commit()

                                send_telegram_order_alert(
                                    order_code=order_code,
                                    buyer_name=buyer_name.strip(),
                                    buyer_email=clean_email,
                                    buyer_phone=buyer_phone.strip(),
                                    project_titles=titles_list,
                                    total_amount=0.0,
                                    utr_number=free_utr,
                                    coupon_code=used_code,
                                    discount_amount=srv_disc,
                                    payment_note="Auto-approved Free Order",
                                )
                            st.session_state.last_submitted_order = (order_code, clean_email)
                            st.session_state.cart = {}
                            st.session_state.applied_coupon_code = ""
                            st.session_state.pending_order_code = None
                            switch_page("Access")
                            st.rerun()
            else:
                st.markdown("#### 2. Pay Exact Amount via UPI QR & Submit UTR")
                active_upi_id = get_secret("upi_id", "yourupiid@okaxis").strip()
                if active_upi_id == "yourupiid@okaxis":
                    st.warning("Demo UPI ID (`yourupiid@okaxis`) is active. Add your real `upi_id` in Streamlit Secrets.")

                qr_png, _ = build_upi_qr_and_link(final_inr, order_code)
                with st.container(border=True):
                    st.markdown(
                        f"**Scan & Pay Exact Amount:** `₹{final_inr:,.2f}`  |  **Ref:** `{order_code}`"
                    )
                    qc1, qc2, qc3 = st.columns([0.35, 1.3, 0.35])
                    with qc2:
                        st.image(qr_png, caption=f"UPI QR • ₹{final_inr:,.2f} • {order_code}", use_container_width=True)

                    st.download_button(
                        "⬇️ Save QR Image (Scan from Gallery on Mobile)",
                        data=qr_png,
                        file_name=f"{order_code}_UPI_QR.png",
                        mime="image/png",
                        use_container_width=True,
                    )
                    st.caption("**Or tap the copy icon to pay directly via UPI ID in PhonePe / GPay / Paytm:**")
                    st.code(active_upi_id, language=None)
                    st.caption(
                        "📱 **Paying on the same phone?** Tap **Save QR Image**, open PhonePe/GPay → **Scan any QR** → "
                        f"**Gallery icon**, and pick the saved QR (or paste the UPI ID above and send **₹{final_inr:,.2f}**)."
                    )
                    st.markdown(
                        f"""
                        <div class="exact-pay-guard">
                            🛡️ <b>Amount &amp; UTR Verification:</b> Both your 12-digit UTR and exact credit of
                            <b>₹{final_inr:,.2f}</b> are verified before unlocking. Partial or short transfers remain on hold.
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

                with st.form("utr_submit_form"):
                    buyer_name = st.text_input("Your Full Name *")
                    buyer_email = st.text_input("Email Address (used in Access My Projects) *")
                    buyer_phone = st.text_input("WhatsApp / Phone Number *")
                    utr_number = st.text_input("12-Digit UPI UTR / Reference Number *", placeholder="e.g., 435618294012")
                    payment_ss = st.file_uploader(
                        "Upload UPI Payment Screenshot (Optional — speeds up verification)",
                        type=["png", "jpg", "jpeg", "webp"],
                    )
                    payment_note = st.text_input("UPI App Used / Optional Note", placeholder="e.g., Paid via GPay")

                    if st.form_submit_button("✅ Submit Payment for Verification", type="primary", use_container_width=True):
                        clean_utr = utr_number.strip()
                        clean_email = buyer_email.strip().lower()
                        if not (buyer_name.strip() and "@" in clean_email and len(buyer_phone.strip()) >= 8):
                            st.error("Please fill in your full name, a valid email address, and phone number.")
                        elif not re.fullmatch(r"[A-Za-z0-9]{10,22}", clean_utr):
                            st.error("Please enter a valid 12-digit alphanumeric UPI UTR / Transaction ID.")
                        else:
                            requested_ids = [i["id"] for i in cart_items]
                            factory = get_session_factory()
                            try:
                                with projectx_loader(
                                    "Recording Your Order & Notifying Verification Desk...",
                                    "Validating live cart total, encoding receipt & registering UTR...",
                                ):
                                    ss_data = encode_uploaded_image(payment_ss, max_px=950, quality=76) if payment_ss else ""
                                    with factory() as session:
                                        db_projs = session.query(Project).filter(Project.id.in_(requested_ids)).all()
                                        if len(db_projs) != len(requested_ids):
                                            clear_catalog_cache()
                                            st.error("A project in your cart was updated. Refreshing cart...")
                                            st.rerun()

                                        srv_sub = round(sum(float(p.price_inr) for p in db_projs), 2)
                                        srv_disc = 0.0
                                        used_code = ""
                                        if active_coupon_code:
                                            c_chk = evaluate_coupon(active_coupon_code, srv_sub, session=session)
                                            if not c_chk["valid"]:
                                                st.error(c_chk["message"])
                                                st.session_state.applied_coupon_code = ""
                                                st.stop()
                                            srv_disc = c_chk["discount"]
                                            used_code = c_chk["code"]
                                            c_obj = session.get(Coupon, c_chk["coupon_id"])
                                            if c_obj:
                                                c_obj.used_count = int(c_obj.used_count or 0) + 1

                                        srv_final = round(max(0.0, srv_sub - srv_disc), 2)
                                        if abs(srv_final - final_inr) > 0.01:
                                            clear_catalog_cache()
                                            st.warning("Project pricing changed while your cart was open. Please review the updated total.")
                                            st.rerun()

                                        titles_list = [p.title for p in db_projs]
                                        session.add(
                                            Order(
                                                order_code=order_code,
                                                buyer_name=buyer_name.strip(),
                                                buyer_email=clean_email,
                                                buyer_phone=buyer_phone.strip(),
                                                project_ids=[p.id for p in db_projs],
                                                project_titles=titles_list,
                                                total_amount=srv_final,
                                                coupon_code=used_code,
                                                discount_amount=srv_disc,
                                                utr_number=clean_utr,
                                                payment_note=payment_note.strip(),
                                                payment_screenshot=ss_data,
                                                status="PENDING",
                                            )
                                        )
                                        session.commit()

                                    send_telegram_order_alert(
                                        order_code=order_code,
                                        buyer_name=buyer_name.strip(),
                                        buyer_email=clean_email,
                                        buyer_phone=buyer_phone.strip(),
                                        project_titles=titles_list,
                                        total_amount=srv_final,
                                        utr_number=clean_utr,
                                        coupon_code=used_code,
                                        discount_amount=srv_disc,
                                        payment_note=payment_note.strip(),
                                        has_screenshot=bool(ss_data),
                                    )

                                st.session_state.last_submitted_order = (order_code, clean_email)
                                st.session_state.cart = {}
                                st.session_state.applied_coupon_code = ""
                                st.session_state.pending_order_code = None
                                switch_page("Access")
                                st.rerun()
                            except IntegrityError:
                                st.error(
                                    "This UTR number was already submitted. Check your status in Access My Projects using Email + UTR."
                                )

# =====================================================================
# 4. ACCESS MY PROJECTS (BUYER DELIVERY VAULT + DISCREPANCY REMARKS)
# =====================================================================
elif active == "Access":
    st.subheader("🎓 Access My Projects")
    def_code, def_email = st.session_state.get("last_submitted_order", ("", ""))
    if def_code:
        st.success(
            f"Order **{def_code}** recorded! Save your Order ID (`{def_code}`). "
            "You can also open your project files anytime using your **Registered Email + 12-Digit UPI UTR**."
        )

    with st.container(border=True):
        unlock_mode = st.radio(
            "Find your purchased projects using:",
            ["🔑 Order ID + Registered Email", "🆘 Forgot Order ID? Use 12-Digit UPI UTR + Email"],
            horizontal=True,
        )

        u1, u2 = st.columns(2)
        if unlock_mode.startswith("🔑"):
            lookup_code = u1.text_input("Order ID", value=def_code, placeholder="e.g., PRJX-A1B2C3")
            lookup_utr = ""
        else:
            lookup_code = ""
            lookup_utr = u1.text_input("12-Digit UPI UTR / Reference Number", placeholder="e.g., 435618294012")

        lookup_email = u2.text_input("Registered Email Address", value=def_email, placeholder="you@example.com")
        check_btn = st.button("🎓 Access My Projects", type="primary", use_container_width=True)

    has_query = bool(lookup_email.strip() and (lookup_code.strip() or lookup_utr.strip()))
    if check_btn or (def_code and has_query):
        if not has_query:
            st.error("Please enter both your Registered Email and your Order ID (or 12-Digit UTR).")
        else:
            with projectx_loader("Unlocking Projectx Vault...", "Verifying payment status & assembling deliverables..."):
                order, unlocked_projects = fetch_unlocked_projects_for_order(
                    buyer_email=lookup_email,
                    order_code=lookup_code,
                    utr_number=lookup_utr,
                )

            if not order:
                st.error("No matching order found. Double-check your Registered Email and Order ID / 12-Digit UTR.")
            elif order.status == "PENDING":
                st.warning(
                    f"⏳ **Order ID: `{order.order_code}`** (UTR: `{order.utr_number}`, Expected Amount: `₹{order.total_amount:,.2f}`) "
                    "is awaiting amount & UTR verification. Refresh this page shortly after approval."
                )
                if order.admin_remark:
                    st.info(f"📋 **Verification Desk Note:** {order.admin_remark}")
            elif order.status == "REJECTED":
                reason_line = (
                    f"\n\n📋 **Reason / Verification Note:** {order.admin_remark}"
                    if order.admin_remark
                    else ""
                )
                st.error(
                    f"Order **`{order.order_code}`** (Expected: `₹{order.total_amount:,.2f}`, UTR: `{order.utr_number}`) "
                    f"was not approved.{reason_line}"
                )
            else:
                st.success(
                    f"✅ Verified! **Order ID: `{order.order_code}`** — Showing {len(unlocked_projects)} project package(s) for **{order.buyer_name}**."
                )
                if order.admin_remark:
                    st.info(f"📋 **Note from {STORE_NAME}:** {order.admin_remark}")

                for proj in unlocked_projects:
                    mods = proj.vault_modules or {}
                    active_keys = [k for k in MODULE_LABELS if k in mods]

                    with st.container(border=True):
                        h1, h2 = st.columns([2.6, 1.2])
                        h1.markdown(f"### {proj.title}")
                        h2.download_button(
                            "⬇ Download All Files (.zip)",
                            data=build_project_kit_zip(proj),
                            file_name=f"Projectx_Package_{proj.id}.zip",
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
                                                f"📄 Download {data.get('pdf_name') or 'Project_Manual.pdf'}",
                                                data=decode_data_uri(data["pdf_b64"]),
                                                file_name=data.get("pdf_name") or "Project_Manual.pdf",
                                                mime="application/pdf",
                                                key=f"pdf_{proj.id}",
                                            )
                                        if data.get("pdf_url"):
                                            st.link_button("📂 Open Full Report / CAD / Drive Folder", data["pdf_url"])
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
# 5. PRIVATE ADMIN PANEL (ONLY ACCESSIBLE VIA ?admin=1 OR SECRET KEY)
# =====================================================================
elif active == "Admin" and admin_visible:
    expected_pwd = get_secret("admin_password", "").strip()

    if not st.session_state.get("is_admin_authed"):
        _, login_col, _ = st.columns([1, 1.4, 1])
        with login_col:
            with st.container(border=True):
                st.subheader(f"🔒 {STORE_NAME} Private Admin")
                st.caption("Hidden management portal. Auto-locks after 10 minutes of inactivity.")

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
                        "Sign In", type="primary", use_container_width=True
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

                if st.button("← Exit to Public Storefront", use_container_width=True):
                    logout_admin(redirect_home=True)
                    st.rerun()
        st.stop()

    top_a1, top_a2 = st.columns([3.4, 1.1])
    with top_a1:
        st.subheader(f"⚙️ {STORE_NAME} Private Admin CMS")
        st.caption("Hidden from public visitors • Auto-locks after 10 minutes of inactivity.")
    with top_a2:
        if st.button("🚪 Logout Admin", type="primary", use_container_width=True):
            logout_admin(redirect_home=True)
            st.rerun()

    active_db_url = get_secret("database_url", "sqlite:///stem_store_local.db").strip()
    if active_db_url.startswith("sqlite"):
        st.warning(
            "⚠️ **Temporary SQLite Database Active:** Set `database_url` to your Neon/Supabase PostgreSQL string "
            "in **Streamlit Cloud → App Settings → Secrets** so projects, coupons, and orders persist across restarts."
        )
    if not BRAND_LOGO_URI:
        st.info("💡 Upload `logo.png` to the root of your GitHub repository to display your image logo.")

    factory = get_session_factory()
    adm_orders, adm_cms, adm_coupons = st.tabs([
        "1. Verify, Search & Export Orders",
        "2. Add / Edit / Delete Projects",
        "3. Coupons & Telegram Alerts",
    ])

    # -----------------------------------------------------------------
    # TAB 1: ORDERS MANAGEMENT, AMOUNT/SCREENSHOT VERIFICATION & CSV
    # -----------------------------------------------------------------
    with adm_orders:
        with factory() as session:
            orders = session.query(Order).order_by(Order.created_at.desc()).all()

        if not orders:
            st.info("No customer orders submitted yet.")
        else:
            pending_cnt = sum(1 for o in orders if o.status == "PENDING")
            approved_rev = sum(float(o.total_amount or 0.0) for o in orders if o.status == "APPROVED")
            total_disc = sum(float(o.discount_amount or 0.0) for o in orders if o.status == "APPROVED")

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Pending Verifications", str(pending_cnt))
            m2.metric("Total Orders", str(len(orders)))
            m3.metric("Approved Revenue", f"₹{approved_rev:,.2f}")
            m4.metric("Coupon Discounts Used", f"₹{total_disc:,.2f}")

            with st.container(border=True):
                f_col1, f_col2, f_col3 = st.columns([2.2, 1.1, 1.2])
                order_search = f_col1.text_input(
                    "Search by UTR, Email, Phone, Buyer Name, or Order ID",
                    placeholder="e.g., 435618294012, student@gmail.com, 98765..., PRJX-",
                )
                status_filter = f_col2.selectbox(
                    "Filter Status",
                    ["All Statuses", "PENDING", "APPROVED", "REJECTED"],
                )

                filtered_orders = []
                q_term = order_search.strip().lower()
                for o in orders:
                    if status_filter != "All Statuses" and o.status != status_filter:
                        continue
                    if q_term:
                        blob = (
                            f"{o.order_code} {o.utr_number} {o.buyer_email} "
                            f"{o.buyer_phone} {o.buyer_name} {o.coupon_code or ''} "
                            f"{' '.join(o.project_titles or [])}"
                        ).lower()
                        if q_term not in blob:
                            continue
                    filtered_orders.append(o)

                csv_bytes = build_orders_csv_bytes(filtered_orders)
                today_tag = dt.datetime.now(IST).strftime("%Y-%m-%d")
                f_col3.write("")
                f_col3.download_button(
                    f"📥 Export CSV ({len(filtered_orders)})",
                    data=csv_bytes,
                    file_name=f"projectx_orders_{today_tag}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

            st.caption(f"Showing **{len(filtered_orders)}** of **{len(orders)}** order(s)")

            for o in filtered_orders:
                icon = "🟡 PENDING" if o.status == "PENDING" else ("🟢 APPROVED" if o.status == "APPROVED" else "🔴 REJECTED")
                coupon_badge = f" • 🏷️ {o.coupon_code}" if o.coupon_code else ""
                ss_badge = " • 📸 Screenshot" if o.payment_screenshot else ""
                with st.expander(
                    f"{icon} | {o.order_code} | Expected: {format_price(o.total_amount)}{coupon_badge}{ss_badge} | UTR: {o.utr_number} | {o.buyer_name}",
                    expanded=(o.status == "PENDING"),
                ):
                    st.write(
                        f"**Buyer:** {o.buyer_name} (`{o.buyer_email}` | 📞 `{o.buyer_phone}`)  \n"
                        f"**Submitted:** {format_ist_timestamp(o.created_at)}  \n"
                        f"**Projects:** {', '.join(o.project_titles or [])}  \n"
                        f"**Expected Exact UPI Credit:** **`₹{float(o.total_amount or 0.0):,.2f}`** | **Submitted UTR:** `{o.utr_number}`"
                        + (
                            f" *(Coupon `{o.coupon_code}` saved ₹{float(o.discount_amount or 0.0):,.2f})*"
                            if o.coupon_code
                            else ""
                        )
                        + f"  \n**Buyer Note:** {o.payment_note or '—'}"
                    )

                    if o.payment_screenshot:
                        ss_img = decode_data_uri(o.payment_screenshot)
                        if ss_img:
                            with st.popover("📸 View Uploaded UPI Payment Screenshot"):
                                st.image(ss_img, caption=f"{o.order_code} • Expected ₹{float(o.total_amount or 0.0):,.2f}", use_container_width=True)

                    remark_val = st.text_input(
                        "Verification Note / Short-Payment or Refund Remark (shown to buyer in Access My Projects)",
                        value=o.admin_remark or "",
                        placeholder="e.g., Short payment: Received ₹50 instead of ₹349 — please pay remaining ₹299.",
                        key=f"rem_in_{o.id}",
                    )

                    b1, b2 = st.columns(2)
                    if b1.button("✅ Verify Exact Amount & Unlock", key=f"ok_{o.id}", type="primary", use_container_width=True):
                        with factory() as session:
                            rec = session.get(Order, o.id)
                            if rec:
                                rec.status = "APPROVED"
                                rec.admin_remark = remark_val.strip()
                                session.commit()
                        send_unlock_email_if_configured(o.buyer_email, o.buyer_name, o.order_code, o.project_titles)
                        st.rerun()
                    if b2.button("❌ Reject / Hold (Short Pay or Bad UTR)", key=f"no_{o.id}", use_container_width=True):
                        with factory() as session:
                            rec = session.get(Order, o.id)
                            if rec:
                                rec.status = "REJECTED"
                                rec.admin_remark = remark_val.strip()
                                session.commit()
                        st.rerun()

                    if st.toggle("✏️ Edit Order Details or 🗑️ Delete Order", key=f"tog_edit_ord_{o.id}"):
                        with st.form(f"edit_ord_form_{o.id}"):
                            e1, e2 = st.columns(2)
                            new_bname = e1.text_input("Buyer Name", value=o.buyer_name)
                            new_bemail = e2.text_input("Buyer Email", value=o.buyer_email)

                            e3, e4, e5 = st.columns(3)
                            new_bphone = e3.text_input("Buyer Phone", value=o.buyer_phone)
                            new_utr = e4.text_input("UTR Number", value=o.utr_number)
                            statuses = ["PENDING", "APPROVED", "REJECTED"]
                            new_status = e5.selectbox(
                                "Order Status",
                                statuses,
                                index=statuses.index(o.status) if o.status in statuses else 0,
                            )

                            e6, e7 = st.columns([1, 2])
                            new_amt = e6.number_input(
                                "Expected / Paid Amount (₹)",
                                min_value=0.0,
                                value=float(o.total_amount or 0.0),
                                step=1.0,
                            )
                            new_note = e7.text_input("Buyer Payment Note", value=o.payment_note or "")
                            new_adm_rem = st.text_input("Admin Remark", value=o.admin_remark or "")

                            if st.form_submit_button("💾 Save Order Changes", use_container_width=True):
                                try:
                                    with factory() as session:
                                        rec = session.get(Order, o.id)
                                        if rec:
                                            rec.buyer_name = new_bname.strip()
                                            rec.buyer_email = new_bemail.strip().lower()
                                            rec.buyer_phone = new_bphone.strip()
                                            rec.utr_number = new_utr.strip()
                                            rec.status = new_status
                                            rec.total_amount = float(new_amt)
                                            rec.payment_note = new_note.strip()
                                            rec.admin_remark = new_adm_rem.strip()
                                            session.commit()
                                    st.toast(f"Updated order {o.order_code}.", icon="✅")
                                    st.rerun()
                                except IntegrityError:
                                    st.error("Another order already uses that UTR number.")

                        del_c1, del_c2 = st.columns([2, 1])
                        confirm_del = del_c1.checkbox(
                            f"Confirm permanent deletion of {o.order_code}",
                            key=f"chk_del_ord_{o.id}",
                        )
                        if del_c2.button("🗑️ Delete Order", key=f"btn_del_ord_{o.id}", use_container_width=True):
                            if not confirm_del:
                                st.warning("Tick the confirmation checkbox first.")
                            else:
                                with factory() as session:
                                    rec = session.get(Order, o.id)
                                    if rec:
                                        session.delete(rec)
                                        session.commit()
                                st.toast(f"Deleted order {o.order_code}.", icon="🗑️")
                                st.rerun()

    # -----------------------------------------------------------------
    # TAB 2: ALL-DOMAIN PROJECT CMS
    # -----------------------------------------------------------------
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
                    if obj:
                        session.delete(obj)
                        session.commit()
                clear_catalog_cache()
                st.success("Project deleted and catalog cache refreshed.")
                st.rerun()

        default_mod_keys = list(existing_mods.keys()) if editing_proj else ["bom", "manual"]
        chosen_modules = st.multiselect(
            "Step A — Pick ONLY the deliverables included in this project:",
            options=list(MODULE_LABELS.keys()),
            default=default_mod_keys,
            format_func=lambda k: MODULE_LABELS[k],
            key=f"mods_{fk}",
        )

        with st.form(f"cms_form_{fk}"):
            st.markdown("#### Step B — Public Storefront Details & Search Keywords")
            title = st.text_input("Project Title *", value=editing_proj.title if editing_proj else "")

            existing_db_subjects = [p.subject for p in all_db_projects if p.subject]
            grades = list(dict.fromkeys(GRADE_OPTIONS + ([editing_proj.grade_level] if editing_proj else [])))
            subjects = list(dict.fromkeys(SUBJECT_OPTIONS + existing_db_subjects))

            r1a, r1b = st.columns(2)
            grade_level = r1a.selectbox(
                "Academic / Audience Level",
                grades,
                index=grades.index(editing_proj.grade_level) if editing_proj else 0,
            )
            subject_choice = r1b.selectbox(
                "Domain / Category",
                subjects,
                index=subjects.index(editing_proj.subject) if (editing_proj and editing_proj.subject in subjects) else 0,
            )

            custom_subject = st.text_input(
                "Or Enter a New Custom Domain / Category (leave blank to use dropdown above)",
                placeholder="e.g., Law & Public Policy, Healthcare, Architecture, Psychology...",
            )

            r2a, r2b = st.columns(2)
            difficulty = r2a.selectbox(
                "Complexity Level",
                DIFFICULTY_OPTIONS,
                index=DIFFICULTY_OPTIONS.index(editing_proj.difficulty)
                if (editing_proj and editing_proj.difficulty in DIFFICULTY_OPTIONS)
                else 0,
            )
            price_inr = r2b.number_input(
                "Project Package Price (₹) — set 0 for Free",
                min_value=0.0,
                value=max(0.0, float(editing_proj.price_inr)) if editing_proj else 99.0,
                step=1.0,
            )

            r3a, r3b = st.columns(2)
            est_hw = r3a.text_input(
                "Est. Build / Material Cost (or 'Digital / Software Only')",
                value=editing_proj.est_hardware_cost if editing_proj else "Digital / Software Only",
            )
            expo_tags = r3b.text_input(
                "Ideal Use Case / Competitions / Submissions",
                value=editing_proj.expo_tags if editing_proj else "Final Submission, Expo, Portfolio",
            )

            search_keywords = st.text_input(
                "🔍 Search Keywords & Synonyms (comma-separated — helps buyers find this project easily)",
                value=(editing_proj.search_keywords or "") if editing_proj else "",
                placeholder="e.g., mba finance, valuation, excel model, bcom, stock analysis, capstone",
            )

            short_brief = st.text_area(
                "Public Brief Description *",
                value=editing_proj.short_brief if editing_proj else "",
            )
            thumb_file = st.file_uploader(
                "Upload / Replace Cover Photo (Optional JPG/PNG — auto-compressed for fast loading)",
                type=["png", "jpg", "jpeg", "webp"],
            )

            st.divider()
            st.markdown("#### Step C — Locked Buyer Deliverables (Only Selected Modules Shown)")

            if "bom" in chosen_modules:
                st.markdown("**📦 Materials / Tech Stack / Requirements List**")
                bom_md = st.text_area(
                    "Requirements List (Markdown table or bullet list)",
                    value=existing_mods.get("bom", {}).get("markdown", ""),
                )

            if "manual" in chosen_modules:
                st.markdown("**📘 Project Guide, Report & Step-by-Step Manual**")
                manual_md = st.text_area(
                    "Written Guide / Abstract / Presentation Steps",
                    value=existing_mods.get("manual", {}).get("markdown", ""),
                )
                manual_pdf_file = st.file_uploader("Optional PDF Report / Manual (under 2 MB)", type=["pdf"])
                manual_pdf_url = st.text_input(
                    "Or Google Drive Share Link for Full Report / PPT / Datasets / 3D Files",
                    value=existing_mods.get("manual", {}).get("pdf_url", ""),
                )

            if "code" in chosen_modules:
                st.markdown("**💻 Source Code / Scripts**")
                langs = ["python", "cpp", "javascript", "c", "sql", "r"]
                cur_lang = existing_mods.get("code", {}).get("language", "python")
                code_lang = st.selectbox(
                    "Language",
                    langs,
                    index=langs.index(cur_lang) if cur_lang in langs else 0,
                )
                code_src = st.text_area(
                    "Source Code",
                    height=180,
                    value=existing_mods.get("code", {}).get("source", ""),
                )
                code_repo = st.text_input(
                    "Optional GitHub / Drive Link (for multi-file codebases)",
                    value=existing_mods.get("code", {}).get("repo_url", ""),
                )

            if "circuit" in chosen_modules:
                st.markdown("**🔌 Architecture / Flowchart / Circuit Diagram**")
                circuit_file = st.file_uploader(
                    "Upload Diagram / Flowchart / Schematic Image (PNG/JPG)",
                    type=["png", "jpg", "jpeg", "webp"],
                )
                circuit_notes = st.text_area(
                    "Architecture or Wiring Explanation",
                    value=existing_mods.get("circuit", {}).get("notes", ""),
                )

            if "troubleshooting" in chosen_modules:
                st.markdown("**🛠️ Troubleshooting & Viva Q&A**")
                trouble_md = st.text_area(
                    "Common Fixes & Examiner / Judge Q&A Tips",
                    value=existing_mods.get("troubleshooting", {}).get("markdown", ""),
                )

            if "videos" in chosen_modules:
                st.markdown("**🎬 Demo & Reference Videos**")
                videos_raw = st.text_area(
                    "One video per line formatted as: Video Title | https://youtu.be/...",
                    placeholder="Full Working Walkthrough | https://youtu.be/abc123",
                    value=format_titled_links(existing_mods.get("videos", [])),
                )

            if "resources" in chosen_modules:
                st.markdown("**🔗 Articles, Datasets & References**")
                resources_raw = st.text_area(
                    "One link per line formatted as: Resource Name | https://...",
                    placeholder="Research Paper / Dataset | https://...",
                    value=format_titled_links(existing_mods.get("resources", [])),
                )

            save_label = "Save Changes to Project" if editing_proj else "Publish New Project"
            if st.form_submit_button(save_label, type="primary", use_container_width=True):
                if not (title.strip() and short_brief.strip() and chosen_modules):
                    st.error("Please enter a Title, Public Brief, and select at least one Deliverable module.")
                else:
                    final_subject = custom_subject.strip() if custom_subject.strip() else subject_choice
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
                        diag_data = encode_uploaded_image(circuit_file, max_px=1400, quality=84) if circuit_file else prev_diag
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
                            encode_uploaded_image(thumb_file, max_px=720, quality=75)
                            if thumb_file
                            else (editing_proj.thumbnail_data if editing_proj else "")
                        )
                        with factory() as session:
                            target = session.get(Project, editing_proj.id) if editing_proj else Project()
                            target.title = title.strip()
                            target.grade_level = grade_level
                            target.subject = final_subject
                            target.difficulty = difficulty
                            target.price_inr = float(price_inr)
                            target.est_hardware_cost = est_hw.strip()
                            target.expo_tags = expo_tags.strip()
                            target.search_keywords = search_keywords.strip()
                            target.short_brief = short_brief.strip()
                            target.thumbnail_data = thumb_data
                            target.vault_modules = new_vault
                            if not editing_proj:
                                session.add(target)
                            session.commit()
                        clear_catalog_cache()
                        st.success(f"Saved '{title}'! Catalog cache updated.")
                        st.rerun()

    # -----------------------------------------------------------------
    # TAB 3: ADMIN DISCOUNT COUPONS & TELEGRAM BOT ALERT TESTER
    # -----------------------------------------------------------------
    with adm_coupons:
        col_cp_left, col_cp_right = st.columns([1.3, 1])

        with col_cp_left:
            st.markdown("#### 🏷️ Create Promo / Institution Discount Coupon")
            with st.form("create_coupon_form", clear_on_submit=True):
                cc1, cc2 = st.columns(2)
                raw_code = cc1.text_input("Coupon Code *", placeholder="e.g., EXPO20 or CAMPUS100")
                disc_type = cc2.selectbox(
                    "Discount Type",
                    ["PERCENT", "FLAT"],
                    format_func=lambda x: "Percentage (% OFF)" if x == "PERCENT" else "Flat Rupee (₹ OFF)",
                )

                cc3, cc4, cc5 = st.columns(3)
                disc_val = cc3.number_input("Discount Value *", min_value=1.0, value=20.0, step=1.0)
                min_cart = cc4.number_input("Min Cart Subtotal (₹)", min_value=0.0, value=0.0, step=50.0)
                max_redemptions = cc5.number_input("Max Uses (0 = Unlimited)", min_value=0, value=0, step=1)

                ec1, ec2 = st.columns(2)
                use_expiry = ec1.checkbox("Set an Expiry Date")
                expiry_dt = ec2.date_input("Expires On (IST)", value=dt.datetime.now(IST).date() + dt.timedelta(days=30))

                if st.form_submit_button("➕ Create Coupon", type="primary", use_container_width=True):
                    clean_c = re.sub(r"[^A-Z0-9_-]", "", raw_code.strip().upper())
                    if len(clean_c) < 3:
                        st.error("Coupon code must be at least 3 letters/numbers (e.g., EXPO20).")
                    elif disc_type == "PERCENT" and disc_val > 100.0:
                        st.error("Percentage discount cannot exceed 100%.")
                    else:
                        try:
                            with factory() as session:
                                session.add(
                                    Coupon(
                                        code=clean_c,
                                        discount_type=disc_type,
                                        discount_value=float(disc_val),
                                        min_order_amount=float(min_cart),
                                        max_uses=int(max_redemptions),
                                        used_count=0,
                                        expires_date=expiry_dt.strftime("%Y-%m-%d") if use_expiry else "",
                                        is_active=True,
                                    )
                                )
                                session.commit()
                            st.success(f"Coupon '{clean_c}' created!")
                            st.rerun()
                        except IntegrityError:
                            st.error("A coupon with that code already exists.")

        with col_cp_right:
            st.markdown("#### 📲 Instant Telegram Bot Alerts")
            with st.container(border=True):
                has_tg_token = bool(get_secret("telegram_bot_token", "").strip())
                has_tg_chat = bool(get_secret("telegram_chat_id", "").strip())
                if has_tg_token and has_tg_chat:
                    st.success("Telegram Bot credentials detected in Streamlit Secrets.")
                else:
                    st.warning(
                        "Add `telegram_bot_token` and `telegram_chat_id` in **Streamlit Cloud → Settings → Secrets** "
                        "to get instant mobile order notifications."
                    )

                if st.button("📲 Send Test Alert to My Phone", use_container_width=True):
                    ok, detail = send_telegram_test_alert(STORE_NAME)
                    if ok:
                        st.success("Test notification sent! Check Telegram on your phone.")
                    else:
                        st.error(f"Telegram alert failed: {detail}")

        st.markdown("#### Active & Past Coupons")
        with factory() as session:
            all_coupons = session.query(Coupon).order_by(Coupon.created_at.desc()).all()

        if not all_coupons:
            st.info("No discount coupons created yet.")
        else:
            for cp in all_coupons:
                with st.container(border=True):
                    k1, k2, k3 = st.columns([2.6, 1, 1])
                    rule_txt = f"{cp.discount_value:g}% OFF" if cp.discount_type == "PERCENT" else f"₹{cp.discount_value:,.0f} OFF"
                    uses_txt = f"{cp.used_count} / {cp.max_uses}" if cp.max_uses > 0 else f"{cp.used_count} / ∞"
                    exp_txt = f"Expires: {cp.expires_date}" if cp.expires_date else "No Expiry"
                    stat_txt = "🟢 Active" if cp.is_active else "⏸️ Paused"

                    k1.markdown(
                        f"**`{cp.code}`** — **{rule_txt}** ({stat_txt})  \n"
                        f"<span style='font-size:0.82rem;color:#64748B;'>Min Cart: ₹{cp.min_order_amount:,.0f} • "
                        f"Redeemed: {uses_txt} • {exp_txt}</span>",
                        unsafe_allow_html=True,
                    )
                    toggle_lbl = "⏸️ Pause" if cp.is_active else "▶️ Activate"
                    if k2.button(toggle_lbl, key=f"tog_cp_{cp.id}", use_container_width=True):
                        with factory() as session:
                            rec = session.get(Coupon, cp.id)
                            if rec:
                                rec.is_active = not rec.is_active
                                session.commit()
                        st.rerun()
                    if k3.button("🗑️ Delete", key=f"del_cp_{cp.id}", use_container_width=True):
                        with factory() as session:
                            rec = session.get(Coupon, cp.id)
                            if rec:
                                session.delete(rec)
                                session.commit()
                        st.rerun()
