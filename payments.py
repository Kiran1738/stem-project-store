import base64
import io
import smtplib
import urllib.parse
import zipfile
from email.message import EmailMessage
import qrcode
import streamlit as st
from PIL import Image


def build_upi_qr_and_link(amount_inr: float, order_code: str) -> tuple[bytes, str]:
    """Generates an exact-amount NPCI UPI URI and returns (PNG bytes, deep-link URI)."""
    upi_id = st.secrets.get("upi_id", "yourupiid@okaxis").strip()
    payee_name = st.secrets.get("payee_name", "STEM Projects Lab").strip()

    params = {
        "pa": upi_id,
        "pn": payee_name,
        "am": f"{amount_inr:.2f}",
        "cu": "INR",
        "tn": f"Order {order_code}",
    }
    upi_uri = f"upi://pay?{urllib.parse.urlencode(params, quote_via=urllib.parse.quote)}"

    qr = qrcode.QRCode(version=1, box_size=8, border=2)
    qr.add_data(upi_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0F172A", back_color="white")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), upi_uri


def encode_uploaded_image(uploaded_file, max_px: int = 900) -> str:
    """Compresses an uploaded image into a compact WebP data URI for database storage."""
    img = Image.open(uploaded_file).convert("RGB")
    img.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=80)
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return f"data:image/webp;base64,{b64}"


def decode_image_source(src: str):
    """Accepts either a regular https:// image URL or a stored base64 data URI."""
    if not src:
        return None
    if src.startswith("data:image/"):
        _, b64_part = src.split(",", 1)
        return base64.b64decode(b64_part)
    return src


def build_project_kit_zip(project) -> bytes:
    """Packages unlocked code, BOM, circuit diagram, build steps & troubleshooting into a .zip."""
    ext_map = {"cpp": "ino", "python": "py", "c": "c", "javascript": "js"}
    ext = ext_map.get(project.code_language.lower(), "txt")
    safe_slug = "".join(ch if ch.isalnum() else "_" for ch in project.title)[:40].strip("_")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{safe_slug}/1_Source_Code.{ext}", project.source_code)
        zf.writestr(
            f"{safe_slug}/2_Circuit_Connections.md",
            f"# Circuit Connections — {project.title}\n\n{project.circuit_notes}\n",
        )
        zf.writestr(
            f"{safe_slug}/3_Bill_of_Materials.md",
            f"# Bill of Materials — {project.title}\n\n{project.bom_markdown}\n",
        )
        zf.writestr(
            f"{safe_slug}/4_Step_By_Step_Build_Guide.md",
            f"# Build & Exhibition Guide — {project.title}\n\n{project.build_guidance_markdown}\n",
        )
        zf.writestr(
            f"{safe_slug}/5_Troubleshooting.md",
            f"# Troubleshooting — {project.title}\n\n{project.troubleshooting_markdown}\n",
        )
        if project.circuit_diagram_data and project.circuit_diagram_data.startswith("data:image/"):
            img_bytes = decode_image_source(project.circuit_diagram_data)
            zf.writestr(f"{safe_slug}/Circuit_Diagram.webp", img_bytes)

    return buf.getvalue()


def send_unlock_email_if_configured(buyer_email: str, buyer_name: str, order_code: str, titles: list[str]) -> bool:
    """Sends an automated unlock email via Gmail SMTP if smtp_email & smtp_app_password are set."""
    sender = st.secrets.get("smtp_email", "").strip()
    app_pwd = st.secrets.get("smtp_app_password", "").strip()
    if not sender or not app_pwd:
        return False

    msg = EmailMessage()
    msg["Subject"] = f"Payment Verified! Your STEM Project Kit ({order_code}) is Unlocked"
    msg["From"] = sender
    msg["To"] = buyer_email
    joined_titles = "\n".join(f"- {t}" for t in titles)
    msg.set_content(
        f"Hi {buyer_name},\n\n"
        f"Your payment for Order {order_code} has been verified!\n\n"
        f"Unlocked Projects:\n{joined_titles}\n\n"
        f"Open the 'Unlock Purchases' tab on our store and enter:\n"
        f"  • Order ID: {order_code}\n"
        f"  • Email: {buyer_email}\n\n"
        f"You can view and download the complete Source Code, Circuit Diagram, Bill of Materials, "
        f"Build Guide, and Troubleshooting Guide anytime.\n\n"
        f"All the best for your exhibition/competition!"
    )
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as smtp:
            smtp.login(sender, app_pwd)
            smtp.send_message(msg)
        return True
    except Exception:
        return False
