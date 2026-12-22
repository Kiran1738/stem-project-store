import datetime as dt
import streamlit as st
from sqlalchemy import Column, DateTime, Float, Integer, JSON, String, Text, create_engine, select
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


class Project(Base):
    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(180), nullable=False)
    grade_level = Column(String(60), nullable=False)       # School (6-8), High School (9-12), College / Diploma
    subject = Column(String(80), nullable=False)           # Robotics, IoT, AI & Vision, Renewable Energy, Electronics
    difficulty = Column(String(40), nullable=False)        # Basic, Intermediate, Hard
    price_inr = Column(Float, nullable=False)
    est_hardware_cost = Column(String(60), default="₹800 - ₹1,500")
    expo_tags = Column(String(180), default="Science Fair, Inspire Awards, College Tech Fest")
    short_brief = Column(Text, nullable=False)
    thumbnail_data = Column(Text, default="")              # URL or compressed base64 image

    # --- STRICTLY LOCKED VAULT FIELDS (Only fetched after payment approval) ---
    code_language = Column(String(40), default="cpp")
    source_code = Column(Text, nullable=False)
    circuit_diagram_data = Column(Text, default="")        # URL or compressed base64 diagram
    circuit_notes = Column(Text, nullable=False)
    bom_markdown = Column(Text, nullable=False)
    build_guidance_markdown = Column(Text, nullable=False)
    troubleshooting_markdown = Column(Text, nullable=False)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_code = Column(String(24), unique=True, nullable=False, index=True)
    buyer_name = Column(String(120), nullable=False)
    buyer_email = Column(String(160), nullable=False, index=True)
    buyer_phone = Column(String(30), nullable=False)
    project_ids = Column(JSON, nullable=False)             # List of purchased project IDs
    project_titles = Column(JSON, nullable=False)
    total_amount = Column(Float, nullable=False)
    utr_number = Column(String(40), unique=True, nullable=False)
    payment_note = Column(String(250), default="")
    status = Column(String(30), default="PENDING")         # PENDING, APPROVED, REJECTED
    created_at = Column(DateTime, default=dt.datetime.utcnow)


@st.cache_resource
def get_session_factory():
    db_url = st.secrets.get("database_url", "sqlite:///stem_store_local.db")
    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif db_url.startswith("postgresql://") and "+psycopg2" not in db_url:
        db_url = db_url.replace("postgresql://", "postgresql+psycopg2://", 1)

    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, connect_args=connect_args, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    _seed_initial_projects(factory)
    return factory


def _seed_initial_projects(factory):
    """Populates 3 sample STEM projects on first run so you can test the store immediately."""
    with factory() as session:
        if session.query(Project.id).first() is not None:
            return

        samples = [
            Project(
                title="Dual-Axis Smart Solar Tracker with Live Power Telemetry",
                grade_level="High School (9-12)",
                subject="Renewable Energy",
                difficulty="Intermediate",
                price_inr=349.0,
                est_hardware_cost="₹950 – ₹1,400",
                expo_tags="CBSE Science Exhibition, Inspire MANAK, Green Energy Expo",
                short_brief=(
                    "Automatically aligns a solar panel across horizontal and vertical axes using 4 LDR sensors "
                    "and dual servo motors, boosting light capture compared to fixed panels while displaying real-time "
                    "voltage and current on an OLED screen."
                ),
                code_language="cpp",
                source_code=(
                    "#include <Servo.h>\n"
                    "Servo horizontal; Servo vertical;\n"
                    "int servoh = 90, servov = 90;\n"
                    "const int ldrTL = A0, ldrTR = A1, ldrBL = A2, ldrBR = A3;\n\n"
                    "void setup() {\n"
                    "  horizontal.attach(9); vertical.attach(10);\n"
                    "  horizontal.write(servoh); vertical.write(servov);\n"
                    "}\n\n"
                    "void loop() {\n"
                    "  int tl = analogRead(ldrTL), tr = analogRead(ldrTR);\n"
                    "  int bl = analogRead(ldrBL), br = analogRead(ldrBR);\n"
                    "  int avgTop = (tl + tr) / 2, avgBot = (bl + br) / 2;\n"
                    "  int avgLeft = (tl + bl) / 2, avgRight = (tr + br) / 2;\n"
                    "  if (abs(avgTop - avgBot) > 25) {\n"
                    "    servov = constrain(servov + (avgTop > avgBot ? 1 : -1), 20, 160);\n"
                    "    vertical.write(servov);\n"
                    "  }\n"
                    "  if (abs(avgLeft - avgRight) > 25) {\n"
                    "    servoh = constrain(servoh + (avgLeft > avgRight ? 1 : -1), 15, 165);\n"
                    "    horizontal.write(servoh);\n"
                    "  }\n"
                    "  delay(30);\n"
                    "}"
                ),
                circuit_notes=(
                    "1. Connect 4 LDRs in voltage-divider configuration with 10kΩ pull-down resistors to A0–A3.\n"
                    "2. Power the two MG90S/SG90 servos via an external 5V 2A buck regulator (do NOT power both servos from Arduino 5V pin; share common GND).\n"
                    "3. Connect Servo signal pins to D9 (Azimuth) and D10 (Elevation)."
                ),
                bom_markdown=(
                    "| Component | Qty | Approx Cost |\n|---|---|---|\n"
                    "| Arduino Uno / Nano | 1 | ₹350 |\n| SG90 / MG90S Servo Motors | 2 | ₹240 |\n"
                    "| 5mm LDR Photoresistors + 10kΩ Resistors | 4 each | ₹40 |\n"
                    "| 6V 1W Mini Solar Panel | 1 | ₹180 |\n| Pan-Tilt Bracket + Foamboard Base | 1 set | ₹160 |"
                ),
                build_guidance_markdown=(
                    "1. **Cross-Baffle Assembly:** Cut two opaque cardboard fins in a `+` shape and place the 4 LDRs in each quadrant so shadows create strong directional contrast.\n"
                    "2. **Servo Zeroing:** Run `setup()` before screwing on servo horns so both axes start centered at `90°`.\n"
                    "3. **Expo Demo Tip:** Keep a phone flashlight handy—judges love watching the panel smoothly chase the beam!"
                ),
                troubleshooting_markdown=(
                    "* **Servos jitter continuously:** Increase deadband threshold from `25` to `45` in `loop()` or add a `100µF` capacitor across 5V and GND.\n"
                    "* **Panel moves away from light:** Swap `ldrTL`/`ldrBR` analog pin assignments or invert `+1` / `-1` direction."
                ),
            ),
            Project(
                title="Ultrasonic Blind Stick with Water Puddle & Obstacle Haptic Alerts",
                grade_level="School (6-8)",
                subject="Electronics",
                difficulty="Basic",
                price_inr=199.0,
                est_hardware_cost="₹500 – ₹750",
                expo_tags="School Science Fair, Assistive Tech Theme, Junior Expo",
                short_brief=(
                    "Lightweight assistive walking stick that warns visually impaired users of waist-high and ground "
                    "obstacles using variable-pulse buzzer/vibration alerts plus a tip moisture probe to detect puddles."
                ),
                code_language="cpp",
                source_code=(
                    "const int TRIG = 6, ECHO = 7, WATER_PIN = A0, BUZZER = 8;\n"
                    "void setup() { pinMode(TRIG, OUTPUT); pinMode(ECHO, INPUT); pinMode(BUZZER, OUTPUT); }\n"
                    "void loop() {\n"
                    "  digitalWrite(TRIG, LOW); delayMicroseconds(2);\n"
                    "  digitalWrite(TRIG, HIGH); delayMicroseconds(10); digitalWrite(TRIG, LOW);\n"
                    "  long distCm = pulseIn(ECHO, HIGH, 25000) * 0.034 / 2;\n"
                    "  int wet = analogRead(WATER_PIN);\n"
                    "  if (wet > 450) { tone(BUZZER, 2200, 150); delay(200); }\n"
                    "  else if (distCm > 0 && distCm < 80) { tone(BUZZER, 1200, 80); delay(distCm * 4); }\n"
                    "  else { delay(100); }\n"
                    "}"
                ),
                circuit_notes=(
                    "HC-SR04 VCC -> 5V, GND -> GND, TRIG -> D6, ECHO -> D7. Rain/Water sensor AO -> A0. Active piezo buzzer + coin vibration motor (via BC547 transistor) -> D8."
                ),
                bom_markdown=(
                    "| Component | Qty | Approx Cost |\n|---|---|---|\n"
                    "| Arduino Nano + USB Cable | 1 | ₹280 |\n| HC-SR04 Ultrasonic Sensor | 1 | ₹75 |\n"
                    "| Soil/Water Droplet Sensor Module | 1 | ₹55 |\n| 5V Piezo Buzzer + Coin Vibrator | 1 | ₹60 |\n"
                    "| PVC Pipe (3 ft) + 9V Battery Clip | 1 | ₹110 |"
                ),
                build_guidance_markdown=(
                    "1. Mount the HC-SR04 angled slightly downward (`15°`) at knee height on the PVC cane.\n"
                    "2. Fix the water sensor pads 1 cm above the rubber ferrule tip so it touches puddles without scraping dry floors."
                ),
                troubleshooting_markdown=(
                    "* **False obstacle triggers indoors:** Ultrasonic cone is ~15°; keep sensor clear of loose wires.\n"
                    "* **9V battery drains fast:** Use a 2x18650 Li-ion holder or switch off via inline rocker switch between judge visits."
                ),
            ),
            Project(
                title="ESP32-CAM + Edge AI Smart Waste Segregator (Wet / Dry / Metal)",
                grade_level="College / Diploma",
                subject="AI & Vision",
                difficulty="Hard",
                price_inr=699.0,
                est_hardware_cost="₹1,800 – ₹2,600",
                expo_tags="Engineering Symposium, Smart City Hackathon, Final/Mini Project",
                short_brief=(
                    "Multi-modal smart bin combining inductive proximity sensing, capacitive moisture sensing, and "
                    "camera classification with live MQTT fill-level dashboarding for municipal waste routing."
                ),
                code_language="cpp",
                source_code=(
                    "// ESP32 Sorting Controller Sketch\n"
                    "#include <ESP32Servo.h>\n"
                    "Servo chuteServo; Servo flapServo;\n"
                    "const int PIN_INDUCTIVE = 34, PIN_MOISTURE = 35, PIN_IR_OBJ = 32;\n\n"
                    "void routeToBin(int angle) {\n"
                    "  chuteServo.write(angle); delay(500);\n"
                    "  flapServo.write(110); delay(900); flapServo.write(10); delay(400);\n"
                    "}\n\n"
                    "void setup() {\n"
                    "  pinMode(PIN_INDUCTIVE, INPUT); pinMode(PIN_IR_OBJ, INPUT);\n"
                    "  chuteServo.attach(13); flapServo.attach(12);\n"
                    "  chuteServo.write(90); flapServo.write(10);\n"
                    "}\n\n"
                    "void loop() {\n"
                    "  if (digitalRead(PIN_IR_OBJ) == LOW) {\n"
                    "    delay(400);\n"
                    "    if (digitalRead(PIN_INDUCTIVE) == LOW) routeToBin(20);       // Metal Bin\n"
                    "    else if (analogRead(PIN_MOISTURE) < 2300) routeToBin(90);    // Wet Organic Bin\n"
                    "    else routeToBin(160);                                        // Dry Recyclable Bin\n"
                    "  }\n"
                    "  delay(100);\n"
                    "}"
                ),
                circuit_notes=(
                    "Inductive sensor LJ12A3-4-Z/BX requires 6–12V DC supply; step down its signal line using an optocoupler (PC817) or 10kΩ/20kΩ resistor divider before feeding ESP32 GPIO 34 (3.3V max!)."
                ),
                bom_markdown=(
                    "| Component | Qty | Approx Cost |\n|---|---|---|\n"
                    "| ESP32 DevKit V1 | 1 | ₹420 |\n| LJ12A3-4-Z/BX Inductive Metal Sensor | 1 | ₹240 |\n"
                    "| Capacitive Moisture Sensor + IR Obstacle Sensor | 1 each | ₹160 |\n"
                    "| MG996R High-Torque Metal Gear Servos | 2 | ₹580 |\n| 12V 2A Adapter + LM2596 Buck Converter | 1 | ₹290 |"
                ),
                build_guidance_markdown=(
                    "1. Build a 3-compartment circular base (`0°`, `90°`, `180°`) and mount the rotating chute above the center.\n"
                    "2. Calibrate `PIN_MOISTURE` threshold using dry paper vs. damp peel before locking values."
                ),
                troubleshooting_markdown=(
                    "* **ESP32 brownout reset when MG996R moves:** Set LM2596 output to `5.2V` dedicated to servo rails; power ESP32 `VIN` separately.\n"
                    "* **Inductive sensor misses thin foil:** Keep sensing gap under `3mm` on the inspection platform."
                ),
            ),
        ]
        session.add_all(samples)
        session.commit()


def fetch_public_catalog() -> list[dict]:
    """Returns ONLY public marketing fields — locked code/BOM/circuits stay on the server."""
    factory = get_session_factory()
    with factory() as session:
        rows = session.execute(
            select(
                Project.id,
                Project.title,
                Project.grade_level,
                Project.subject,
                Project.difficulty,
                Project.price_inr,
                Project.est_hardware_cost,
                Project.expo_tags,
                Project.short_brief,
                Project.thumbnail_data,
            ).order_by(Project.id.desc())
        ).all()
        return [dict(r._mapping) for r in rows]


def fetch_unlocked_projects_for_order(order_code: str, buyer_email: str) -> tuple[Order | None, list[Project]]:
    """Verifies order ownership & status; returns full engineering vault ONLY if APPROVED."""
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
        if not order:
            return None, []
        if order.status != "APPROVED":
            return order, []

        unlocked = session.query(Project).filter(Project.id.in_(order.project_ids)).all()
        return order, unlocked
