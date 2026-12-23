import datetime as dt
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

# The 7 modular building blocks you can mix and match per project in the Admin tab
MODULE_LABELS = {
    "bom": "Bill of Materials",
    "manual": "Build Manual & Guide",
    "code": "Source Code",
    "circuit": "Circuit / Technical Diagram",
    "troubleshooting": "Troubleshooting & Viva Tips",
    "videos": "Reference Video(s)",
    "resources": "Articles & Websites",
}


def get_secret(key: str, default: str = "") -> str:
    """Safely reads from Streamlit Secrets without crashing if a key is absent."""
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
    expo_tags = Column(String(180), default="Science Exhibition, Tech Expo")
    short_brief = Column(Text, nullable=False)
    thumbnail_data = Column(Text, default="")

    # Stores ONLY the deliverables selected for this specific project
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
    if "orders" in inspector.get_table_names():
        existing_cols = {col["name"] for col in inspector.get_columns("orders")}
        with engine.begin() as conn:
            if "coupon_code" not in existing_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN coupon_code VARCHAR(40) DEFAULT ''"))
            if "discount_amount" not in existing_cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN discount_amount FLOAT DEFAULT 0.0"))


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
                grade_level="School (Grades 6-8)",
                subject="Mechanical & Physics",
                difficulty="Basic",
                price_inr=199.0,
                est_hardware_cost="₹350 – ₹550",
                expo_tags="Junior Science Fair, Physics Working Model, Inspire MANAK",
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
                    "videos": [
                        {"title": "Syringe Bleeding & Joint Assembly Demo", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}
                    ],
                    "resources": [
                        {"title": "NASA Glenn Guide to Pascal's Principle", "url": "https://www.grc.nasa.gov/"}
                    ],
                },
            ),
            Project(
                title="Dual-Axis Smart Solar Tracker with OLED Telemetry",
                grade_level="High School (Grades 9-12)",
                subject="Renewable Energy",
                difficulty="Intermediate",
                price_inr=349.0,
                est_hardware_cost="₹950 – ₹1,400",
                expo_tags="CBSE Science Exhibition, Green Energy Expo, Tech Symposium",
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
                    "manual": {
                        "markdown": "Zero both servos to `90°` before attaching horns, and place cardboard cross-baffles between the 4 LDRs.",
                        "pdf_url": "",
                        "pdf_b64": "",
                        "pdf_name": "",
                    },
                    "troubleshooting": {
                        "markdown": "* **Servos jitter:** Increase deadband threshold from `30` to `45` and add a `100µF` capacitor across 5V and GND."
                    },
                },
            ),
        ]
        session.add_all(demos)
        session.commit()


def fetch_public_catalog() -> list[dict]:
    """Returns ONLY public summary fields + badge names; locked vault content stays on the server."""
    factory = get_session_factory()
    with factory() as session:
        projects = session.query(Project).order_by(Project.id.desc()).all()
        catalog = []
        for p in projects:
            mods = p.vault_modules or {}
            badges = [MODULE_LABELS[k] for k in MODULE_LABELS if k in mods]
            catalog.append({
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
            })
        return catalog


def fetch_live_projects_by_ids(project_ids: list[int]) -> list[dict]:
    """Re-fetches authoritative titles and prices directly from PostgreSQL for Cart & Checkout."""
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
            # Fallback if a student accidentally pasted their 12-digit UTR into the Order ID field
            if not order and not clean_order.startswith("STEM-"):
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
