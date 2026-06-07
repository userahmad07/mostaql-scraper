"""
emailer.py — Sends job alert emails via Gmail SMTP.

Requires:
  GMAIL_ADDRESS      — the Gmail account you send FROM
  GMAIL_APP_PASSWORD — 16-char App Password (not your regular password)
  NOTIFY_EMAIL       — where you want to RECEIVE alerts
"""

import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import config

logger = logging.getLogger(__name__)


def _build_email_body(job: dict, ev: dict) -> str:
    """Assemble the plain-text email body from job and evaluation data."""

    proposal  = ev.get("proposal", {})
    opening   = proposal.get("opening", "")
    approach  = proposal.get("approach", "")
    experience = proposal.get("experience", "")
    closing   = proposal.get("closing", "")

    # Build the full proposal block
    proposal_parts = [p for p in [opening, approach, experience, closing] if p]
    proposal_text  = "\n\n".join(proposal_parts) if proposal_parts else "No proposal generated."

    budget_min = job.get("budget_min", 0)
    budget_max = job.get("budget_max", 0)
    if budget_min and budget_max:
        budget_str = f"${int(budget_min)} – ${int(budget_max)}"
    elif job.get("budget_display", "unknown") != "unknown":
        budget_str = job["budget_display"]
    else:
        budget_str = "Not specified"

    deadline = job.get("client_deadline")
    deadline_str = f"{deadline} days" if deadline else "Not specified"
    skills_str = ", ".join(job.get("skills", [])) or "Not listed"

    body = f"""\
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
JOB DETAILS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Title        : {job.get("job_title", "N/A")}
Link         : {job.get("job_url", "N/A")}
Budget       : {budget_str}
Client asks  : {deadline_str} delivery
Posted       : {job.get("time_posted", "unknown")}
Offers so far: {job.get("existing_offer_count", 0)}  |  Price range: {job.get("existing_price_range", "unknown")}
Client hire %: {job.get("client_employment_rate", "unknown")}

Score        : {ev.get("score", 0)}/10
Why          : {ev.get("score_reasoning", "")}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
YOUR OFFER
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Price        : ${ev.get("recommended_price", 0)}
Delivery     : {ev.get("recommended_delivery_days", 0)} days

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PROPOSAL — copy and paste this into Mostaql
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

{proposal_text}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Required skills: {skills_str}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""
    return body


def send_job_alert(job: dict, evaluation: dict) -> bool:
    """
    Send a job alert email.

    Returns True if the email was sent successfully, False otherwise.
    Never raises — all exceptions are caught and logged.
    """
    score      = evaluation.get("score", 0)
    job_title  = job.get("job_title", "New Job")
    subject    = f"🔔 Mostaql Match ({score}/10): {job_title[:60]}"
    body       = _build_email_body(job, evaluation)

    msg = MIMEMultipart()
    msg["From"]    = config.GMAIL_ADDRESS
    msg["To"]      = config.NOTIFY_EMAIL
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.ehlo()
            server.starttls()
            server.login(config.GMAIL_ADDRESS, config.GMAIL_APP_PASSWORD)
            server.sendmail(
                config.GMAIL_ADDRESS,
                config.NOTIFY_EMAIL,
                msg.as_string(),
            )
        logger.info(f"✉  Email sent → {config.NOTIFY_EMAIL} | {subject}")
        return True

    except smtplib.SMTPAuthenticationError:
        logger.error(
            "Gmail authentication failed. Check GMAIL_ADDRESS and GMAIL_APP_PASSWORD.\n"
            "  Make sure you are using an App Password, not your regular Gmail password.\n"
            "  Guide: myaccount.google.com → Security → App Passwords"
        )
        return False

    except Exception as exc:
        logger.error(f"Failed to send email: {exc}")
        return False
