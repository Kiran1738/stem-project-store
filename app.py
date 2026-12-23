import hmac
import re
import uuid
import streamlit as st
from sqlalchemy.exc import IntegrityError

from db import (
    MODULE_LABELS,
    Order,
    Project,
    fetch_public_catalog,
    fetch_unlocked_projects_for_order,
    get_secret,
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

# Customize these lists anytime to match your STEM curriculum & competition tracks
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

st.set_page_config(page_title="STEM Expo & Project Blueprint Store", layout="wide", initial_sidebar_state="collapsed")

st.markdown(
    """
    <style>
    .block-container { padding-top: 1.2rem; padding-bottom: 2.5rem; max-width: 1200px; }
    .hero-box {
        background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%);
        color: white; padding: 2rem 1.8rem; border-radius: 16px; margin-bottom: 1.2rem;
    }
    .badge-pill {
        display: inline-block; padding: 3px 10px; border-radius: 999px;
        font-size: 0.76rem; font-weight: 600; margin-right: 6px; margin-bottom: 6px;
        background: #EFF6FF; color: #1D4ED8;
    }
    .inc-pill {
        display: inline-block; padding: 2px 9px; border-radius: 6px;
        font-size: 0.74rem; margin-right: 5px; margin-bottom: 5px;
        background: #F0FDF4; color: #15803D; border: 1px solid #BBF7D0;
    }
    @media (max-width: 640px) {
        .block-container { padding-left: 0.75rem; padding-right: 0.75rem; }
        .hero-box { padding: 1.3rem 1.1rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

if "cart" not in st.session_state:
    st.session_state.cart = {}
if "active_page" not in st.session_state:
    st.session_state.active_page = "Home"
if "pending_order_code" not in st.session_state:
    st.session_state.pending_order_code = None


def switch_page(page_name: str):
    st.session_state.active_page = page_name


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


# Mobile & Desktop Top Navigation Bar
cart_count = len(st.session_state.cart)
nav_options = ["Home", "Projects", f"Cart ({cart_count})", "Unlock Purchases", "Admin"]
current_label = f"Cart ({cart_count})" if st.session_state.active_page.startswith("Cart") else st.session_state.active_page
if current_label not in nav_options:
    current_label = "Home"

selected_nav = st.segmented_control("Navigation", options=nav_options, default=current_label, label_visibility="collapsed")
if selected_nav and selected_nav != current_label:
    st.session_state.active_page = "Cart" if selected_nav.startswith("Cart") else selected_nav
    st.rerun()


@st.dialog("Project Overview & Included Deliverables", width="large")
def show_project_brief_modal(proj: dict):
    st.markdown(
        f"<span class='badge-pill'>{proj['grade_level']}</span>"
        f"<span class='badge-pill'>{proj['subject']}</span>"
        f"<span class='badge-pill'>{proj['difficulty']}</span>",
        unsafe_allow_html=True,
    )
    st.subheader(proj["title"])
    img_src = decode_data_uri(proj.get("thumbnail_data", ""))
    if img_src:
        st.image(img_src, use_container_width=True)

    st.write(proj["short_brief"])
    c1, c2 = st.columns(2)
    c1.metric("Digital Kit Price", f"₹{proj['price_inr']:,.0f}")
    c2.metric("Est. Hardware Cost", proj["est_hardware_cost"])
    st.caption(f"**Ideal For:** {proj['expo_tags']}")

    bullets = "\n".join(f"- ✅ **{b}**" for b in proj["included_badges"])
    st.info(f"🔒 **Unlocked for this project after payment verification:**\n{bullets}")

    if proj["id"] in st.session_state.cart:
        st.success("Already in your cart!")
    elif st.button(f"Add to Cart — ₹{proj['price_inr']:,.0f}", type="primary", use_container_width=True):
        st.session_state.cart[proj["id"]] = proj
        st.rerun()


catalog = fetch_public_catalog()
active = "Cart" if st.session_state.active_page.startswith("Cart") else st.session_state.active_page

# =====================================================================
# 1. HOME PAGE
# =====================================================================
if active == "Home":
    st.markdown(
        """
        <div class="hero-box">
            <h2 style="color:white; margin-bottom:0.4rem;">Competition-Ready STEM & Engineering Project Kits</h2>
            <p style="font-size:1.05rem; opacity:0.92; margin-bottom:0.4rem;">
                Browse school-to-college exhibition projects across Robotics, IoT, Mechanical Physics, AI, and Energy —
                unlocking tailored build manuals, BOMs, diagrams, code, videos, and references.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    c1, c2 = st.columns(2)
    if c1.button("Browse All Projects →", type="primary", use_container_width=True):
        switch_page("Projects")
        st.rerun()
    if c2.button("Already Paid? Unlock Your Kit", use_container_width=True):
        switch_page("Unlock Purchases")
        st.rerun()

    st.markdown("### How It Works")
    s1, s2, s3 = st.columns(3)
    with s1:
        with st.container(border=True):
            st.markdown("**1. Filter by Grade & Subject**")
            st.caption("Find working models suited for school exhibitions, Inspire MANAK, or college symposiums.")
    with s2:
        with st.container(border=True):
            st.markdown("**2. Scan Exact-Amount UPI QR**")
            st.caption("Add projects to cart, pay via GPay/PhonePe/Paytm with zero gateway fees, and enter your 12-digit UTR.")
    with s3:
        with st.container(border=True):
            st.markdown("**3. Access Complete Build Vault**")
            st.caption("Download the exact BOM, manuals, diagrams, code, troubleshooting guides, and videos for that build.")

    if catalog:
        st.markdown("### Latest Projects")
        cols = st.columns(min(len(catalog), 3))
        for idx, proj in enumerate(catalog[:3]):
            with cols[idx]:
                with st.container(border=True):
                    st.markdown(
                        f"<span class='badge-pill'>{proj['grade_level']}</span>"
                        f"<span class='badge-pill'>{proj['subject']}</span>",
                        unsafe_allow_html=True,
                    )
                    st.markdown(f"**{proj['title']}**")
                    st.caption(proj["short_brief"][:125] + ("..." if len(proj["short_brief"]) > 125 else ""))
                    inc_html = "".join(f"<span class='inc-pill'>✓ {b}</span>" for b in proj["included_badges"])
                    st.markdown(inc_html, unsafe_allow_html=True)
                    st.markdown(f"**₹{proj['price_inr']:,.0f}**")
                    if st.button("View Brief", key=f"hb_{proj['id']}", use_container_width=True):
                        show_project_brief_modal(proj)

# =====================================================================
# 2. PROJECTS CATALOG PAGE
# =====================================================================
elif active == "Projects":
    st.subheader("STEM Projects Catalog")
    all_grades = sorted({p["grade_level"] for p in catalog})
    all_subjects = sorted({p["subject"] for p in catalog})

    with st.expander("Filter & Search Projects", expanded=True):
        f1, f2, f3, f4 = st.columns([2, 1.5, 1.5, 1.2])
        search_q = f1.text_input("Keyword or Competition", placeholder="e.g., Hydraulic, Solar, Inspire, IoT...")
        sel_grades = f2.multiselect("Grade Level", all_grades)
        sel_subjects = f3.multiselect("Subject Category", all_subjects)
        sel_diffs = f4.multiselect("Difficulty", DIFFICULTY_OPTIONS)

    filtered = [
        p for p in catalog
        if (not sel_grades or p["grade_level"] in sel_grades)
        and (not sel_subjects or p["subject"] in sel_subjects)
        and (not sel_diffs or p["difficulty"] in sel_diffs)
        and (not search_q or search_q.lower().strip() in f"{p['title']} {p['short_brief']} {p['subject']} {p['expo_tags']}".lower())
    ]

    st.caption(f"Showing **{len(filtered)}** project(s)")
    if not filtered:
        st.info("No projects match your selected filters.")
    for row_start in range(0, len(filtered), 2):
        cols = st.columns(2)
        for offset, proj in enumerate(filtered[row_start : row_start + 2]):
            with cols[offset]:
                with st.container(border=True):
                    img_src = decode_data_uri(proj.get("thumbnail_data", ""))
                    if img_src:
                        st.image(img_src, use_container_width=True)
                    st.markdown(
                        f"<span class='badge-pill'>{proj['grade_level']}</span>"
                        f"<span class='badge-pill'>{proj['subject']}</span>"
                        f"<span class='badge-pill'>{proj['difficulty']}</span>",
                        unsafe_allow_html=True,
                    )
                    st.markdown(f"#### {proj['title']}")
                    st.write(proj["short_brief"])
                    inc_html = "".join(f"<span class='inc-pill'>🔒 {b}</span>" for b in proj["included_badges"])
                    st.markdown(inc_html, unsafe_allow_html=True)
                    st.caption(f"🛠️ Est. Hardware: **{proj['est_hardware_cost']}** | 🏆 **{proj['expo_tags']}**")

                    b1, b2 = st.columns(2)
                    if b1.button("View Details", key=f"det_{proj['id']}", use_container_width=True):
                        show_project_brief_modal(proj)
                    if proj["id"] in st.session_state.cart:
                        if b2.button("✓ In Cart (Remove)", key=f"rem_{proj['id']}", use_container_width=True):
                            del st.session_state.cart[proj["id"]]
                            st.rerun()
                    else:
                        if b2.button(f"Add ₹{proj['price_inr']:,.0f}", key=f"add_{proj['id']}", type="primary", use_container_width=True):
                            st.session_state.cart[proj["id"]] = proj
                            st.rerun()

# =====================================================================
# 3. CART & UPI QR CHECKOUT
# =====================================================================
elif active == "Cart":
    st.subheader("Your Cart & UPI QR Checkout")
    if not st.session_state.cart:
        st.info("Your cart is currently empty.")
        if st.button("Explore Projects", type="primary"):
            switch_page("Projects")
            st.rerun()
    else:
        if not st.session_state.pending_order_code:
            st.session_state.pending_order_code = f"STEM-{uuid.uuid4().hex[:6].upper()}"

        order_code = st.session_state.pending_order_code
        cart_items = list(st.session_state.cart.values())
        total_inr = sum(i["price_inr"] for i in cart_items)

        left_col, right_col = st.columns([1.15, 1])
        with left_col:
            for item in cart_items:
                with st.container(border=True):
                    ic1, ic2 = st.columns([4, 1])
                    ic1.markdown(f"**{item['title']}**\n\n`₹{item['price_inr']:,.0f}` • {', '.join(item['included_badges'])}")
                    if ic2.button("Remove", key=f"cdel_{item['id']}"):
                        del st.session_state.cart[item["id"]]
                        st.rerun()
            st.metric("Total Payable", f"₹{total_inr:,.2f}")

        with right_col:
            if get_secret("upi_id", "yourupiid@okaxis") == "yourupiid@okaxis":
                st.warning("Placeholder UPI ID active (`yourupiid@okaxis`). Update `upi_id` in `.streamlit/secrets.toml`.")

            qr_png, upi_uri = build_upi_qr_and_link(total_inr, order_code)
            with st.container(border=True):
                q1, q2 = st.columns([1, 1.2])
                q1.image(qr_png, caption=f"Order: {order_code}", width=190)
                with q2:
                    st.markdown(f"**Amount:** `₹{total_inr:,.2f}`\n\n**Order ID:** `{order_code}`")
                    st.caption("Scan with GPay, PhonePe, Paytm, or BHIM.")
                    st.link_button("Open UPI App (Mobile)", upi_uri, use_container_width=True)

            with st.form("utr_submit_form"):
                buyer_name = st.text_input("Full Name *")
                buyer_email = st.text_input("Email Address *")
                buyer_phone = st.text_input("WhatsApp / Phone Number *")
                utr_number = st.text_input("12-Digit UPI UTR / Transaction Reference *")
                payment_note = st.text_input("Optional Note (e.g., GPay / PhonePe)")
                if st.form_submit_button("Submit Payment UTR", type="primary", use_container_width=True):
                    clean_utr = utr_number.strip()
                    clean_email = buyer_email.strip().lower()
                    if not (buyer_name.strip() and "@" in clean_email and len(buyer_phone.strip()) >= 8):
                        st.error("Please fill in valid name, email, and phone details.")
                    elif not re.fullmatch(r"[A-Za-z0-9]{10,22}", clean_utr):
                        st.error("Enter a valid 12-digit alphanumeric UPI UTR / Reference ID.")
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
                            switch_page("Unlock Purchases")
                            st.rerun()
                        except IntegrityError:
                            st.error("This UTR number was already submitted.")

# =====================================================================
# 4. UNLOCK PURCHASES — RENDERS ONLY THE MODULES PRESENT IN EACH PROJECT
# =====================================================================
elif active == "Unlock Purchases":
    st.subheader("Unlock & Download Purchased Project Kits")
    def_code, def_email = st.session_state.get("last_submitted_order", ("", ""))
    if def_code:
        st.success(f"Order **{def_code}** recorded! Save your Order ID (`{def_code}`) to unlock your files once verified.")

    u1, u2, u3 = st.columns([1.5, 2, 1])
    lookup_code = u1.text_input("Order ID", value=def_code, placeholder="STEM-XXXXXX")
    lookup_email = u2.text_input("Registered Email", value=def_email)
    u3.write("")
    check_btn = u3.button("Unlock My Kit", type="primary", use_container_width=True)

    if check_btn or (lookup_code and lookup_email):
        order, unlocked_projects = fetch_unlocked_projects_for_order(lookup_code, lookup_email)
        if not order:
            st.error("No order found for that Order ID and Email.")
        elif order.status == "PENDING":
            st.warning(f"⏳ Order **{order.order_code}** (UTR: `{order.utr_number}`) is awaiting admin verification.")
        elif order.status == "REJECTED":
            st.error(f"Order **{order.order_code}** could not be verified. Contact support with your UPI screenshot.")
        else:
            st.success(f"✅ Payment verified! Showing unlocked deliverables for **{order.buyer_name}**.")
            for proj in unlocked_projects:
                mods = proj.vault_modules or {}
                active_keys = [k for k in MODULE_LABELS if k in mods]

                with st.container(border=True):
                    h1, h2 = st.columns([3, 1.2])
                    h1.markdown(f"### {proj.title}")
                    h2.download_button(
                        "⬇ Download All Files (.zip)",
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
# 5. ADMIN CMS — VERIFY ORDERS + CREATE / EDIT / DELETE PROJECTS
# =====================================================================
elif active == "Admin":
    st.subheader("Seller Admin CMS")
    expected_pwd = get_secret("admin_password", "MyStrongStemPassword2026!")

    if not st.session_state.get("is_admin_authed"):
        pwd = st.text_input("Admin Password", type="password")
        if st.button("Sign In", type="primary"):
            if hmac.compare_digest(pwd, expected_pwd):
                st.session_state.is_admin_authed = True
                st.rerun()
            else:
                st.error("Incorrect password.")
        st.stop()

    factory = get_session_factory()
    adm_orders, adm_cms = st.tabs(["1. Verify UPI Orders", "2. Add / Edit / Delete Projects"])

    with adm_orders:
        with factory() as session:
            orders = session.query(Order).order_by(Order.created_at.desc()).all()
        if not orders:
            st.info("No orders submitted yet.")
        for o in orders:
            icon = "🟡 PENDING" if o.status == "PENDING" else ("🟢 APPROVED" if o.status == "APPROVED" else "🔴 REJECTED")
            with st.expander(f"{icon} | {o.order_code} | ₹{o.total_amount:,.0f} | UTR: {o.utr_number} | {o.buyer_name}", expanded=(o.status == "PENDING")):
                st.write(f"**Buyer:** {o.buyer_name} (`{o.buyer_email}` | `{o.buyer_phone}`)")
                st.write(f"**Items:** {', '.join(o.project_titles)}")
                st.write(f"**Note:** {o.payment_note or '—'}")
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
            "Step A — Pick ONLY the deliverables included in this project (input boxes update automatically below):",
            options=list(MODULE_LABELS.keys()),
            default=default_mod_keys,
            format_func=lambda k: MODULE_LABELS[k],
            key=f"mods_{fk}",
        )

        with st.form(f"cms_form_{fk}"):
            st.markdown("#### Step B — Public Storefront Card (Shown Before Payment)")
            title = st.text_input("Project Title *", value=editing_proj.title if editing_proj else "")
            c1, c2, c3, c4 = st.columns(4)

            grades = list(dict.fromkeys(GRADE_OPTIONS + ([editing_proj.grade_level] if editing_proj else [])))
            subjects = list(dict.fromkeys(SUBJECT_OPTIONS + ([editing_proj.subject] if editing_proj else [])))

            grade_level = c1.selectbox("Grade Level", grades, index=grades.index(editing_proj.grade_level) if editing_proj else 0)
            subject = c2.selectbox("Subject Category", subjects, index=subjects.index(editing_proj.subject) if editing_proj else 0)
            difficulty = c3.selectbox("Difficulty", DIFFICULTY_OPTIONS, index=DIFFICULTY_OPTIONS.index(editing_proj.difficulty) if (editing_proj and editing_proj.difficulty in DIFFICULTY_OPTIONS) else 0)
            price_inr = c4.number_input("Price (₹)", min_value=49.0, value=float(editing_proj.price_inr) if editing_proj else 299.0, step=50.0)

            est_hw = st.text_input("Estimated Hardware Build Cost (or '₹0 — Software Only')", value=editing_proj.est_hardware_cost if editing_proj else "₹600 – ₹1,200")
            expo_tags = st.text_input("Target Competitions / Expos", value=editing_proj.expo_tags if editing_proj else "Science Exhibition, Inspire MANAK, College Tech Fest")
            short_brief = st.text_area("Public Brief Description *", value=editing_proj.short_brief if editing_proj else "")
            thumb_file = st.file_uploader("Upload/Replace Cover Photo (Optional JPG/PNG)", type=["png", "jpg", "jpeg", "webp"])

            st.divider()
            st.markdown("#### Step C — Locked Buyer Deliverables (Only Chosen Modules Shown)")

            if "bom" in chosen_modules:
                st.markdown("**📦 Bill of Materials**")
                bom_md = st.text_area("Parts List (Markdown table or bullet list)", value=existing_mods.get("bom", {}).get("markdown", ""))

            if "manual" in chosen_modules:
                st.markdown("**📘 Build Manual & Step-by-Step Guidance**")
                manual_md = st.text_area("Assembly & Presentation Steps", value=existing_mods.get("manual", {}).get("markdown", ""))
                manual_pdf_file = st.file_uploader("Optional PDF Manual (under 2 MB)", type=["pdf"])
                manual_pdf_url = st.text_input("Or Google Drive Share Link for Large PDF Manual / 3D STL Files", value=existing_mods.get("manual", {}).get("pdf_url", ""))

            if "code" in chosen_modules:
                st.markdown("**💻 Source Code**")
                langs = ["cpp", "python", "c", "javascript"]
                cur_lang = existing_mods.get("code", {}).get("language", "cpp")
                code_lang = st.selectbox("Programming Language", langs, index=langs.index(cur_lang) if cur_lang in langs else 0)
                code_src = st.text_area("Source Code", height=180, value=existing_mods.get("code", {}).get("source", ""))
                code_repo = st.text_input("Optional GitHub / Drive Link (for multi-file software projects)", value=existing_mods.get("code", {}).get("repo_url", ""))

            if "circuit" in chosen_modules:
                st.markdown("**🔌 Circuit / Mechanical Technical Diagram**")
                circuit_file = st.file_uploader("Upload Diagram / Schematic Image (PNG/JPG)", type=["png", "jpg", "jpeg", "webp"])
                circuit_notes = st.text_area("Pin Connections or Technical Blueprint Notes", value=existing_mods.get("circuit", {}).get("notes", ""))

            if "troubleshooting" in chosen_modules:
                st.markdown("**🛠️ Troubleshooting & Viva Questions**")
                trouble_md = st.text_area("Common Fixes & Judge Q&A Tips", value=existing_mods.get("troubleshooting", {}).get("markdown", ""))

            if "videos" in chosen_modules:
                st.markdown("**🎬 Reference Videos**")
                videos_raw = st.text_area(
                    "One video per line formatted as: Video Title | https://youtu.be/...",
                    placeholder="Working Prototype Demo | https://youtu.be/abc123\nStep-by-Step Wiring | https://youtu.be/xyz789",
                    value=format_titled_links(existing_mods.get("videos", [])),
                )

            if "resources" in chosen_modules:
                st.markdown("**🔗 Articles, Websites & Datasheets**")
                resources_raw = st.text_area(
                    "One link per line formatted as: Article or Website Name | https://...",
                    placeholder="IEEE Reference Paper | https://...\nSensor Datasheet | https://...",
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
