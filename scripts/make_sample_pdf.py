"""Regenerate the bundled sample PDFs used by the demo, the tests and the eval.

Two documents, same fictional company and the same facts: one Arabic, one
English. Both are committed to the repo, so you only need this script if you
want to change a sample. It renders an HTML page with headless Chrome and prints
it to PDF.

One detail matters for the text layer: Arabic ligatures are disabled in the CSS.
Chrome writes Arabic glyphs in visual order, and when the lam-alef ligature is
enabled the extractors (poppler, MuPDF) reverse the two characters inside it, so
"الأحد" comes out as "األحد". With ligatures off every character is its own
glyph and `pdftotext` returns clean logical-order Arabic. The same setting is
harmless for English and keeps the two documents on one code path.

Usage:  python scripts/make_sample_pdf.py [--lang ar|en] [--out PATH]
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PAGES_AR: list[tuple[str, list[str]]] = [
    (
        "دليل سياسات الموارد البشرية",
        [
            "شركة النيل للتقنية — إصدار ٢٠٢٦",
            "مقدمة",
            "يهدف هذا الدليل إلى توضيح السياسات والإجراءات المعتمدة في شركة النيل للتقنية، ويُعدّ مرجعاً رسمياً لجميع الموظفين. "
            "يُطبَّق هذا الدليل على جميع الموظفين بدوام كامل وبدوام جزئي، ولا يُطبَّق على المتعاقدين المستقلين إلا إذا نصّ عقدهم على غير ذلك.",
            "تسري أحكام هذا الدليل اعتباراً من الأول من يناير ٢٠٢٦، وتُلغى كل السياسات السابقة التي تتعارض معه.",
            "تُحدَّث هذه السياسات مرة كل عام، ويُبلَّغ الموظفون بأي تعديل جوهري قبل ثلاثين يوماً من تاريخ تطبيقه.",
            "أي استثناء على بنود هذا الدليل يتطلب موافقة مكتوبة من مدير الموارد البشرية قبل العمل به.",
        ],
    ),
    (
        "ساعات العمل والعمل عن بُعد",
        [
            "ساعات العمل الرسمية من التاسعة صباحاً حتى الخامسة مساءً، من الأحد إلى الخميس، ويوم الجمعة عطلة أسبوعية.",
            "يُسمح للموظف بالعمل عن بُعد لمدة ثلاثة أيام في الأسبوع بشرط موافقة المدير المباشر مسبقاً.",
            "يجب على الموظف تسجيل الحضور والانصراف يومياً عبر نظام الموارد البشرية.",
            "تُحسب ساعات العمل الإضافية بعد الخامسة مساءً، ويُصرف عنها بدل نقدي أو إجازة تعويضية.",
            "لا يجوز أن تتجاوز ساعات العمل الإضافية عشر ساعات في الأسبوع الواحد.",
            "في شهر رمضان تبدأ ساعات العمل في العاشرة صباحاً وتنتهي في الثانية بعد الظهر.",
        ],
    ),
    (
        "الإجــازة السنوية",
        [
            "يستحق الموظف إجازة سنوية مدفوعة الأجر مقدارها ثلاثون (٣٠) يوماً لكل سنة خدمة كاملة.",
            "يجب تقديم طلب الإجازة السنوية قبل أربعة عشر (١٤) يوماً على الأقل من تاريخ البدء.",
            "لا يجوز ترحيل أكثر من خمسة (٥) أيام إلى السنة التالية، وتُلغى الأيام الزائدة دون تعويض.",
            "يحق للموظف بيع ما لا يزيد عن سبعة (٧) أيام من رصيد إجازته السنوية في نهاية السنة.",
            "تُلغى الإجازة التي لم يعتمدها المدير المباشر قبل تاريخ البدء، ويُعاد الرصيد كما كان.",
        ],
    ),
    (
        "الإجازة المرضية والإجازات الأخرى",
        [
            "يجب تقديم تقرير طبي معتمد خلال ثمانٍ وأربعين (٤٨) ساعة من الغياب بسبب المرض.",
            "تستحق الموظفة إجازة وضع مدتها تسعون (٩٠) يوماً مدفوعة الأجر.",
            "تُمنح إجازة الوفاة ثلاثة أيام لأقارب الدرجة الأولى.",
            "تُمنح إجازة زواج سبعة أيام تُستخدم خلال ثلاثة أشهر من تاريخ العقد.",
            "تُحسب الإجازة المرضية التي تتجاوز ثلاثة أيام من رصيد الإجازة السنوية إذا لم يُقدَّم تقرير طبي معتمد.",
        ],
    ),
    (
        "المصروفات والسفر",
        [
            "سقف مصروفات السفر المحلي خمسة آلاف (٥٠٠٠) جنيه مصري لكل رحلة، ويشمل ذلك الإقامة والانتقالات.",
            "يجب تقديم فواتير المصروفات الأصلية خلال ثلاثين (٣٠) يوماً من تاريخ انتهاء الرحلة.",
            "يكون السفر على الدرجة الاقتصادية، ويُستثنى من ذلك الرحلات التي تتجاوز مدتها سبع ساعات بموافقة مسبقة.",
            "يُصرف بدل الإقامة في القاهرة الكبرى بمقدار ألف (١٠٠٠) جنيه لليلة الواحدة.",
            "لا تُعتمد مصروفات المشروبات أو الترفيه ضمن تقرير المصروفات.",
        ],
    ),
    (
        "أمن المعلومات",
        [
            "يجب الإبلاغ عن أي حادث أمني أو اشتباه في تسريب بيانات إلى فريق أمن المعلومات خلال أربع وعشرين (٢٤) ساعة من اكتشافه.",
            "يجب أن تتكوّن كلمة المرور من أربعة عشر (١٤) حرفاً على الأقل وأن تُغيَّر كل تسعين (٩٠) يوماً.",
            "يُمنع مشاركة بيانات الدخول مع أي شخص آخر، بما في ذلك أعضاء الفريق.",
            "يُحظر ترك أجهزة الحاسوب المحمولة في السيارات أو الأماكن العامة دون رقابة.",
            "المصادقة الثنائية إلزامية على البريد الإلكتروني وأنظمة الإنتاج.",
        ],
    ),
    (
        "التدريب وجهات الاتصال",
        [
            "رصدت الشركة ميزانية سنوية للتدريب مقدارها عشرة آلاف (١٠٠٠٠) جنيه لكل موظف.",
            "يمكن للموظف التقدم بطلب تدريب خارجي بعد موافقة المدير المباشر وإدارة الموارد البشرية.",
            "يجب أن يقدّم الموظف تقريراً عن التدريب خلال أسبوعين من انتهائه.",
            "للاستفسار عن أي بند في هذا الدليل، يُرجى التواصل مع إدارة الموارد البشرية على البريد hr@nile-tech.example أو على الرقم ١٩٨٧٦.",
        ],
    ),
]

PAGES_EN: list[tuple[str, list[str]]] = [
    (
        "Human Resources Policy Handbook",
        [
            "Nile Tech Company · 2026 edition",
            "Introduction",
            "This handbook sets out the policies and procedures adopted by Nile Tech Company and is the "
            "official reference for every employee. It applies to all full-time and part-time employees, "
            "and to independent contractors only where their contract says so.",
            "These rules take effect on 1 January 2026 and replace any earlier policy that conflicts with them.",
            "The handbook is reviewed once a year, and employees are told about any material change thirty "
            "days before it applies.",
            "Any exception to a clause in this handbook needs written approval from the HR manager before it "
            "is used.",
        ],
    ),
    (
        "Working hours and remote work",
        [
            "Official working hours are 9am to 5pm, Sunday to Thursday. Friday is the weekly day off.",
            "An employee may work remotely for up to three days a week with prior approval from their direct "
            "manager.",
            "Every employee must record their check-in and check-out each day in the HR system.",
            "Overtime is counted after 5pm and is paid as a cash allowance or taken as compensatory leave.",
            "Overtime must not exceed ten hours in a single week.",
            "During Ramadan, working hours start at 10am and end at 2pm.",
        ],
    ),
    (
        "Annual leave",
        [
            "An employee earns paid annual leave of thirty (30) days for each completed year of service.",
            "An annual leave request must be submitted at least fourteen (14) days before the start date.",
            "No more than five (5) days may be carried into the next year, and any days beyond that are "
            "cancelled without compensation.",
            "An employee may sell no more than seven (7) days of their annual leave balance at the end of "
            "the year.",
            "Leave that the direct manager has not approved before the start date is cancelled and the "
            "balance is restored.",
        ],
    ),
    (
        "Sick leave and other leave",
        [
            "A certified medical report must be submitted within forty-eight (48) hours of an absence due to "
            "illness.",
            "A female employee is entitled to ninety (90) days of paid maternity leave.",
            "Bereavement leave of three days is granted for first-degree relatives.",
            "Marriage leave of seven days is granted and must be used within three months of the marriage "
            "contract.",
            "Sick leave beyond three days is deducted from the annual leave balance if no certified medical "
            "report was submitted.",
        ],
    ),
    (
        "Expenses and travel",
        [
            "The cap on domestic travel expenses is 5000 Egyptian pounds per trip, covering accommodation and "
            "transport.",
            "Original expense receipts must be submitted within thirty (30) days of the end of the trip.",
            "Travel is in economy class, except for trips longer than seven hours with prior approval.",
            "The accommodation allowance in Greater Cairo is 1000 Egyptian pounds per night.",
            "Drinks and entertainment are not accepted in an expense report.",
        ],
    ),
    (
        "Information security",
        [
            "Any security incident, or suspected data leak, must be reported to the information security team "
            "within twenty-four (24) hours of discovery.",
            "A password must be at least fourteen (14) characters long and must be changed every ninety (90) "
            "days.",
            "Sharing login details with anyone else, including team members, is forbidden.",
            "Leaving a laptop in a car or a public place unattended is not allowed.",
            "Two-factor authentication is mandatory on email and on production systems.",
        ],
    ),
    (
        "Training and contacts",
        [
            "The company sets an annual training budget of 10000 Egyptian pounds per employee.",
            "An employee may request external training after approval from their direct manager and from HR.",
            "A training report must be submitted within two weeks of finishing the course.",
            "For any question about this handbook, contact the HR department at hr@nile-tech.example or on "
            "19876.",
        ],
    ),
]

DOCUMENTS: dict[str, dict] = {
    "ar": {
        "pages": PAGES_AR,
        "dir": "rtl",
        "font": '"Noto Sans Arabic", "Noto Naskh Arabic", sans-serif',
        "intro": "مقدمة",
        "footer": "صفحة {i} من {n}",
        "out": "data/sample/nile_hr_policy_ar.pdf",
    },
    "en": {
        "pages": PAGES_EN,
        "dir": "ltr",
        "font": '"Helvetica Neue", Helvetica, Arial, sans-serif',
        "intro": "Introduction",
        "footer": "Page {i} of {n}",
        "out": "data/sample/nile_hr_policy_en.pdf",
    },
}

HTML = """<!doctype html>
<html lang="{lang}" dir="{dir}"><head><meta charset="utf-8">
<style>
  @page {{ size: A4; margin: 22mm 20mm; }}
  * {{ font-feature-settings: "rlig" 0, "liga" 0, "dlig" 0, "clig" 0, "calt" 0;
       font-variant-ligatures: none; }}
  body {{ font-family: {font}; font-size: 12.5pt; color: #1a1a1a; }}
  .page {{ page-break-after: always; }}
  .page:last-child {{ page-break-after: auto; }}
  h1 {{ font-size: 20pt; color: #123a5f; margin: 0 0 4mm 0; }}
  h2 {{ font-size: 15pt; color: #123a5f; border-bottom: 1px solid #c9d6e2; padding-bottom: 2mm; margin: 0 0 6mm 0; }}
  .sub {{ color: #5a6b7a; font-size: 11pt; margin-bottom: 10mm; }}
  p {{ line-height: 1.95; margin: 0 0 5mm 0; text-align: justify; }}
  .foot {{ margin-top: 12mm; color: #8494a3; font-size: 9pt; }}
</style></head><body>
{body}
</body></html>
"""


def build_html(lang: str = "ar") -> str:
    spec = DOCUMENTS[lang]
    pages = spec["pages"]
    blocks = []
    for i, (title, paragraphs) in enumerate(pages, start=1):
        body = []
        for j, p in enumerate(paragraphs):
            cls = ' class="sub"' if (i == 1 and j == 0) else ""
            tag = "h2" if p == spec["intro"] else "p"
            body.append(f"<{tag}{cls}>{p}</{tag}>")
        footer = spec["footer"].format(i=i, n=len(pages))
        blocks.append(
            f'<div class="page"><h1>{title}</h1>\n' + "\n".join(body)
            + f'<div class="foot">{footer}</div></div>'
        )
    return HTML.format(lang=lang, dir=spec["dir"], font=spec["font"], body="\n".join(blocks))


def find_chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(name)
        if path:
            return path
    raise SystemExit("No Chrome/Chromium binary found; cannot render the sample PDF.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=sorted(DOCUMENTS), default="ar")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out = Path(args.out or DOCUMENTS[args.lang]["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "sample.html"
        html_path.write_text(build_html(args.lang), encoding="utf-8")
        cmd = [
            find_chrome(), "--headless=new", "--no-sandbox", "--disable-gpu",
            "--no-pdf-header-footer", "--run-all-compositor-stages-before-draw",
            "--virtual-time-budget=4000",
            f"--print-to-pdf={out.resolve()}", html_path.resolve().as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if not out.exists():
            sys.stderr.write(proc.stdout + proc.stderr)
            return 1
    print(f"wrote {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
