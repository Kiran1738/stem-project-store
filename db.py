import datetime as dt
import re
from difflib import SequenceMatcher
import streamlit as st
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    JSON,
    String,
    Text,
    create_engine,
    func,
    inspect,
    text,
)
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# Multi-domain deliverable labels
MODULE_LABELS = {
    "bom": "Materials / Requirements List",
    "manual": "Project Guide, Report & Manual",
    "code": "Source Code / Scripts",
    "circuit": "Architecture / Circuit / Diagrams",
    "troubleshooting": "Troubleshooting & Viva Q&A",
    "videos": "Demo & Reference Videos",
    "resources": "Articles, Datasets & References",
}

SEARCH_STOP_WORDS = {
    "project", "projects", "model", "models", "kit", "kits", "for", "with",
    "using", "and", "the", "in", "on", "of", "to", "a", "an", "based",
    "topic", "topics", "idea", "ideas", "work", "making", "build",
}

SEARCH_SYNONYMS = {
    "ai": {"artificial", "intelligence", "ml", "machine", "learning", "vision", "deep", "nlp", "neural", "data"},
    "ml": {"machine", "learning", "ai", "prediction", "data", "classification", "python"},
    "iot": {"internet", "things", "smart", "esp32", "esp8266", "nodemcu", "arduino", "sensor", "wireless"},
    "arduino": {"uno", "nano", "mega", "microcontroller", "iot", "sensor", "embedded", "electronics"},
    "esp32": {"iot", "wifi", "wireless", "cam", "microcontroller", "smart", "embedded"},
    "software": {"coding", "code", "web", "app", "python", "fullstack", "database", "saas", "computer"},
    "web": {"website", "webapp", "fullstack", "frontend", "backend", "react", "javascript", "python", "html"},
    "app": {"mobile", "android", "ios", "webapp", "software", "flutter"},
    "mba": {"business", "management", "finance", "marketing", "hr", "strategy", "operations", "case", "postgraduate"},
    "bba": {"business", "management", "commerce", "marketing", "finance", "undergraduate"},
    "commerce": {"accounting", "finance", "economics", "banking", "tax", "business", "bcom", "market"},
    "bcom": {"commerce", "accounting", "finance", "economics", "banking"},
    "finance": {"financial", "banking", "stock", "investment", "valuation", "accounting", "commerce", "mba"},
    "marketing": {"brand", "digital", "consumer", "sales", "market", "business", "mba"},
    "btech": {"undergraduate", "college", "engineering", "capstone", "final", "diploma", "ieee", "degree"},
    "engineering": {"undergraduate", "college", "btech", "diploma", "technical", "prototype"},
    "school": {"classes", "grades", "junior", "senior", "secondary", "cbse", "icse", "science", "exhibition", "fair", "inspire"},
    "college": {"undergraduate", "postgraduate", "btech", "diploma", "degree", "mba", "bba", "bca", "mca", "symposium", "capstone"},
    "robotics": {"robot", "rover", "arm", "servo", "motor", "autonomous", "drone", "mechatronics"},
    "solar": {"renewable", "energy", "sun", "photovoltaic", "panel", "green", "power"},
    "hydraulic": {"pascal", "syringe", "fluid", "mechanical", "excavator", "bridge", "lift"},
    "arts": {"humanities", "design", "media", "psychology", "literature", "sociology", "creative"},
    "bio": {"biology", "biotech", "medical", "health", "healthcare", "environment", "science"},
    "agri": {"agriculture", "farming", "crop", "soil", "irrigation", "plant", "environment"},
}


def get_secret(key: str, default: str = "") -> str:
    """Safely reads from Streamlit Secrets without failing if a key is absent."""
    try:
        return str(st.secrets.get(key, default))
    except Exception:
        return default


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(180), nullable=False)
    grade_level = Column(String(60), nullable=False)
    subject = Column(String(80), nullable=False)
    difficulty = Column(String(40), nullable=False)
    price_inr = Column(Float, nullable=False)
    est_hardware_cost = Column(String(60), default="₹600 – ₹1,200")
    expo_tags = Column(String(180), default="Exhibition, Competition, Academic Submission")
    search_keywords = Column(Text, default="")
    short_brief = Column(Text, nullable=False)
    thumbnail_data = Column(Text, default="")

    vault_modules = Column(JSON, nullable=False, default=dict)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_code = Column(String(24), unique=True, nullable=False, index=True)
    buyer_name = Column(String(120), nullable=False)
    buyer_email = Column(String(160), nullable=False, index=True)
    buyer_phone = Column(String(30), nullable=False)
    project_ids = Column(JSON, nullable=False)
    project_titles = Column(JSON, nullable=False)
    total_amount = Column(Float, nullable=False)
    coupon_code = Column(String(40), default="")
    discount_amount = Column(Float, default=0.0)
    utr_number = Column(String(40), unique=True, nullable=False, index=True)
    payment_note = Column(String(250), default="")
    payment_screenshot = Column(Text, default="")
    admin_remark = Column(String(300), default="")
    status = Column(String(30), default="PENDING")  # PENDING, APPROVED, REJECTED
    created_at = Column(DateTime, default=dt.datetime.utcnow)


class Coupon(Base):
    __tablename__ = "coupons"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(40), unique=True, nullable=False, index=True)
    discount_type = Column(String(20), nullable=False, default="PERCENT")  # PERCENT or FLAT
    discount_value = Column(Float, nullable=False, default=10.0)
    min_order_amount = Column(Float, nullable=False, default=0.0)
    max_uses = Column(Integer, nullable=False, default=0)  # 0 = unlimited
    used_count = Column(Integer, nullable=False, default=0)
    expires_date = Column(String(20), default="")  # YYYY-MM-DD (IST), blank = no expiry
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)


def _ensure_schema_migrations(engine):
    """Adds newly introduced columns to existing SQLite/PostgreSQL tables safely."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    if "orders" in tables:
        existing_order_cols = {col["name"] for col in inspector.get_columns("orders")}
        with engine.begin() as conn:
            if "coupon_code" not in existing_order_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN coupon_code VARCHAR(40) DEFAULT ''"))
            if "discount_amount" not in existing_order_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN discount_amount FLOAT DEFAULT 0.0"))
            if "payment_screenshot" not in existing_order_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN payment_screenshot TEXT DEFAULT ''"))
            if "admin_remark" not in existing_order_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN admin_remark VARCHAR(300) DEFAULT ''"))

    if "projects" in tables:
        existing_proj_cols = {col["name"] for col in inspector.get_columns("projects")}
        with engine.begin() as conn:
            if "search_keywords" not in existing_proj_cols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN search_keywords TEXT DEFAULT ''"))


@st.cache_resource
def get_session_factory():
    db_url = get_secret("database_url", "sqlite:///stem_store_local.db").strip()
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif db_url.startswith("postgresql://") and "+psycopg2" not in db_url:
        db_url = db_url.replace("postgresql://", "postgresql+psycopg2://", 1)

    is_sqlite = db_url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine_kwargs = {"connect_args": connect_args, "pool_pre_ping": True}
    if not is_sqlite:
        engine_kwargs["pool_recycle"] = 300

    engine = create_engine(db_url, **engine_kwargs)
    Base.metadata.create_all(engine)
    _ensure_schema_migrations(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    _seed_demo_if_empty(factory)
    return factory


def _seed_demo_if_empty(factory):
    """Adds 2 starter projects only when the database is empty (deletable from Admin)."""
    with factory() as session:
        if session.query(Project.id).first() is not None:
            return

        demos = [
            Project(
                title="Pascal's Law 4-DOF Hydraulic Excavator Arm (No Electronics)",
                grade_level="School (Classes 6–10)",
                subject="Mechanical, Civil & Core Engineering",
                difficulty="Basic",
                price_inr=199.0,
                est_hardware_cost="₹350 – ₹550",
                expo_tags="Science Fair, Working Model, Inspire MANAK",
                search_keywords="hydraulics, syringe, fluid mechanics, physics model, jcb, crane, mechanical arm",
                short_brief=(
                    "Demonstrates fluid pressure transmission and mechanical advantage using syringe actuators "
                    "to lift, rotate, and scoop loads smoothly without batteries or microcontrollers."
                ),
                vault_modules={
                    "bom": {
                        "markdown": (
                            "| Item | Qty | Approx Cost |\n|---|---|---|\n"
                            "| 10ml & 20ml Medical Syringes (no needles) | 8 | ₹120 |\n"
                            "| 4mm Flexible Vinyl Tubing (2 meters) | 1 | ₹60 |\n"
                            "| 5mm MDF / Sunboard Sheets + Zip Ties | 1 set | ₹150 |"
                        )
                    },
                    "manual": {
                        "markdown": (
                            "1. **Bleed Air Underwater:** Fill each syringe-tube pair while submerged so no air pockets remain.\n"
                            "2. **Force Multiplication:** Connect a `10ml` control syringe to a `20ml` lifting syringe for higher torque."
                        ),
                        "pdf_url": "",
                        "pdf_b64": "",
                        "pdf_name": "",
                    },
                    "troubleshooting": {
                        "markdown": "* **Arm feels spongy:** Flush trapped air bubbles out of the vinyl tube.\n* **Viva Formula:** $P = F / A$."
                    },
                },
            ),
            Project(
                title="Dual-Axis Smart Solar Tracker with Live Power Telemetry",
                grade_level="Undergraduate / Degree / B.Tech",
                subject="Electronics, IoT & Robotics",
                difficulty="Intermediate",
                price_inr=349.0,
                est_hardware_cost="₹950 – ₹1,400",
                expo_tags="Tech Symposium, Green Energy Expo, Mini Project",
                search_keywords="arduino, ldr, servo, sun tracker, renewable energy, solar panel, eee, ece, iot",
                short_brief=(
                    "Tracks sunlight across horizontal and vertical axes using a 4-quadrant LDR sensor array "
                    "and dual servo motors to boost solar panel power output."
                ),
                vault_modules={
                    "bom": {
                        "markdown": (
                            "| Component | Qty | Approx Cost |\n|---|---|---|\n"
                            "| Arduino Nano | 1 | ₹300 |\n| MG90S Servo Motors + Pan-Tilt Bracket | 2 | ₹320 |\n"
                            "| LDR Sensors + 10kΩ Resistors | 4 each | ₹45 |\n| 6V 1W Solar Panel | 1 | ₹180 |"
                        )
                    },
                    "code": {
                        "language": "cpp",
                        "source": (
                            "#include <Servo.h>\nServo az, el;\nint posAz = 90, posEl = 90;\n"
                            "void setup() { az.attach(9); el.attach(10); az.write(posAz); el.write(posEl); }\n"
                            "void loop() {\n"
                            "  int top = (analogRead(A0) + analogRead(A1)) / 2;\n"
                            "  int bot = (analogRead(A2) + analogRead(A3)) / 2;\n"
                            "  if (abs(top - bot) > 30) { posEl = constrain(posEl + (top > bot ? 1 : -1), 20, 160); el.write(posEl); }\n"
                            "  delay(30);\n}"
                        ),
                        "repo_url": "",
                    },
                    "circuit": {
                        "diagram_data": "",
                        "notes": "Connect 4 LDR voltage dividers to A0–A3. Power both servos from an external 5V 2A supply sharing common GND with Arduino.",
                    },
                },
            ),
        ]
        session.add_all(demos)
        session.commit()


@st.cache_data(ttl=600, show_spinner=False)
def fetch_public_catalog() -> list[dict]:
    """Cached in RAM for snappy browsing & search; strips locked vault blobs from public views."""
    factory = get_session_factory()
    with factory() as session:
        projects = session.query(Project).order_by(Project.id.desc()).all()
        catalog = []
        for p in projects:
            mods = p.vault_modules or {}
            badges = [MODULE_LABELS[k] for k in MODULE_LABELS if k in mods]
            price_val = float(p.price_inr)
            kw_str = (p.search_keywords or "").strip()
            free_tag = " free zero cost " if price_val <= 0 else ""

            title_l = p.title.lower()
            kw_l = f"{kw_str} {p.expo_tags or ''}{free_tag}".lower()
            meta_l = f"{p.subject} {p.grade_level} {p.difficulty}".lower()
            brief_l = f"{p.short_brief} {' '.join(badges)}".lower()
            vocab = tuple(set(re.findall(r"[a-z0-9+#]{3,}", f"{title_l} {kw_l} {meta_l} {brief_l}")))

            catalog.append({
                "id": p.id,
                "title": p.title,
                "grade_level": p.grade_level,
                "subject": p.subject,
                "difficulty": p.difficulty,
                "price_inr": price_val,
                "est_hardware_cost": p.est_hardware_cost,
                "expo_tags": p.expo_tags,
                "search_keywords": kw_str,
                "short_brief": p.short_brief,
                "thumbnail_data": p.thumbnail_data,
                "included_badges": badges,
                "_title_l": title_l,
                "_kw_l": kw_l,
                "_meta_l": meta_l,
                "_brief_l": brief_l,
                "_vocab": vocab,
            })
        return catalog


def clear_catalog_cache():
    """Refreshes the in-memory catalog cache when Admin creates, edits, or deletes a project."""
    fetch_public_catalog.clear()


def search_and_filter_catalog(
    catalog: list[dict],
    search_q: str = "",
    sel_grades: list[str] | None = None,
    sel_subjects: list[str] | None = None,
    sel_diffs: list[str] | None = None,
    sort_by: str = "Best Match / Newest",
) -> list[dict]:
    """Multi-keyword, synonym-aware, typo-tolerant search & filter engine."""
    base = [
        p for p in catalog
        if (not sel_grades or p["grade_level"] in sel_grades)
        and (not sel_subjects or p["subject"] in sel_subjects)
        and (not sel_diffs or p["difficulty"] in sel_diffs)
    ]

    q = (search_q or "").lower().strip()
    if not q:
        if sort_by == "Price: Low to High":
            return sorted(base, key=lambda x: x["price_inr"])
        if sort_by == "Price: High to Low":
            return sorted(base, key=lambda x: x["price_inr"], reverse=True)
        return base

    raw_tokens = re.findall(r"[a-z0-9+#]+", q)
    tokens = [t for t in raw_tokens if t not in SEARCH_STOP_WORDS] or raw_tokens
    if not tokens:
        return base

    scored_all_tokens = []
    scored_partial = []

    for p in base:
        title_l = p["_title_l"]
        kw_l = p["_kw_l"]
        meta_l = p["_meta_l"]
        brief_l = p["_brief_l"]
        vocab = p["_vocab"]

        score = 0.0
        matched_tokens = 0

        if q in title_l:
            score += 60.0
        if q in kw_l:
            score += 45.0
        elif q in meta_l or q in brief_l:
            score += 22.0

        for tok in tokens:
            tok_score = 0.0
            if tok in title_l:
                tok_score = 25.0
            elif tok in kw_l:
                tok_score = 20.0
            elif tok in meta_l:
                tok_score = 15.0
            elif tok in brief_l:
                tok_score = 9.0

            if tok_score == 0.0:
                syns = SEARCH_SYNONYMS.get(tok)
                if syns:
                    for syn in syns:
                        if syn in title_l or syn in kw_l or syn in meta_l or syn in brief_l:
                            tok_score = 8.5
                            break

            if tok_score == 0.0 and len(tok) >= 4:
                best_ratio = max(
                    (
                        SequenceMatcher(None, tok, w).ratio()
                        for w in vocab
                        if abs(len(w) - len(tok)) <= 2 and w[0] == tok[0]
                    ),
                    default=0.0,
                )
                if best_ratio >= 0.76:
                    tok_score = 7.5 * best_ratio

            if tok_score > 0.0:
                matched_tokens += 1
                score += tok_score

        if matched_tokens == len(tokens):
            score += 30.0
            scored_all_tokens.append((score, p))
        elif matched_tokens > 0 and len(tokens) > 1 and matched_tokens >= (len(tokens) + 1) // 2:
            scored_partial.append((score, p))

    scored_all_tokens.sort(key=lambda item: (-item[0], -item[1]["id"]))
    scored_partial.sort(key=lambda item: (-item[0], -item[1]["id"]))

    results = [p for _, p in scored_all_tokens]
    if len(results) < 3:
        results.extend(p for _, p in scored_partial)

    if sort_by == "Price: Low to High":
        results.sort(key=lambda x: x["price_inr"])
    elif sort_by == "Price: High to Low":
        results.sort(key=lambda x: x["price_inr"], reverse=True)

    return results


def fetch_live_projects_by_ids(project_ids: list[int]) -> list[dict]:
    """Re-fetches live titles and prices directly from PostgreSQL during Cart & Checkout."""
    if not project_ids:
        return []
    factory = get_session_factory()
    with factory() as session:
        rows = session.query(Project).filter(Project.id.in_(project_ids)).all()
        by_id = {}
        for p in rows:
            mods = p.vault_modules or {}
            badges = [MODULE_LABELS[k] for k in MODULE_LABELS if k in mods]
            by_id[p.id] = {
                "id": p.id,
                "title": p.title,
                "grade_level": p.grade_level,
                "subject": p.subject,
                "difficulty": p.difficulty,
                "price_inr": float(p.price_inr),
                "est_hardware_cost": p.est_hardware_cost,
                "expo_tags": p.expo_tags,
                "short_brief": p.short_brief,
                "thumbnail_data": p.thumbnail_data,
                "included_badges": badges,
            }
        return [by_id[pid] for pid in project_ids if pid in by_id]


def evaluate_coupon(code: str, subtotal_inr: float, session=None) -> dict:
    """Validates an admin-created coupon against live database rules and computes the discount."""
    clean_code = (code or "").strip().upper()
    if not clean_code:
        return {"valid": False, "message": "Please enter a coupon code.", "discount": 0.0, "code": ""}

    own_session = session is None
    if own_session:
        factory = get_session_factory()
        session = factory()

    try:
        coupon = session.query(Coupon).filter(Coupon.code == clean_code).first()
        if not coupon:
            return {"valid": False, "message": f"Coupon '{clean_code}' is not valid.", "discount": 0.0, "code": clean_code}
        if not coupon.is_active:
            return {"valid": False, "message": f"Coupon '{clean_code}' is currently inactive.", "discount": 0.0, "code": clean_code}

        today_ist = dt.datetime.now(IST).strftime("%Y-%m-%d")
        exp_str = (coupon.expires_date or "").strip()
        if exp_str and today_ist > exp_str:
            return {"valid": False, "message": f"Coupon '{clean_code}' expired on {exp_str}.", "discount": 0.0, "code": clean_code}

        max_u = int(coupon.max_uses or 0)
        used_u = int(coupon.used_count or 0)
        if max_u > 0 and used_u >= max_u:
            return {"valid": False, "message": f"Coupon '{clean_code}' has reached its usage limit.", "discount": 0.0, "code": clean_code}

        min_req = float(coupon.min_order_amount or 0.0)
        if subtotal_inr < min_req:
            return {
                "valid": False,
                "message": f"Coupon '{clean_code}' requires a minimum cart subtotal of ₹{min_req:,.0f}.",
                "discount": 0.0,
                "code": clean_code,
            }

        if coupon.discount_type == "PERCENT":
            raw_disc = subtotal_inr * (float(coupon.discount_value) / 100.0)
            rule_label = f"{coupon.discount_value:g}% OFF"
        else:
            raw_disc = float(coupon.discount_value)
            rule_label = f"₹{coupon.discount_value:,.0f} OFF"

        discount = round(min(max(0.0, raw_disc), max(0.0, subtotal_inr)), 2)
        return {
            "valid": True,
            "message": f"Coupon {clean_code} ({rule_label}) applied — you save ₹{discount:,.2f}!",
            "discount": discount,
            "code": clean_code,
            "coupon_id": coupon.id,
        }
    finally:
        if own_session:
            session.close()


def fetch_unlocked_projects_for_order(
    buyer_email: str,
    order_code: str = "",
    utr_number: str = "",
) -> tuple[Order | None, list[Project]]:
    """Unlocks deliverables via (Order ID + Email) OR (12-Digit UTR + Email) when APPROVED."""
    clean_email = (buyer_email or "").strip().lower()
    clean_order = (order_code or "").strip().upper()
    clean_utr = (utr_number or "").strip()

    if not clean_email or (not clean_order and not clean_utr):
        return None, []

    factory = get_session_factory()
    with factory() as session:
        base_q = session.query(Order).filter(func.lower(Order.buyer_email) == clean_email)
        if clean_order:
            order = base_q.filter(func.upper(Order.order_code) == clean_order).first()
            if not order and not any(clean_order.startswith(pfx) for pfx in ("STEM-", "PRJ-", "PRJX-")):
                order = (
                    session.query(Order)
                    .filter(
                        func.lower(Order.buyer_email) == clean_email,
                        func.lower(Order.utr_number) == clean_order.lower(),
                    )
                    .first()
                )
        else:
            order = base_q.filter(func.lower(Order.utr_number) == clean_utr.lower()).first()

        if not order or order.status != "APPROVED":
            return order, []

        unlocked = session.query(Project).filter(Project.id.in_(order.project_ids)).all()
        return order, unlocked
