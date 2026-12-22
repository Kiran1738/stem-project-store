import hmac
import re
import uuid
import streamlit as st
from sqlalchemy.exc import IntegrityError

from db import Order, Project, fetch_public_catalog, fetch_unlocked_projects_for_order, get_session_factory
from payments import (
    build_project_kit_zip,
    build_upi_qr_and_link,
    decode_image_source,
    encode_uploaded_image,
    send_unlock_email_if_configured,
)

st.set_page_config(
    page_title="STEM Expo & Project Blueprint Store",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Responsive styling for clean cards on smartphones, tablets & desktops
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.2rem; padding-bottom: 2.5rem; max-width: 1200px; }
    .hero-box {
        background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%);
        color: white;
        padding: 2rem 1.8rem;
        border-radius: 16px;
        margin-bottom: 1.2rem;
    }
    .badge-pill {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-right: 6px;
        margin-bottom: 6px;
        background: #EFF6FF;
        color: #1D4ED8;
    }
    @media (max-width: 640px) {
        .block-container { padding-left: 0.8rem; padding-right: 0.8rem; }
        .hero-box { padding: 1.3rem 1.1rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Initialize session state
if "cart" not in st.session_state:
    st.session_state.cart = {}  # {project_id: public_project_dict}
if "active_page" not in st.session_state:
    st.session_state.active_page = "Home"
if "pending_order_code" not in st.session_state:
    st.session_state.pending_order_code = None


def switch_page(page_name: str):
    st.session_state.active_page = page_name


# Top Mobile-Friendly Navigation Bar
cart_count = len(st.session_state.cart)
nav_options = ["Home", "Projects", f"Cart ({cart_count})", "Unlock Purchases", "Admin"]
current_label = f"Cart ({cart_count})" if st.session_state.active_page.startswith("Cart") else st.session_state.active_page
if current_label not in nav_options:
    current_label = "Home"

selected_nav = st.segmented_control(
    "Navigation",
    options=nav_options,
    default=current_label,
    label_visibility="collapsed",
)
if selected_nav and selected_nav != current_label:
    st.session_state.active_page = "Cart" if selected_nav.startswith("Cart") else selected_nav
    st.rerun()


@st.dialog("Project Brief & What You Get", width="large")
def show_project_brief_modal(proj: dict):
    st.markdown(
        f"<span class='badge-pill'>{proj['grade_level']}</span>"
        f"<span class='badge-pill'>{proj['subject']}</span>"
        f"<span class='badge-pill'>{proj['difficulty']}</span>",
        unsafe_allow_html=True,
    )
    st.subheader(proj["title"])
    img_src = decode_image_source(proj.get("thumbnail_data", ""))
    if img_src:
        st.image(img_src, use_container_width=True)

    st.write(proj["short_brief"])
    c1, c2 = st.columns(2)
    c1.metric("Blueprint & Code Price", f"₹{proj['price_inr']:,.0f}")
    c2.metric("Est. Local Hardware Cost", proj["est_hardware_cost"])
    st.caption(f"**Ideal For:** {proj['expo_tags']}")

    st.info(
        "🔒 **Unlocked immediately after payment verification:**\n"
        "- Tested Source Code (ready to flash/run)\n"
        "- Full Pin-to-Pin Circuit Diagram & Wiring Notes\n"
        "- Itemized Bill of Materials (BOM) with local part estimates\n"
        "- Step-by-Step Assembly & Judge Presentation Tips\n"
        "- Common Troubleshooting Fixes"
    )
    in_cart = proj["id"] in st.session_state.cart
    if in_cart:
        st.success("Already in your cart!")
    else:
        if st.button(f"Add to Cart — ₹{proj['price_inr']:,.0f}", type="primary", use_container_width=True):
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
            <h2 style="color:white; margin-bottom:0.4rem;">Competition-Ready STEM & Engineering Project Blueprints</h2>
            <p style="font-size:1.05rem; opacity:0.92; margin-bottom:0.8rem;">
                From School Science Exhibitions to College Tech Symposiums — browse tested project designs
                and unlock complete source code, circuit diagrams, BOM, and troubleshooting guides.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    cta1, cta2 = st.columns(2)
    with cta1:
        if st.button("Explore All STEM Projects →", type="primary", use_container_width=True):
            switch_page("Projects")
            st.rerun()
    with cta2:
        if st.button("Already Paid? Unlock Your Kit", use_container_width=True):
            switch_page("Unlock Purchases")
            st.rerun()

    st.markdown("### How It Works")
    s1, s2, s3 = st.columns(3)
    with s1:
        with st.container(border=True):
            st.markdown("**1. Filter by Grade & Subject**")
            st.caption("Pick projects tailored to School (6–8), High School (9–12), or College competitions.")
    with s2:
        with st.container(border=True):
            st.markdown("**2. Scan Dynamic UPI QR**")
            st.caption("Add blueprints to cart, scan the exact-amount UPI QR with GPay/PhonePe/Paytm, and submit your UTR.")
    with s3:
        with st.container(border=True):
            st.markdown("**3. Download Complete Build Kit**")
            st.caption("Access full code, circuit diagram, Bill of Materials, assembly guide, and troubleshooting.")

    st.markdown("### Featured Projects")
    feat_cols = st.columns(min(len(catalog), 3) or 1)
    for idx, proj in enumerate(catalog[:3]):
        with feat_cols[idx]:
            with st.container(border=True):
                st.markdown(
                    f"<span class='badge-pill'>{proj['grade_level']}</span>"
                    f"<span class='badge-pill'>{proj['difficulty']}</span>",
                    unsafe_allow_html=True,
                )
                st.markdown(f"**{proj['title']}**")
                st.caption(proj["short_brief"][:130] + "...")
                st.markdown(f"**₹{proj['price_inr']:,.0f}**")
                if st.button("View Brief", key=f"home_brief_{proj['id']}", use_container_width=True):
                    show_project_brief_modal(proj)

# =====================================================================
# 2. PROJECTS CATALOG PAGE (WITH GRADE, SUBJECT & DIFFICULTY FILTERS)
# =====================================================================
elif active == "Projects":
    st.subheader("STEM Projects Catalog")

    all_grades = sorted({p["grade_level"] for p in catalog})
    all_subjects = sorted({p["subject"] for p in catalog})
    all_diffs = ["Basic", "Intermediate", "Hard"]

    with st.expander("Filter & Search Projects", expanded=True):
        f1, f2, f3, f4 = st.columns([2, 1.5, 1.5, 1.2])
        with f1:
            search_q = st.text_input("Search keyword or expo name", placeholder="e.g., Solar, ESP32, Inspire, Blind...")
        with f2:
            sel_grades = st.multiselect("Grade / Level", all_grades)
        with f3:
            sel_subjects = st.multiselect("Subject Category", all_subjects)
        with f4:
            sel_diffs = st.multiselect("Difficulty", [d for d in all_diffs if d in {p["difficulty"] for p in catalog}])

    filtered = []
    for p in catalog:
        if sel_grades and p["grade_level"] not in sel_grades:
            continue
        if sel_subjects and p["subject"] not in sel_subjects:
            continue
        if sel_diffs and p["difficulty"] not in sel_diffs:
            continue
        if search_q:
            haystack = f"{p['title']} {p['short_brief']} {p['subject']} {p['expo_tags']}".lower()
            if search_q.lower().strip() not in haystack:
                continue
        filtered.append(p)

    st.caption(f"Showing **{len(filtered)}** project(s)")

    if not filtered:
        st.info("No projects match your current filters. Try clearing one of the dropdowns above.")
    else:
        # Responsive 2-column grid on desktop, automatically stacks to 1-column on mobile phones
        for row_start in range(0, len(filtered), 2):
            cols = st.columns(2)
            for offset, proj in enumerate(filtered[row_start : row_start + 2]):
                with cols[offset]:
                    with st.container(border=True):
                        img_src = decode_image_source(proj.get("thumbnail_data", ""))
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
                        st.caption(
                            f"🛠️ Est. Hardware Cost: **{proj['est_hardware_cost']}**  |  🏆 **{proj['expo_tags']}**"
                        )
                        st.caption("🔒 *Code, Circuit Diagram, BOM & Troubleshooting unlocked after payment*")

                        b1, b2 = st.columns(2)
                        with b1:
                            if st.button("View Details", key=f"det_{proj['id']}", use_container_width=True):
                                show_project_brief_modal(proj)
                        with b2:
                            if proj["id"] in st.session_state.cart:
                                if st.button("✓ In Cart (Remove)", key=f"rem_{proj['id']}", use_container_width=True):
                                    del st.session_state.cart[proj["id"]]
                                    st.rerun()
                            else:
                                if st.button(
                                    f"Add ₹{proj['price_inr']:,.0f}",
                                    key=f"add_{proj['id']}",
                                    type="primary",
                                    use_container_width=True,
                                ):
                                    st.session_state.cart[proj["id"]] = proj
                                    st.rerun()

# =====================================================================
# 3. CART & DYNAMIC UPI QR CHECKOUT
# =====================================================================
elif active == "Cart":
    st.subheader("Your Cart & UPI QR Checkout")

    if not st.session_state.cart:
        st.info("Your cart is currently empty.")
        if st.button("Browse STEM Projects", type="primary"):
            switch_page("Projects")
            st.rerun()
    else:
        if not st.session_state.pending_order_code:
            st.session_state.pending_order_code = f"STEM-{uuid.uuid4().hex[:6].upper()}"

        order_code = st.session_state.pending_order_code
        cart_items = list(st.session_state.cart.values())
        total_inr = sum(item["price_inr"] for item in cart_items)

        left_col, right_col = st.columns([1.2, 1])

        with left_col:
            st.markdown("#### 1. Selected Project Blueprints")
            for item in cart_items:
                with st.container(border=True):
                    ic1, ic2 = st.columns([4, 1])
                    with ic1:
                        st.markdown(f"**{item['title']}**")
                        st.caption(f"{item['grade_level']} • {item['subject']} • ₹{item['price_inr']:,.0f}")
                    with ic2:
                        if st.button("Remove", key=f"cart_del_{item['id']}"):
                            del st.session_state.cart[item["id"]]
                            st.rerun()
            st.metric("Total Payable Amount", f"₹{total_inr:,.2f}")

        with right_col:
            st.markdown("#### 2. Scan UPI QR & Submit Transaction ID")
            if st.secrets.get("upi_id", "yourupiid@okaxis") == "yourupiid@okaxis":
                st.warning("Demo UPI ID active (`yourupiid@okaxis`). Set your real `upi_id` in `.streamlit/secrets.toml`.")

            qr_png, upi_uri = build_upi_qr_and_link(total_inr, order_code)
            with st.container(border=True):
                q1, q2 = st.columns([1, 1.2])
                with q1:
                    st.image(qr_png, caption=f"Order Ref: {order_code}", width=200)
                with q2:
                    st.markdown(f"**Pay Exact Amount:** `₹{total_inr:,.2f}`")
                    st.markdown(f"**Order ID:** `{order_code}`")
                    st.caption("Scan with GPay, PhonePe, Paytm, or BHIM. On mobile, you can also tap the button below:")
                    st.link_button("Open UPI App Directly", upi_uri, use_container_width=True)

            with st.form("checkout_utr_form"):
                buyer_name = st.text_input("Your Full Name *")
                buyer_email = st.text_input("Email Address (used to unlock your files) *")
                buyer_phone = st.text_input("WhatsApp / Phone Number *")
                utr_number = st.text_input(
                    "12-Digit UPI Transaction ID / UTR *",
                    placeholder="e.g., 435618294012",
                )
                payment_note = st.text_input("UPI App Used / Optional Note", placeholder="e.g., Paid via GPay")
                submitted = st.form_submit_button("Submit Payment for Verification", type="primary", use_container_width=True)

                if submitted:
                    clean_utr = utr_number.strip()
                    clean_email = buyer_email.strip().lower()
                    if not (buyer_name.strip() and "@" in clean_email and len(buyer_phone.strip()) >= 8):
                        st.error("Please enter your valid name, email address, and phone number.")
                    elif not re.fullmatch(r"[A-Za-z0-9]{10,22}", clean_utr):
                        st.error("Please enter a valid 12-digit UPI UTR / Reference number from your payment receipt.")
                    else:
                        factory = get_session_factory()
                        try:
                            with factory() as session:
                                new_order = Order(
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
                                session.add(new_order)
                                session.commit()

                            st.session_state.last_submitted_order = (order_code, clean_email)
                            st.session_state.cart = {}
                            st.session_state.pending_order_code = None
                            switch_page("Unlock Purchases")
                            st.rerun()
                        except IntegrityError:
                            st.error("This UTR / Transaction ID has already been submitted. Check your Order status instead.")

# =====================================================================
# 4. BUYER VAULT — UNLOCK CODE, CIRCUIT, BOM & TROUBLESHOOTING
# =====================================================================
elif active == "Unlock Purchases":
    st.subheader("Unlock & Download Purchased Project Kits")
    default_code, default_email = st.session_state.get("last_submitted_order", ("", ""))

    if default_code:
        st.success(
            f"Order **{default_code}** submitted! Save your Order ID (`{default_code}`). "
            "Once your UTR is verified, your full engineering files unlock right here."
        )

    u1, u2, u3 = st.columns([1.5, 2, 1])
    with u1:
        lookup_code = st.text_input("Order ID", value=default_code, placeholder="STEM-XXXXXX")
    with u2:
        lookup_email = st.text_input("Registered Email", value=default_email, placeholder="you@example.com")
    with u3:
        st.write("")
        check_btn = st.button("Access My Kit", type="primary", use_container_width=True)

    if check_btn or (lookup_code and lookup_email):
        order, unlocked_projects = fetch_unlocked_projects_for_order(lookup_code, lookup_email)
        if not order:
            st.error("No order found matching that Order ID and Email.")
        elif order.status == "PENDING":
            st.warning(
                f"⏳ **Order {order.order_code} is awaiting UTR verification** (UTR: `{order.utr_number}`, Amount: `₹{order.total_amount:,.2f}`). "
                "Refresh or check back shortly after admin approval."
            )
        elif order.status == "REJECTED":
            st.error(
                f"Order {order.order_code} could not be matched to a valid UPI credit for UTR `{order.utr_number}`. "
                "Please contact support with your payment screenshot."
            )
        else:
            st.success(f"✅ Verified! Showing {len(unlocked_projects)} unlocked project kit(s) for **{order.buyer_name}**.")
            for proj in unlocked_projects:
                with st.container(border=True):
                    hdr1, hdr2 = st.columns([3, 1.2])
                    with hdr1:
                        st.markdown(f"### {proj.title}")
                    with hdr2:
                        kit_zip = build_project_kit_zip(proj)
                        st.download_button(
                            "⬇ Download Full Kit (.zip)",
                            data=kit_zip,
                            file_name=f"STEM_Kit_{proj.id}.zip",
                            mime="application/zip",
                            type="primary",
                            use_container_width=True,
                            key=f"zip_{proj.id}",
                        )

                    t_code, t_circuit, t_bom, t_guide, t_fix = st.tabs(
                        ["Source Code", "Circuit Diagram", "Bill of Materials", "Build Guidance", "Troubleshooting"]
                    )
                    with t_code:
                        st.code(proj.source_code, language=proj.code_language)
                    with t_circuit:
                        c_img = decode_image_source(proj.circuit_diagram_data)
                        if c_img:
                            st.image(c_img, caption="Circuit Diagram", use_container_width=True)
                        st.markdown(proj.circuit_notes)
                    with t_bom:
                        st.markdown(proj.bom_markdown)
                    with t_guide:
                        st.markdown(proj.build_guidance_markdown)
                    with t_fix:
                        st.markdown(proj.troubleshooting_markdown)

# =====================================================================
# 5. ADMIN PANEL — APPROVE UPI ORDERS & PUBLISH NEW STEM PROJECTS
# =====================================================================
elif active == "Admin":
    st.subheader("Seller Admin Dashboard")
    expected_pwd = st.secrets.get("admin_password", "ChangeThisStrongPassword123!")

    if not st.session_state.get("is_admin_authed"):
        pwd_input = st.text_input("Enter Admin Password", type="password")
        if st.button("Unlock Admin Panel", type="primary"):
            if hmac.compare_digest(pwd_input, expected_pwd):
                st.session_state.is_admin_authed = True
                st.rerun()
            else:
                st.error("Incorrect password.")
        st.stop()

    adm_orders, adm_add = st.tabs(["Verify UPI Orders", "Add New STEM Project"])
    factory = get_session_factory()

    with adm_orders:
        with factory() as session:
            orders = session.query(Order).order_by(Order.created_at.desc()).all()

        if not orders:
            st.info("No customer orders yet.")
        for ord_row in orders:
            badge = "🟡 PENDING" if ord_row.status == "PENDING" else ("🟢 APPROVED" if ord_row.status == "APPROVED" else "🔴 REJECTED")
            with st.expander(
                f"{badge} | {ord_row.order_code} | ₹{ord_row.total_amount:,.2f} | UTR: {ord_row.utr_number} | {ord_row.buyer_name}",
                expanded=(ord_row.status == "PENDING"),
            ):
                st.write(f"**Buyer:** {ord_row.buyer_name} (`{ord_row.buyer_email}` | 📞 `{ord_row.buyer_phone}`)")
                st.write(f"**Projects:** {', '.join(ord_row.project_titles)}")
                st.write(f"**Submitted UTR:** `{ord_row.utr_number}`  |  **Note:** {ord_row.payment_note or '—'}")

                ac1, ac2 = st.columns(2)
                with ac1:
                    if st.button("✅ Approve & Unlock Files", key=f"app_{ord_row.id}", type="primary", use_container_width=True):
                        with factory() as session:
                            db_ord = session.get(Order, ord_row.id)
                            db_ord.status = "APPROVED"
                            session.commit()
                        emailed = send_unlock_email_if_configured(
                            ord_row.buyer_email, ord_row.buyer_name, ord_row.order_code, ord_row.project_titles
                        )
                        st.toast("Order approved!" + (" Confirmation email sent." if emailed else ""))
                        st.rerun()
                with ac2:
                    if st.button("❌ Reject Invalid UTR", key=f"rej_{ord_row.id}", use_container_width=True):
                        with factory() as session:
                            db_ord = session.get(Order, ord_row.id)
                            db_ord.status = "REJECTED"
                            session.commit()
                        st.rerun()

    with adm_add:
        with st.form("new_project_form", clear_on_submit=True):
            st.markdown("#### Public Storefront Details (Visible Before Payment)")
            title = st.text_input("Project Title *")
            p1, p2, p3, p4 = st.columns(4)
            grade_level = p1.selectbox("Grade Level", ["School (6-8)", "High School (9-12)", "College / Diploma"])
            subject = p2.selectbox(
                "Subject Category",
                ["Robotics", "IoT", "AI & Vision", "Renewable Energy", "Electronics", "Automation & Drones"],
            )
            difficulty = p3.selectbox("Difficulty", ["Basic", "Intermediate", "Hard"])
            price_inr = p4.number_input("Blueprint Price (₹)", min_value=49.0, value=299.0, step=50.0)

            est_hw = st.text_input("Estimated Hardware Build Cost", value="₹800 – ₹1,400")
            expo_tags = st.text_input("Target Competitions / Expos", value="Science Exhibition, Inspire MANAK, Tech Fest")
            short_brief = st.text_area("Public Brief Overview (Do NOT paste secret code/wiring here) *")
            thumb_file = st.file_uploader("Project Preview Photo (Optional JPG/PNG)", type=["png", "jpg", "jpeg", "webp"])

            st.divider()
            st.markdown("#### 🔒 Locked Engineering Vault (Delivered Only After Approval)")
            code_lang = st.selectbox("Code Language", ["cpp", "python", "c", "javascript"])
            source_code = st.text_area("Complete Source Code *", height=180)
            circuit_file = st.file_uploader("Circuit Diagram Image (PNG/JPG)", type=["png", "jpg", "jpeg", "webp"])
            circuit_notes = st.text_area("Pin-to-Pin Wiring Notes *")
            bom_md = st.text_area("Bill of Materials (Markdown Table or Bullet List) *")
            guide_md = st.text_area("Step-by-Step Build & Presentation Guidance *")
            trouble_md = st.text_area("Troubleshooting Guide *")

            if st.form_submit_button("Publish Project to Store", type="primary", use_container_width=True):
                if not (title.strip() and short_brief.strip() and source_code.strip() and circuit_notes.strip()):
                    st.error("Please fill all required (*) fields.")
                else:
                    thumb_data = encode_uploaded_image(thumb_file) if thumb_file else ""
                    circ_data = encode_uploaded_image(circuit_file, max_px=1400) if circuit_file else ""
                    with factory() as session:
                        session.add(
                            Project(
                                title=title.strip(),
                                grade_level=grade_level,
                                subject=subject,
                                difficulty=difficulty,
                                price_inr=float(price_inr),
                                est_hardware_cost=est_hw.strip(),
                                expo_tags=expo_tags.strip(),
                                short_brief=short_brief.strip(),
                                thumbnail_data=thumb_data,
                                code_language=code_lang,
                                source_code=source_code,
                                circuit_diagram_data=circ_data,
                                circuit_notes=circuit_notes.strip(),
                                bom_markdown=bom_md.strip(),
                                build_guidance_markdown=guide_md.strip(),
                                troubleshooting_markdown=trouble_md.strip(),
                            )
                        )
                        session.commit()
                    st.success(f"Published '{title}'! Refresh or check the Projects tab.")
