#!/usr/bin/env python3
"""Independent email-to-Pushover delivery; never opens a radio."""
import html
import smtplib
from email.message import EmailMessage
import config
from shared_utils import log

def email_send(subject, body):
    try:
        msg = EmailMessage()
        msg["From"] = config.EMAIL_ADDRESS
        msg["To"] = config.FORWARD_EMAIL_TO
        msg["Subject"] = subject
        msg.set_content(body)
        msg.add_alternative("<pre style='white-space:pre-wrap'>" + html.escape(body) + "</pre>", subtype="html")
        with smtplib.SMTP_SSL(config.SMTP_SERVER, config.SMTP_PORT, timeout=20) as smtp:
            smtp.login(config.EMAIL_ADDRESS, config.EMAIL_PASSWORD)
            refused = smtp.send_message(msg)
        if refused:
            log("Pushover email forwarding refused")
            return False
        log("Pushover email accepted by SMTP server")
        return True
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        log(f"Pushover email failed: {type(exc).__name__}")
        return False

if __name__ == "__main__":
    from sender import main
    main("pushover")
