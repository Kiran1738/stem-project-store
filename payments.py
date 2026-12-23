import base64
import html
import io
import json
import smtplib
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from email.message import EmailMessage
import qrcode
from PIL import Image

from db import get_secret


def build_upi_qr_and_link(amount_inr: float, order_code: str) -> tuple[bytes, str]:
    """Creates an NPCI UPI deep-link locked to the exact rupee amount and Order ID."""
    upi_id = get_secret("upi_id", "yourupiid@okaxis").strip()
    payee_name = get_secret("payee_name", get_secret("store_name", "Projectx")).strip()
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
    img = qr.make_image(fill_color="#162A44", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), upi_uri


def encode_uploaded_image(uploaded_file, max_px: int = 720, quality: int = 76) -> str:
    """Compresses uploaded JPG/PNG images into lightweight WebP strings for fast page loads."""
    img = Image.open(uploaded_file).convert("RGB")
    img.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=quality)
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
    ext_map = {"cpp": "ino", "python": "py", "c": "c", "javascript": "js", "sql": "sql", "r": "R"}

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if "bom" in mods:
            zf.writestr(
                f"{safe_slug}/Materials_and_Requirements.md",
                f"# Materials & Requirements — {project.title}\n\n{mods['bom'].get('markdown', '')}\n",
            )

        if "manual" in mods:
            man = mods["manual"]
            extra_link = f"\n\nExternal Files / Report Link: {man['pdf_url']}\n" if man.get("pdf_url") else ""
            zf.writestr(
                f"{safe_slug}/Project_Guide_and_Manual.md",
                f"# Project Guide & Manual — {project.title}\n\n{man.get('markdown', '')}{extra_link}\n",
            )
            if man.get("pdf_b64"):
                pdf_bytes = decode_data_uri(man["pdf_b64"])
                pdf_name = man.get("pdf_name") or "Project_Manual.pdf"
                zf.writestr(f"{safe_slug}/{pdf_name}", pdf_bytes)

        if "code" in mods:
            c = mods["code"]
            ext = ext_map.get(c.get("language", "cpp"), "txt")
            zf.writestr(f"{safe_slug}/Source_Code.{ext}", c.get("source", ""))
            if c.get("repo_url"):
                zf.writestr(f"{safe_slug}/Code_Repository_Link.txt", c["repo_url"])

        if "circuit" in mods:
            cir = mods["circuit"]
            zf.writestr(
                f"{safe_slug}/Architecture_and_Diagrams.md",
                f"# Architecture / Technical Notes\n\n{cir.get('notes', '')}\n",
            )
            if cir.get("diagram_data", "").startswith("data:image/"):
                zf.writestr(f"{safe_slug}/Technical_Diagram.webp", decode_data_uri(cir["diagram_data"]))

        if "troubleshooting" in mods:
            zf.writestr(
                f"{safe_slug}/Troubleshooting_and_Viva_QA.md",
                f"# Troubleshooting & Viva Q&A\n\n{mods['troubleshooting'].get('markdown', '')}\n",
            )

        if "videos" in mods or "resources" in mods:
            lines = [f"# Videos & Reference Links — {project.title}\n"]
            if "videos" in mods:
                lines.append("## Reference Videos")
                for v in mods["videos"]:
                    lines.append(f"- **{v['title']}**: {v['url']}")
            if "resources" in mods:
                lines.append("\n## Articles, Datasets & References")
                for r in mods["resources"]:
                    lines.append(f"- **{r['title']}**: {r['url']}")
            zf.writestr(f"{safe_slug}/Videos_and_Reference_Links.md", "\n".join(lines))

    return buf.getvalue()


def send_unlock_email_if_configured(buyer_email: str, buyer_name: str, order_code: str, titles: list[str]) -> bool:
    sender = get_secret("smtp_email", "").strip()
    app_pwd = get_secret("smtp_app_password", "").strip()
    if not sender or not app_pwd:
        return False

    store_name = get_secret("store_name", "Projectx").strip() or "Projectx"
    msg = EmailMessage()
    msg["Subject"] = f"Payment Verified! Your {store_name} Files ({order_code}) are Ready"
    msg["From"] = sender
    msg["To"] = buyer_email
    joined = "\n".join(f"- {t}" for t in titles)
    msg.set_content(
        f"Hi {buyer_name},\n\nYour payment for Order {order_code} has been verified!\n\n"
        f"Unlocked Projects:\n{joined}\n\n"
        f"Open the left menu on {store_name}, select 'Access My Projects', and enter:\n"
        f"  • Order ID: {order_code}\n  • Email: {buyer_email}\n"
        f"(If you ever misplace your Order ID, you can also access your files using your 12-digit UPI UTR + Email.)\n\n"
        f"All the best with your project!"
    )
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as smtp:
            smtp.login(sender, app_pwd)
            smtp.send_message(msg)
        return True
    except Exception:
        return False


def _post_telegram_html(html_message: str) -> tuple[bool, str]:
    token = get_secret("telegram_bot_token", "").strip()
    chat_id = get_secret("telegram_chat_id", "").strip()
    if not token or not chat_id:
        return False, "telegram_bot_token or telegram_chat_id is not set in Streamlit Secrets."

    api_url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({
        "chat_id": chat_id,
        "text": html_message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode("utf-8")

    req = urllib.request.Request(
        api_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            if body.get("ok"):
                return True, "Alert delivered to Telegram."
            return False, str(body.get("description", "Unexpected Telegram API response."))
    except urllib.error.HTTPError as http_err:
        try:
            err_body = json.loads(http_err.read().decode("utf-8"))
            return False, str(err_body.get("description", http_err))
        except Exception:
            return False, str(http_err)
    except Exception as exc:
        return False, str(exc)


def send_telegram_order_alert(
    order_code: str,
    buyer_name: str,
    buyer_email: str,
    buyer_phone: str,
    project_titles: list[str],
    total_amount: float,
    utr_number: str,
    coupon_code: str = "",
    discount_amount: float = 0.0,
    payment_note: str = "",
    has_screenshot: bool = False,
) -> bool:
    items_escaped = ", ".join(html.escape(t) for t in project_titles)
    coupon_line = ""
    if coupon_code:
        coupon_line = f"\n🏷️ <b>Coupon:</b> <code>{html.escape(coupon_code)}</code> (-₹{discount_amount:,.2f})"

    ss_line = "\n📸 <b>Screenshot:</b> Attached in Admin Panel" if has_screenshot else "\n📸 <b>Screenshot:</b> Not attached"
    note_line = f"\n📝 <b>Note:</b> {html.escape(payment_note)}" if payment_note else ""
    status_header = "🆓 <b>FREE PROJECT CLAIMED</b>" if total_amount <= 0 else "🔔 <b>NEW PROJECTX UPI ORDER</b>"

    msg = (
        f"{status_header}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>Order ID:</b> <code>{html.escape(order_code)}</code>\n"
        f"👤 <b>Buyer:</b> {html.escape(buyer_name)}\n"
        f"📧 <b>Email:</b> {html.escape(buyer_email)}\n"
        f"📞 <b>Phone:</b> {html.escape(buyer_phone)}\n"
        f"📦 <b>Projects:</b> {items_escaped}\n"
        f"💰 <b>Expected Exact Amount:</b> <b>₹{total_amount:,.2f}</b>{coupon_line}\n"
        f"🔢 <b>12-Digit UTR:</b> <code>{html.escape(utr_number)}</code>"
        f"{ss_line}{note_line}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Verify exact rupee credit (₹{total_amount:,.2f}) against UTR before approving."
    )
    ok, _ = _post_telegram_html(msg)
    return ok


def send_telegram_test_alert(store_name: str) -> tuple[bool, str]:
    msg = (
        f"✅ <b>{html.escape(store_name)} — Telegram Bot Connected!</b>\n"
        f"New customer orders send instant Order ID, Expected Amount, and tap-to-copy 12-digit UTR alerts here."
    )
    return _post_telegram_html(msg)
