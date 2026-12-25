import html
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings


def send(to: str, subject: str, lines: list[str], link: tuple[str, str]) -> None:
    """Raises when the mail server fails, so that the job is tried again."""
    message = EmailMessage()
    message["From"], message["To"] = settings.mail_from, to
    message["Subject"] = f"{subject} - {settings.app_name}"
    label, url = link
    message.set_content("\n\n".join([*lines, f"{label}: {url}"]))
    rich = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
    rich += f'<p><a href="{html.escape(url)}">{html.escape(label)}</a></p>'
    message.add_alternative(rich, subtype="html")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())  # checks the certificate
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)
