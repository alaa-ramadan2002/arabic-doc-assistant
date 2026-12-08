"""Regenerate the Arabic sample PDF used by the demo, the tests and the eval.

The PDF is committed to the repo, so you only need this script if you want to
change the sample document. It renders an RTL HTML page with headless Chrome and
prints it to PDF.

One detail matters for the text layer: Arabic ligatures are disabled in the CSS.
Chrome writes Arabic glyphs in visual order, and when the lam-alef ligature is
enabled the extractors (poppler, MuPDF) reverse the two characters inside it, so
"الأحد" comes out as "األحد". With ligatures off every character is its own
glyph and `pdftotext` returns clean logical-order Arabic.

Usage:  python scripts/make_sample_pdf.py [--out data/sample/nile_hr_policy_ar.pdf]
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PAGES: list[tuple[str, list[str]]] = [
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

HTML = """<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<style>
  @page {{ size: A4; margin: 22mm 20mm; }}
  * {{ font-feature-settings: "rlig" 0, "liga" 0, "dlig" 0, "clig" 0, "calt" 0;
       font-variant-ligatures: none; }}
  body {{ font-family: "Noto Sans Arabic", "Noto Naskh Arabic", sans-serif; font-size: 12.5pt; color: #1a1a1a; }}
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


def build_html() -> str:
    blocks = []
    for i, (title, paragraphs) in enumerate(PAGES, start=1):
        body = []
        for j, p in enumerate(paragraphs):
            cls = ' class="sub"' if (i == 1 and j == 0) else ""
            tag = "h2" if p == "مقدمة" else "p"
            body.append(f"<{tag}{cls}>{p}</{tag}>")
        blocks.append(
            f'<div class="page"><h1>{title}</h1>\n' + "\n".join(body)
            + f'<div class="foot">صفحة {i} من {len(PAGES)}</div></div>'
        )
    return HTML.format(body="\n".join(blocks))


def find_chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        path = shutil.which(name)
        if path:
            return path
    raise SystemExit("No Chrome/Chromium binary found; cannot render the sample PDF.")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/sample/nile_hr_policy_ar.pdf")
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "sample.html"
        html_path.write_text(build_html(), encoding="utf-8")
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
