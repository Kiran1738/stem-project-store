import datetime as dt
import streamlit as st
from sqlalchemy import Column, DateTime, Float, Integer, JSON, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()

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
    """Safely reads from .streamlit/secrets.toml without crashing if the file is missing."""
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
    utr_number = Column(String(40), unique=True, nullable=False)
    payment_note = Column(String(250), default="")
    status = Column(String(30), default="PENDING")  # PENDING, APPROVED, REJECTED
    created_at = Column(DateTime, default=dt.datetime.utcnow)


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
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    _seed_demo_if_empty(factory)
    return factory


def _seed_demo_if_empty(factory):
    """Adds 2 starter projects only when the database is empty (deletable from the Admin tab)."""
    with factory() as session:
        if session.query(Project.id).first() is not None:
            return

        demos = [
            Project(
                title="Pascal's Law 4-DOF Hydraulic Excavator Arm (No Electronics)",
                grade_level="School (6-8)",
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
                grade_level="High School (9-12)",
                subject="Renewable Energy & IoT",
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
    """Sends ONLY public summary fields + badge names to the storefront; secret content stays on the server."""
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
                "price_inr": p.price_inr,
                "est_hardware_cost": p.est_hardware_cost,
                "expo_tags": p.expo_tags,
                "short_brief": p.short_brief,
                "thumbnail_data": p.thumbnail_data,
                "included_badges": badges,
            })
        return catalog


def fetch_unlocked_projects_for_order(order_code: str, buyer_email: str) -> tuple[Order | None, list[Project]]:
    """Releases vault_modules ONLY when Order ID + Email match AND status is APPROVED."""
    factory = get_session_factory()
    with factory() as session:
        order = (
            session.query(Order)
            .filter(
                Order.order_code == order_code.strip().upper(),
                Order.buyer_email == buyer_email.strip().lower(),
            )
            .first()
        )
        if not order or order.status != "APPROVED":
            return order, []
        unlocked = session.query(Project).filter(Project.id.in_(order.project_ids)).all()
        return order, unlocked
