"""Email copies of notifications.

EMAIL_BACKEND=off (default) keeps notifications in the app only. `console` writes each email to
the log and to backend/data/outbox.log, which is handy for demos. `smtp` sends through
SMTP_HOST. Emails go out from the background jobs, at most a minute after the notification, and
only for important kinds, to users who haven't turned email off. A notification older than a
day is never emailed (so switching email on doesn't flood inboxes with old news).
"""
import logging
import smtplib
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base import utcnow
from app.models import Notification, User

log = logging.getLogger("siu.email")

EMAIL_KINDS = {
    "notice", "material", "class_cancel", "class_reschedule", "routine_published", "exam_published", "exam_duty",
    "exam_reminder", "attendance_low", "unavailable_date", "change_request",
}
BACKEND = Path(__file__).resolve().parents[2]


def _message(to: str, name: str, n: Notification) -> EmailMessage:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = s.smtp_from
    msg["To"] = to
    msg["Subject"] = n.title
    lines = [f"Hello {name},", "", n.title]
    if n.body:
        lines += ["", n.body]
    if n.link:
        lines += ["", f"Open it in the portal: {s.app_url}{n.link}"]
    lines += ["", "—", s.app_name, "You can turn these emails off from the notifications menu in the portal."]
    msg.set_content("\n".join(lines))
    return msg


class _Outbox:
    """One connection per batch of emails."""

    def __init__(self):
        self.s = get_settings()
        self.smtp: smtplib.SMTP | None = None

    def __enter__(self):
        if self.s.email_backend == "smtp":
            self.smtp = smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=20)
            if self.s.smtp_starttls:
                self.smtp.starttls()
            if self.s.smtp_user:
                self.smtp.login(self.s.smtp_user, self.s.smtp_password)
        return self

    def send(self, msg: EmailMessage) -> None:
        if self.smtp is not None:
            self.smtp.send_message(msg)
            return
        text = f"To: {msg['To']}\nSubject: {msg['Subject']}\n\n{msg.get_content()}\n{'=' * 60}\n"
        log.info("Email (console backend)\n%s", text)
        path = BACKEND / "data" / "outbox.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(text)

    def __exit__(self, *exc):
        if self.smtp is not None:
            try:
                self.smtp.quit()
            except smtplib.SMTPException:
                pass
        return False


def send_pending(db: Session, limit: int = 100) -> int:
    """Email notifications that haven't been emailed yet. Returns how many were sent."""
    if not get_settings().email_enabled:
        return 0
    rows = db.execute(
        select(Notification, User.email, User.full_name).join(User, User.id == Notification.user_id)
        .where(Notification.emailed_at.is_(None), Notification.created_at >= utcnow() - timedelta(days=1),
               Notification.kind.in_(EMAIL_KINDS), User.email_notifications.is_(True), User.is_active.is_(True))
        .order_by(Notification.id).limit(limit)).all()
    if not rows:
        return 0
    sent = 0
    try:
        with _Outbox() as box:
            for n, email, name in rows:
                box.send(_message(email, name, n))
                n.emailed_at = utcnow()
                sent += 1
    except (OSError, smtplib.SMTPException) as exc:
        # The mail server is down or refused us: keep the rest for the next round.
        log.warning("Email delivery stopped after %d message(s): %s", sent, exc)
    return sent
