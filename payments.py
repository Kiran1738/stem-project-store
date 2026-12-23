import base64
import io
import smtplib
import urllib.parse
import zipfile
from email.message import EmailMessage
import qrcode
from PIL import Image

from db import get_secret


def build_upi_qr_and_link(amount_inr: float, order_code: str) -> tuple[bytes, str]:
    """Creates an NPCI UPI deep-link locked to the exact rupee amount and Order ID."""
    upi_id = get_secret("upi_id", "yourupiid@okaxis").strip()
    payee_name = get_secret("payee_name", "STEM Projects Lab").strip()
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


def encode_uploaded_image(uploaded_file, max_px: int = 1000) -> str:
    """Compresses uploaded JPG/PNG photos into small WebP strings stored safely inside Postgres."""
    img = Image.open(uploaded_file).convert("RGB")
    img.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=80)
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return f"data:image/webp;base64,{b64}"


def encode_uploaded_pdf(uploaded_file, max_mb: float = 2.0) -> tuple[str, str]:
    """Stores compact PDFs (under 2 MB) directly in the DB; prompts for a Drive link if larger."""
    raw = uploaded_file.getvalue()
    if len(raw) > max_mb * 1024 * 1024:
        return "", f"PDF is over {max_mb:.0f} MB — upload it to Google Drive and paste the share link in the URL box instead."
    b64 = base64.b64encode(raw).decode("utf-8")
    return f"data:application/pdf;base64,{b64}", ""


def decode_data_uri(src: str):
    if not src:
        return None
    if src.startswith("data:"):
        _, b64_part = src.split(",", 1)
        return base64.b64decode(b64_part)
    return src


def build_project_kit_zip(project) -> bytes:
    """Packages ONLY the deliverable modules enabled for this project into a clean .zip download."""
    mods = project.vault_modules or {}
    safe_slug = "".join(ch if ch.isalnum() else "_" for ch in project.title)[:40].strip("_")
    ext_map = {"cpp": "ino", "python": "py", "c": "c", "javascript": "js"}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if "bom" in mods:
            zf.writestr(f"{safe_slug}/Bill_of_Materials.md", f"# Bill of Materials — {project.title}\n\n{mods['bom'].get('markdown', '')}\n")

        if "manual" in mods:
            man = mods["manual"]
            extra_link = f"\n\nExternal Manual / Files Link: {man['pdf_url']}\n" if man.get("pdf_url") else ""
            zf.writestr(f"{safe_slug}/Build_Manual.md", f"# Build Manual — {project.title}\n\n{man.get('markdown', '')}{extra_link}\n")
            if man.get("pdf_b64"):
                pdf_bytes = decode_data_uri(man["pdf_b64"])
                pdf_name = man.get("pdf_name") or "Manual.pdf"
                zf.writestr(f"{safe_slug}/{pdf_name}", pdf_bytes)

        if "code" in mods:
            c = mods["code"]
            ext = ext_map.get(c.get("language", "cpp"), "txt")
            zf.writestr(f"{safe_slug}/Source_Code.{ext}", c.get("source", ""))
            if c.get("repo_url"):
                zf.writestr(f"{safe_slug}/Code_Repository_Link.txt", c["repo_url"])

        if "circuit" in mods:
            cir = mods["circuit"]
            zf.writestr(f"{safe_slug}/Diagram_and_Wiring_Notes.md", f"# Technical / Circuit Notes\n\n{cir.get('notes', '')}\n")
            if cir.get("diagram_data", "").startswith("data:image/"):
                zf.writestr(f"{safe_slug}/Technical_Diagram.webp", decode_data_uri(cir["diagram_data"]))

        if "troubleshooting" in mods:
            zf.writestr(
                f"{safe_slug}/Troubleshooting_and_Viva.md",
                f"# Troubleshooting & Exhibition Tips\n\n{mods['troubleshooting'].get('markdown', '')}\n",
            )

        if "videos" in mods or "resources" in mods:
            lines = [f"# Reference Videos & Articles — {project.title}\n"]
            if "videos" in mods:
                lines.append("## Reference Videos")
                for v in mods["videos"]:
                    lines.append(f"- **{v['title']}**: {v['url']}")
            if "resources" in mods:
                lines.append("\n## Articles, Websites & Extra Files")
                for r in mods["resources"]:
                    lines.append(f"- **{r['title']}**: {r['url']}")
            zf.writestr(f"{safe_slug}/Videos_and_Reference_Links.md", "\n".join(lines))

    return buf.getvalue()


def send_unlock_email_if_configured(buyer_email: str, buyer_name: str, order_code: str, titles: list[str]) -> bool:
    sender = get_secret("smtp_email", "").strip()
    app_pwd = get_secret("smtp_app_password", "").strip()
    if not sender or not app_pwd:
        return False

    msg = EmailMessage()
    msg["Subject"] = f"Payment Verified! Your STEM Project Kit ({order_code}) is Ready"
    msg["From"] = sender
    msg["To"] = buyer_email
    joined = "\n".join(f"- {t}" for t in titles)
    msg.set_content(
        f"Hi {buyer_name},\n\nYour payment for Order {order_code} has been verified!\n\n"
        f"Unlocked Projects:\n{joined}\n\n"
        f"Open the 'Unlock Purchases' tab on our store and enter:\n"
        f"  • Order ID: {order_code}\n  • Email: {buyer_email}\n\nBest wishes for your project exhibition!"
    )
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as smtp:
            smtp.login(sender, app_pwd)
            smtp.send_message(msg)
        return True
    except Exception:
        return False
