import html
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from app.domain.reminders import Tone


class Language(str, Enum):
    EN = "en"
    HI = "hi"
    GU = "gu"
    MR = "mr"


class Channel(str, Enum):
    EMAIL = "email"
    WHATSAPP = "whatsapp"


# Native-speaker review status exposed to UI via API
TEMPLATE_REVIEW: dict[str, bool] = {
    "en": True,
    "hi": False,
    "gu": False,
    "mr": False,
}

_FORBIDDEN_EN_STEMS = (
    "arrest",
    "police",
    "jail",
    "criminal",
    "blacklist",
    "defam",
    "shame",
    "asham",
    "harass",
    "threat",
)
_FORBIDDEN_EN_WHOLE = ("fir",)
_FORBIDDEN_INDIC = (
    # Hindi equivalents
    "गिरफ्तार",
    "पुलिस",
    "जेल",
    "आपराधिक",
    "बदनाम",
    "धमकी",
    # Gujarati equivalents
    "ધરપકડ",
    "પોલીસ",
    "જેલ",
    "ગુનાહિત",
    "બદનામ",
    "ધમકી",
    # Marathi equivalents
    "अटक",
    "पोलीस",
    "तुरुंग",
    "गुन्हेगार",
    "काळी यादी",
    "बदनामी",
    "लाज",
    "छळ",
)


def find_forbidden_words(text: str) -> list[str]:
    """Return any forbidden words/stems detected in text (used by tests and safety checks)."""
    lowered = text.lower()
    hits: list[str] = []
    for stem in _FORBIDDEN_EN_STEMS:
        if re.search(rf"\b{re.escape(stem)}", lowered):
            hits.append(stem)
    for word in _FORBIDDEN_EN_WHOLE:
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            hits.append(word)
    for word in _FORBIDDEN_INDIC:
        if word in lowered:
            hits.append(word)
    return hits


@dataclass(frozen=True)
class ReminderParams:
    business_name: str
    buyer_name: str
    invoice_number: str
    invoice_date: date
    appointed_day: date | None
    amount_due: Decimal
    interest_to_date: Decimal
    days_overdue: int
    disputed_amount: Decimal | None = None
    deadline_date: date | None = None
    buyer_type: str = "unknown"
    contact_name: str = ""
    contact_phone: str = ""


@dataclass(frozen=True)
class RenderedMessage:
    subject: str
    text: str
    html: str


def format_inr(amount: Decimal) -> str:
    """Format a Decimal with Indian digit grouping (e.g. 2,00,000.00)."""
    q = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if q < 0 else ""
    s = f"{abs(q):.2f}"
    int_part, dec_part = s.split(".")
    if len(int_part) <= 3:
        grouped = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        grouped = ",".join(reversed(groups)) + "," + last3
    return f"{sign}{grouped}.{dec_part}"


def _wrap_html(subject: str, text_body: str) -> str:
    escaped_subj = html.escape(subject, quote=True)
    paragraphs = [
        f"<p>{html.escape(p, quote=True).replace(chr(10), '<br/>')}</p>"
        for p in text_body.split("\n\n")
        if p.strip()
    ]
    body_html = "\n".join(paragraphs)
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>{escaped_subj}</title></head>"
        f"<body style='font-family:sans-serif;line-height:1.5;color:#1f2937;'>"
        f"{body_html}</body></html>"
    )


def _fmt_date(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _format_contact(p: ReminderParams) -> str:
    if p.contact_name and p.contact_phone:
        return f"{p.contact_name} ({p.contact_phone})"
    return p.contact_name or p.contact_phone or p.business_name


def _signature(p: ReminderParams) -> str:
    contact = _format_contact(p)
    if contact == p.business_name:
        return p.business_name
    return f"{contact}\n{p.business_name}"


def _render_en(tone: Tone, channel: Channel, p: ReminderParams) -> tuple[str, str]:
    amt = format_inr(p.amount_due)
    interest = format_inr(p.interest_to_date)
    due_str = _fmt_date(p.appointed_day) if p.appointed_day else "per agreed terms"
    inv_dt_str = _fmt_date(p.invoice_date)
    deadline_str = _fmt_date(p.deadline_date) if p.deadline_date else "7 days from this notice"
    contact = _format_contact(p)
    sig = _signature(p)

    dispute_note = ""
    if p.disputed_amount is not None and p.disputed_amount > Decimal("0.00"):
        dispute_note = (
            f"\n\nNote: The disputed portion of Rs {format_inr(p.disputed_amount)} "
            "is not being demanded right now; only the undisputed amount above is requested."
        )

    if tone == Tone.POLITE:
        subject = f"Payment reminder: Invoice {p.invoice_number} (Rs {amt})"
        ignore_line = "If you have already made this payment, please ignore this message and share the payment reference."
        if channel == Channel.WHATSAPP:
            text = (
                f"Hello {p.buyer_name},\n"
                f"Gentle reminder from {p.business_name} for Invoice {p.invoice_number} "
                f"(dated {inv_dt_str}, due {due_str}) for Rs {amt}."
                f"{dispute_note}\n"
                f"Please confirm a payment date. {ignore_line} Contact: {contact}."
            )
        else:
            text = (
                f"Dear {p.buyer_name},\n\n"
                f"This is a friendly reminder regarding Invoice {p.invoice_number} dated {inv_dt_str} "
                f"(due date: {due_str}) from {p.business_name}, with an amount due of Rs {amt}."
                f"{dispute_note}\n\n"
                "We would appreciate it if you could confirm the expected payment date or share payment details. "
                f"{ignore_line}\n\n"
                f"Regards,\n{sig}"
            )
        return subject, text

    if tone == Tone.FIRM:
        subject = f"Overdue payment notice: Invoice {p.invoice_number} (Rs {amt})"
        ignore_line = "If you have already made this payment, please ignore this message and share the payment reference."
        # VERIFY (CA/lawyer): Section 15 and Section 16 MSMED Act, 2006 wording
        legal_s15_s16 = (
            "Under Section 15 of the MSMED Act, 2006, payment is required within the agreed period "
            "(never more than 45 days from acceptance). Under Section 16, compound interest with monthly "
            "rests at three times the RBI Bank Rate applies to delayed amounts "
            f"(interest as calculated to date: Rs {interest})."
        )
        if channel == Channel.WHATSAPP:
            text = (
                f"Hello {p.buyer_name},\n"
                f"Invoice {p.invoice_number} from {p.business_name} (due {due_str}) is overdue by {p.days_overdue} days. "
                f"Amount due: Rs {amt}. {legal_s15_s16}"
                f"{dispute_note}\n"
                f"Please arrange payment urgently. {ignore_line} Contact: {contact}."
            )
        else:
            text = (
                f"Dear {p.buyer_name},\n\n"
                f"Invoice {p.invoice_number} dated {inv_dt_str} from {p.business_name} (due {due_str}) "
                f"is overdue by {p.days_overdue} days. The amount due is Rs {amt}.\n\n"
                f"{legal_s15_s16}"
                f"{dispute_note}\n\n"
                f"Please arrange remittance at the earliest and share the payment reference. {ignore_line}\n\n"
                f"Regards,\n{sig}"
            )
        return subject, text

    # FORMAL
    subject = f"Formal payment reminder: Invoice {p.invoice_number} (Rs {amt})"
    ignore_line = "If you have already made this payment, please ignore this message and share the payment reference."
    # VERIFY (CA/lawyer): Section 15/16/18 Facilitation Council, Income-tax Act 2025 s.37(2)(g), Form MSME-1
    legal_formal = (
        "Under Section 15 of the MSMED Act, 2006, payment is required within the agreed period "
        "(never more than 45 days from acceptance), and under Section 16 compound interest with monthly rests "
        f"at three times the RBI Bank Rate applies (interest as calculated to date: Rs {interest}). "
        f"If payment is not received by {deadline_str}, {p.business_name} may approach the MSME Facilitation Council.\n\n"
        "Please also note that under Section 37(2)(g) of the Income-tax Act, 2025, sums owed to micro and small "
        "enterprises beyond the permitted period may be deductible only when actually paid (please consult your tax adviser)."
    )
    if p.buyer_type == "company":
        # VERIFY (CA/lawyer): Form MSME-1 applies to companies with dues > 45 days
        legal_formal += (
            " Companies with dues outstanding beyond 45 days may also have half-yearly Form MSME-1 reporting obligations."
        )

    if channel == Channel.WHATSAPP:
        text = (
            f"Dear {p.buyer_name},\n"
            f"Formal reminder for Invoice {p.invoice_number} ({p.business_name}, due {due_str}, {p.days_overdue}d overdue): "
            f"Rs {amt} due, interest as calculated to date Rs {interest}. "
            f"If unpaid by {deadline_str}, we may approach the MSME Facilitation Council. "
            "Under s.37(2)(g) Income-tax Act 2025, delayed MSME dues may only be deductible when paid (consult your tax adviser)."
            f"{dispute_note}\n"
            f"{ignore_line} Contact: {contact}."
        )
    else:
        text = (
            f"Dear {p.buyer_name},\n\n"
            f"This is a formal reminder regarding Invoice {p.invoice_number} dated {inv_dt_str} "
            f"(due {due_str}) from {p.business_name}, now overdue by {p.days_overdue} days. "
            f"The total amount due is Rs {amt}.\n\n"
            f"{legal_formal}"
            f"{dispute_note}\n\n"
            f"Please settle the dues by {deadline_str}. {ignore_line}\n\n"
            f"Regards,\n{sig}"
        )
    return subject, text


def _render_hi(tone: Tone, channel: Channel, p: ReminderParams) -> tuple[str, str]:
    amt = format_inr(p.amount_due)
    interest = format_inr(p.interest_to_date)
    due_str = _fmt_date(p.appointed_day) if p.appointed_day else "निर्धारित तिथि"
    inv_dt_str = _fmt_date(p.invoice_date)
    deadline_str = _fmt_date(p.deadline_date) if p.deadline_date else "7 दिनों के भीतर"
    contact = _format_contact(p)
    sig = _signature(p)

    dispute_note = ""
    if p.disputed_amount is not None and p.disputed_amount > Decimal("0.00"):
        dispute_note = (
            f"\n\nनोट: विवादित राशि ₹{format_inr(p.disputed_amount)} की मांग अभी नहीं की जा रही है; "
            "केवल अविवादित राशि का अनुरोध किया जा रहा है।"
        )

    ignore_line = "यदि आपने यह भुगतान पहले ही कर दिया है, तो कृपया इस संदेश को अनदेखा करें और भुगतान संदर्भ साझा करें।"

    if tone == Tone.POLITE:
        subject = f"भुगतान अनुस्मारक: चालान {p.invoice_number} (₹{amt})"
        text = (
            f"नमस्ते {p.buyer_name},\n\n"
            f"{p.business_name} की ओर से चालान {p.invoice_number} (दिनांक {inv_dt_str}, "
            f"देय तिथि {due_str}) के ₹{amt} के भुगतान हेतु विनम्र अनुस्मारक।"
            f"{dispute_note}\n\n"
            f"कृपया भुगतान की संभावित तिथि की पुष्टि करें। {ignore_line} संपर्क: {contact}।"
        )
        return subject, text

    if tone == Tone.FIRM:
        subject = f"अतिदेय भुगतान सूचना: चालान {p.invoice_number} (₹{amt})"
        # VERIFY (CA/lawyer)
        text = (
            f"प्रिय {p.buyer_name},\n\n"
            f"{p.business_name} का चालान {p.invoice_number} (देय तिथि {due_str}) {p.days_overdue} दिन से अतिदेय है। "
            f"देय राशि: ₹{amt}। एमएसएमईडी अधिनियम, 2006 की धारा 15 के अनुसार स्वीकृति के 45 दिनों के भीतर भुगतान आवश्यक है "
            f"और धारा 16 के तहत आरबीआई बैंक दर के तीन गुना पर मासिक चक्रवृद्धि ब्याज लागू होता है (अब तक परिकलित ब्याज: ₹{interest})।"
            f"{dispute_note}\n\n"
            f"कृपया शीघ्र भुगतान करें। {ignore_line} संपर्क: {contact}।"
        )
        return subject, text

    subject = f"औपचारिक भुगतान सूचना: चालान {p.invoice_number} (₹{amt})"
    # VERIFY (CA/lawyer)
    msme1 = (
        " 45 दिनों से अधिक बकाया वाली कंपनियों पर फॉर्म MSME-1 की रिपोर्टिंग भी लागू हो सकती है।"
        if p.buyer_type == "company"
        else ""
    )
    if channel == Channel.WHATSAPP:
        text = (
            f"प्रिय {p.buyer_name},\n"
            f"चालान {p.invoice_number} ({p.business_name}, {p.days_overdue} दिन अतिदेय) के ₹{amt} "
            f"(ब्याज ₹{interest}) का भुगतान {deadline_str} तक न होने पर हम एमएसएमई सुविधा परिषद में आवेदन कर सकते हैं। "
            "आयकर अधिनियम 2025 की धारा 37(2)(g) के संबंध में कृपया अपने कर सलाहकार से परामर्श लें।"
            f"{dispute_note} {ignore_line} संपर्क: {contact}।"
        )
    else:
        text = (
            f"प्रिय {p.buyer_name},\n\n"
            f"{p.business_name} के चालान {p.invoice_number} (देय तिथि {due_str}) के ₹{amt} "
            f"{p.days_overdue} दिनों से बकाया हैं। धारा 15 एवं 16 (एमएसएमईडी अधिनियम, 2006) के अंतर्गत "
            f"अब तक परिकलित ब्याज ₹{interest} है। यदि {deadline_str} तक भुगतान प्राप्त नहीं होता है, "
            "तो हम एमएसएमई सुविधा परिषद के समक्ष आवेदन कर सकते हैं।\n\n"
            "आयकर अधिनियम, 2025 की धारा 37(2)(g) के तहत सूक्ष्म एवं लघु उद्यमों को देय विलंबित राशि की कटौती "
            f"केवल वास्तविक भुगतान पर ही मिल सकती है (कृपया अपने कर सलाहकार से परामर्श लें)।{msme1}"
            f"{dispute_note}\n\n"
            f"{ignore_line}\n\n"
            f"सादर,\n{sig}"
        )
    return subject, text


def _render_gu(tone: Tone, channel: Channel, p: ReminderParams) -> tuple[str, str]:
    amt = format_inr(p.amount_due)
    interest = format_inr(p.interest_to_date)
    due_str = _fmt_date(p.appointed_day) if p.appointed_day else "નિયત તારીખ"
    inv_dt_str = _fmt_date(p.invoice_date)
    deadline_str = _fmt_date(p.deadline_date) if p.deadline_date else "7 દિવસમાં"
    contact = _format_contact(p)
    sig = _signature(p)

    dispute_note = ""
    if p.disputed_amount is not None and p.disputed_amount > Decimal("0.00"):
        dispute_note = (
            f"\n\nનોંધ: વિવાદિત રકમ ₹{format_inr(p.disputed_amount)} હાલમાં માંગવામાં આવી રહી નથી; "
            "માત્ર બિન-વિવાદિત રકમની વિનંતી છે."
        )

    ignore_line = "જો તમે આ ચુકવણી પહેલેથી જ કરી દીધી હોય, તો કૃપા કરીને આ સંદેશને અવગણો અને ચુકવણીનો સંદર્ભ શેર કરો."

    if tone == Tone.POLITE:
        subject = f"ચુકવણી રિમાઇન્ડર: ઇન્વોઇસ {p.invoice_number} (₹{amt})"
        text = (
            f"નમસ્તે {p.buyer_name},\n\n"
            f"{p.business_name} તરફથી ઇન્વોઇસ {p.invoice_number} (તારીખ {inv_dt_str}, "
            f"નિયત તારીખ {due_str}) ની બાકી રકમ ₹{amt} માટે વિનમ્ર રિમાઇન્ડર."
            f"{dispute_note}\n\n"
            f"કૃપા કરીને ચુકવણીની તારીખ જણાવશો. {ignore_line} સંપર્ક: {contact}."
        )
        return subject, text

    if tone == Tone.FIRM:
        subject = f"બાકી ચુકવણી નોટિસ: ઇન્વોઇસ {p.invoice_number} (₹{amt})"
        # VERIFY (CA/lawyer)
        text = (
            f"પ્રિય {p.buyer_name},\n\n"
            f"{p.business_name} નું ઇન્વોઇસ {p.invoice_number} (નિયત તારીખ {due_str}) {p.days_overdue} દિવસથી બાકી છે. "
            f"બાકી રકમ: ₹{amt}. MSMED એક્ટ, 2006 ની કલમ 15 મુજબ સ્વીકૃતિના 45 દિવસમાં ચુકવણી જરૂરી છે "
            f"અને કલમ 16 મુજબ RBI બેંક દરના ત્રણ ગણા માસિક ચક્રવૃદ્ધિ વ્યાજ લાગુ પડે છે (આજ સુધીનું ગણતરી કરેલ વ્યાજ: ₹{interest})."
            f"{dispute_note}\n\n"
            f"કૃપા કરીને તાત્કાલિક ચુકવણી કરો. {ignore_line} સંપર્ક: {contact}."
        )
        return subject, text

    subject = f"ઔપચારિક ચુકવણી નોટિસ: ઇન્વોઇસ {p.invoice_number} (₹{amt})"
    # VERIFY (CA/lawyer)
    msme1 = (
        " 45 દિવસથી વધુ બાકી ધરાવતી કંપનીઓને ફોર્મ MSME-1 રિપોર્ટિંગ પણ લાગુ પડી શકે છે."
        if p.buyer_type == "company"
        else ""
    )
    if channel == Channel.WHATSAPP:
        text = (
            f"પ્રિય {p.buyer_name},\n"
            f"ઇન્વોઇસ {p.invoice_number} ({p.business_name}, {p.days_overdue} દિવસ બાકી) ના ₹{amt} "
            f"(વ્યાજ ₹{interest}) ની ચુકવણી {deadline_str} સુધીમાં ન થાય તો અમે MSME ફેસિલિટેશન કાઉન્સિલમાં અરજી કરી શકીએ છીએ. "
            "આવકવેરા કાયદા 2025 ની કલમ 37(2)(g) અંગે તમારા કર સલાહકારની સલાહ લો."
            f"{dispute_note} {ignore_line} સંપર્ક: {contact}."
        )
    else:
        text = (
            f"પ્રિય {p.buyer_name},\n\n"
            f"{p.business_name} ના ઇન્વોઇસ {p.invoice_number} (નિયત તારીખ {due_str}) ની રકમ ₹{amt} "
            f"{p.days_overdue} દિવસથી બાકી છે. કલમ 15 અને 16 (MSMED એક્ટ, 2006) મુજબ આજ સુધીનું ગણતરી કરેલ વ્યાજ ₹{interest} છે. "
            f"જો {deadline_str} સુધીમાં ચુકવણી નહીં મળે તો અમે MSME ફેસિલિટેશન કાઉન્સિલનો સંપર્ક કરી શકીએ છીએ.\n\n"
            "આવકવેરા કાયદો, 2025 ની કલમ 37(2)(g) હેઠળ માઇક્રો અને સ્મોલ એન્ટરપ્રાઇઝને બાકી રકમની કપાત "
            f"માત્ર વાસ્તવિક ચુકવણી પર જ મળી શકે છે (કૃપા કરીને તમારા કર સલાહકારની સલાહ લો).{msme1}"
            f"{dispute_note}\n\n"
            f"{ignore_line}\n\n"
            f"આભાર,\n{sig}"
        )
    return subject, text


def _render_mr(tone: Tone, channel: Channel, p: ReminderParams) -> tuple[str, str]:
    amt = format_inr(p.amount_due)
    interest = format_inr(p.interest_to_date)
    due_str = _fmt_date(p.appointed_day) if p.appointed_day else "निश्चित तारीख"
    inv_dt_str = _fmt_date(p.invoice_date)
    deadline_str = _fmt_date(p.deadline_date) if p.deadline_date else "7 दिवसांत"
    contact = _format_contact(p)
    sig = _signature(p)

    dispute_note = ""
    if p.disputed_amount is not None and p.disputed_amount > Decimal("0.00"):
        dispute_note = (
            f"\n\nटीप: वादग्रस्त रक्कम ₹{format_inr(p.disputed_amount)} सध्या मागितली जात नाही; "
            "केवळ बिन-वादग्रस्त रकमेची विनंती आहे."
        )

    ignore_line = "जर तुम्ही हा भरणा आधीच केला असेल, तर कृपया या संदेशाकडे दुर्लक्ष करा आणि भरण्याचा संदर्भ शेअर करा."

    if tone == Tone.POLITE:
        subject = f"भरणा स्मरणपत्र: बिल {p.invoice_number} (₹{amt})"
        text = (
            f"नमस्कार {p.buyer_name},\n\n"
            f"{p.business_name} तर्फे बिल {p.invoice_number} (दिनांक {inv_dt_str}, "
            f"देय तारीख {due_str}) ची बाकी रक्कम ₹{amt} साठी नम्र स्मरणपत्र."
            f"{dispute_note}\n\n"
            f"कृपया भरण्याची तारीख कळवावी. {ignore_line} संपर्क: {contact}."
        )
        return subject, text

    if tone == Tone.FIRM:
        subject = f"थकीत भरणा सूचना: बिल {p.invoice_number} (₹{amt})"
        # VERIFY (CA/lawyer)
        text = (
            f"प्रिय {p.buyer_name},\n\n"
            f"{p.business_name} चे बिल {p.invoice_number} (देय तारीख {due_str}) {p.days_overdue} दिवसांपासून थकीत आहे. "
            f"बाकी रक्कम: ₹{amt}. MSMED कायदा, 2006 कलम 15 नुसार स्वीकृतीपासून 45 दिवसांत भरणा आवश्यक आहे "
            f"आणि कलम 16 नुसार RBI बँक दराच्या तिप्पट मासिक चक्रवाढ व्याज लागू होते (आतापर्यंतचे व्याज: ₹{interest})."
            f"{dispute_note}\n\n"
            f"कृपया त्वरित भरणा करावा. {ignore_line} संपर्क: {contact}."
        )
        return subject, text

    subject = f"औपचारिक भरणा सूचना: बिल {p.invoice_number} (₹{amt})"
    # VERIFY (CA/lawyer)
    msme1 = (
        " 45 दिवसांपेक्षा जास्त थकबाकी असलेल्या कंपन्यांना फॉर्म MSME-1 रिपोर्टिंग लागू होऊ शकते."
        if p.buyer_type == "company"
        else ""
    )
    if channel == Channel.WHATSAPP:
        text = (
            f"प्रिय {p.buyer_name},\n"
            f"बिल {p.invoice_number} ({p.business_name}, देय {due_str}, {p.days_overdue} दिवस थकीत) चे ₹{amt} "
            f"(व्याज ₹{interest}) {deadline_str} पर्यंत न भरल्यास आम्ही MSME सुविधा परिषदेकडे अर्ज करू शकतो. "
            "आयकर कायदा 2025 कलम 37(2)(g) बाबत आपल्या कर सल्लागारांचा सल्ला घ्या."
            f"{dispute_note} {ignore_line} संपर्क: {contact}."
        )
    else:
        text = (
            f"प्रिय {p.buyer_name},\n\n"
            f"{p.business_name} च्या बिल {p.invoice_number} (देय तारीख {due_str}) चे ₹{amt} "
            f"{p.days_overdue} दिवसांपासून थकीत आहेत. कलम 15 आणि 16 (MSMED कायदा, 2006) नुसार "
            f"आतापर्यंतचे व्याज ₹{interest} आहे. {deadline_str} पर्यंत भरणा न मिळाल्यास आम्ही "
            "MSME सुविधा परिषदेकडे अर्ज करू शकतो.\n\n"
            "आयकर कायदा, 2025 कलम 37(2)(g) अंतर्गत सूक्ष्म व लघु उद्योगांना देय थकीत रकमेची वजावट "
            f"केवळ प्रत्यक्ष भरणा केल्यावरच मिळू शकते (कृपया कर सल्लागारांचा सल्ला घ्या).{msme1}"
            f"{dispute_note}\n\n"
            f"{ignore_line}\n\n"
            f"आपला विश्वासू,\n{sig}"
        )
    return subject, text


def render_reminder(
    tone: Tone,
    language: Language,
    channel: Channel,
    params: ReminderParams,
) -> RenderedMessage:
    """Render a deterministic, compliant reminder message in en, hi, gu, or mr."""
    if language == Language.EN:
        subject, text = _render_en(tone, channel, params)
    elif language == Language.HI:
        subject, text = _render_hi(tone, channel, params)
    elif language == Language.GU:
        subject, text = _render_gu(tone, channel, params)
    elif language == Language.MR:
        subject, text = _render_mr(tone, channel, params)
    else:
        raise ValueError(f"Unsupported language: {language}")

    if channel == Channel.WHATSAPP and len(text) > 900:
        text = text[:897] + "..."

    return RenderedMessage(
        subject=subject,
        text=text,
        html=_wrap_html(subject, text),
    )
