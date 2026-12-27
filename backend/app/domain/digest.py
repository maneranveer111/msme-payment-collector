"""Pure rendering for the daily owner/accountant digest email.

No database, no network, Decimal only. Contains counts and totals only —
never buyer names, invoice numbers, or contact details.
"""

from __future__ import annotations

from decimal import Decimal

from app.domain.templates import format_inr


def render_digest_email(
    *,
    business_name: str,
    language: str,
    attention_count: int,
    reminder_drafts: int,
    overdue_count: int,
    overdue_amount: Decimal,
    missed_promises: int,
    promises_due_7: int,
    limitation_warn_count: int,
    pending_cheques_gt_7d: int,
    dashboard_url: str,
) -> tuple[str, str]:
    """Return (subject, plain_text_body) for the daily digest."""
    lang = language if language in ("en", "hi", "gu", "mr") else "en"
    amt_str = format_inr(overdue_amount)

    if lang == "hi":
        subject = f"{business_name}: {attention_count} विषयों पर ध्यान आवश्यक है"
        lines = [
            f"{business_name} — दैनिक सारांश:",
            "",
        ]
        if reminder_drafts > 0:
            lines.append(f"- अनुमोदन की प्रतीक्षा में रिमाइंडर ड्राफ्ट: {reminder_drafts}")
        if overdue_count > 0:
            lines.append(f"- अतिदेय चालान: {overdue_count} (कुल राशि: ₹{amt_str})")
        if missed_promises > 0:
            lines.append(f"- छूटे हुए भुगतान वादे: {missed_promises}")
        if promises_due_7 > 0:
            lines.append(f"- अगले 7 दिनों में देय वादे: {promises_due_7}")
        if limitation_warn_count > 0:
            lines.append(
                f"- सीमा अवधि चेतावनी (90/30 दिन या समाप्त) में चालान: {limitation_warn_count}"
            )
        if pending_cheques_gt_7d > 0:
            lines.append(f"- 7 दिनों से अधिक समय से लंबित चेक: {pending_cheques_gt_7d}")
        lines.extend(
            [
                "",
                f"डैशबोर्ड देखें: {dashboard_url}",
                "",
                "आप इस ईमेल को सेटिंग्स > खाता में जाकर बंद कर सकते हैं।",
            ]
        )
        return subject, "\n".join(lines)

    if lang == "gu":
        subject = f"{business_name}: {attention_count} બાબતો પર ધ્યાન જરૂરી છે"
        lines = [
            f"{business_name} — દૈનિક સારાંશ:",
            "",
        ]
        if reminder_drafts > 0:
            lines.append(f"- મંજૂરી માટે બાકી રિમાઇન્ડર ડ્રાફ્ટ્સ: {reminder_drafts}")
        if overdue_count > 0:
            lines.append(f"- મુદત વીતેલા ઇન્વૉઇસ: {overdue_count} (કુલ રકમ: ₹{amt_str})")
        if missed_promises > 0:
            lines.append(f"- ચૂકી ગયેલા ચુકવણી વચનો: {missed_promises}")
        if promises_due_7 > 0:
            lines.append(f"- આગામી 7 દિવસમાં બાકી વચનો: {promises_due_7}")
        if limitation_warn_count > 0:
            lines.append(
                f"- મર્યાદા અવધિ ચેતવણી (90/30 દિવસ અથવા સમાપ્ત) હેઠળ ઇન્વૉઇસ: {limitation_warn_count}"
            )
        if pending_cheques_gt_7d > 0:
            lines.append(f"- 7 દિવસથી વધુ સમયથી બાકી ચેક: {pending_cheques_gt_7d}")
        lines.extend(
            [
                "",
                f"ડેશબોર્ડ જુઓ: {dashboard_url}",
                "",
                "તમે સેટિંગ્સ > ખાતું માં જઈને આ ઇમેઇલ બંધ કરી શકો છો.",
            ]
        )
        return subject, "\n".join(lines)

    if lang == "mr":
        subject = f"{business_name}: {attention_count} बाबींकडे लक्ष देणे आवश्यक आहे"
        lines = [
            f"{business_name} — दैनिक सारांश:",
            "",
        ]
        if reminder_drafts > 0:
            lines.append(f"- मंजुरीसाठी प्रलंबित स्मरणपत्र मसुदे: {reminder_drafts}")
        if overdue_count > 0:
            lines.append(f"- थकीत बिले: {overdue_count} (एकूण रक्कम: ₹{amt_str})")
        if missed_promises > 0:
            lines.append(f"- हुकलेली भरणा वचने: {missed_promises}")
        if promises_due_7 > 0:
            lines.append(f"- पुढील 7 दिवसांत देय वचने: {promises_due_7}")
        if limitation_warn_count > 0:
            lines.append(
                f"- मुदत चेतावणी (90/30 दिवस किंवा कालबाह्य) मध्ये असलेली बिले: {limitation_warn_count}"
            )
        if pending_cheques_gt_7d > 0:
            lines.append(f"- 7 दिवसांपेक्षा जास्त काळ प्रलंबित असलेले धनादेश: {pending_cheques_gt_7d}")
        lines.extend(
            [
                "",
                f"डॅशबोर्ड पहा: {dashboard_url}",
                "",
                "तुम्ही सेटिंग्ज > खाते मध्ये जाऊन हा ईमेल बंद करू शकता.",
            ]
        )
        return subject, "\n".join(lines)

    noun = "thing needs" if attention_count == 1 else "things need"
    subject = f"{business_name}: {attention_count} {noun} attention"
    lines = [
        f"{business_name} — Daily summary:",
        "",
    ]
    if reminder_drafts > 0:
        lines.append(f"- Reminder drafts waiting for approval: {reminder_drafts}")
    if overdue_count > 0:
        lines.append(f"- Overdue invoices: {overdue_count} (total: ₹{amt_str})")
    if missed_promises > 0:
        lines.append(f"- Missed payment promises: {missed_promises}")
    if promises_due_7 > 0:
        lines.append(f"- Promises due in the next 7 days: {promises_due_7}")
    if limitation_warn_count > 0:
        lines.append(
            f"- Invoices in limitation warning (90/30 days or expired): {limitation_warn_count}"
        )
    if pending_cheques_gt_7d > 0:
        lines.append(f"- Pending cheques older than 7 days: {pending_cheques_gt_7d}")
    lines.extend(
        [
            "",
            f"Open dashboard: {dashboard_url}",
            "",
            "You can turn this email off in Settings > Account.",
        ]
    )
    return subject, "\n".join(lines)
