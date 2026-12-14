"""Draw the design note's state diagram as inline SVG, print to PDF + PNG.
Usage: make_state_diagram.py <output path prefix>   (writes <prefix>.pdf and <prefix>.png)"""
import sys
from playwright.sync_api import sync_playwright

W, H = 2020, 990
BOX = "#eef2ff"; STROKE = "#4a55a2"; LINE = "#333"

# name -> (cx, cy, w, h)
N = {
    "Planning": (700, 120, 160, 44), "Shopping": (700, 250, 180, 70),
    "AtCheckout": (700, 400, 170, 44), "AwaitingApproval": (700, 550, 210, 56),
    "Paying": (700, 720, 160, 50),
    "Paid": (700, 850, 160, 44), "Answered": (1150, 232, 130, 44),
    "Stopped": (1480, 620, 140, 60), "SignIn": (1480, 110, 140, 44),
    "NeedInput": (1820, 300, 150, 44), "Unknown": (400, 850, 140, 44),
}
starts = [(700, 50)]
ends = [(700, 930), (1280, 232), (1480, 720), (400, 930)]

# (points, label, label x, label y, anchor)
E = []
def e(pts, label=None): E.append((pts, label))
e([(700, 59), (700, 98)])                                                    # [*] --> Planning
e([(700, 142), (700, 215)], ("brief + run request", 712, 182, "start"))      # Planning --> Shopping
e([(1510, 132), (1510, 590)], ("no OTP / no code in reply", 1522, 160, "start"))                                              # SignIn --> Stopped
e([(790, 232), (1085, 232)], ("lookup done (may_pay = false)", 937, 224, "middle"))   # Shopping --> Answered
e([(790, 272), (1450, 272), (1450, 590)], ("item not sold / step limit", 1000, 290, "middle"))  # Shopping --> Stopped
e([(700, 285), (700, 378)], ("purchase, at checkout", 688, 335, "end"))
e([(760, 378), (760, 287)], ("cart doesn't match the brief, fix it", 772, 335, "start"))  # AtCheckout --> Shopping
e([(780, 135), (880, 135), (880, 185), (1570, 185), (1570, 605), (1552, 605)], ("buy or price check? no answer", 1585, 420, "start"))  # Planning --> Stopped      # Shopping --> AtCheckout
e([(785, 400), (1390, 400), (1390, 618), (1410, 618)], ("over budget (tell real total) / cart still wrong", 1060, 392, "middle"))  # AtCheckout --> Stopped
e([(700, 422), (700, 522)], ("code verified exact total", 712, 475, "start"))        # AtCheckout --> AwaitingApproval
e([(700, 578), (700, 695)], ("yes for this cart and total", 712, 640, "start"))          # AA --> Paying
e([(805, 538), (1350, 538), (1350, 642), (1410, 642)], ("no / no answer / user moved on / no progress", 1060, 530, "middle"))  # AA --> Stopped
e([(595, 550), (420, 550), (420, 250), (610, 250)], ("order change, fix cart", 410, 330, "end"))  # AA --> Shopping
e([(700, 745), (700, 828)], ("order page reached, QR sent", 688, 800, "end"))       # Paying --> Paid
e([(620, 720), (300, 720), (300, 410), (615, 410)], ("total changed (409) or gate mismatch", 290, 590, "end"))  # Paying --> AtCheckout
e([(1215, 232), (1270, 232)])                                                # Answered --> [*]
e([(700, 872), (700, 919)])                                                  # Paid --> [*]
e([(1480, 650), (1480, 709)])                                                 # Stopped --> [*]
e([(1820, 322), (1820, 630), (1560, 630)], ("no answer / cap", 1832, 480, "start"))   # NeedInput --> Stopped
e([(640, 742), (400, 742), (400, 826)], ("Pay clicked, result unclear (never retried)", 388, 795, "end"))  # Paying --> Unknown
e([(400, 872), (400, 919)])                                                  # Unknown --> [*]
e([(615, 394), (360, 394), (360, 705), (618, 705)], ("yes already recorded for this cart and total", 372, 650, "start"))  # AtCheckout --> Paying
e([(765, 745), (765, 805), (1440, 805), (1440, 652)], ("gateway failed twice / payment OTP rejected", 1100, 797, "middle"))  # Paying --> Stopped
#                                                # Stopped --> [*]
# self loops (cubic): AwaitingApproval, Paying
LOOPS = [
    ("M 805 558 C 905 550 905 596 806 582", ("question answered or unclear reply, ask again", 925, 574, "start")),
    ("M 780 706 C 880 690 880 752 781 736", ("gateway error, same cart, retry", 900, 726, "start")),
]

def halo(l):
    t, x, y, a = l
    return f'<text x="{x}" y="{y}" text-anchor="{a}" class="lbl">{t}</text>'

s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Helvetica, Arial, sans-serif">',
 '<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#333"/></marker></defs>',
 '<style>.lbl{font-size:14px;fill:#111;stroke:#fff;stroke-width:6px;paint-order:stroke;stroke-linejoin:round}.nm{font-size:16px;fill:#111;text-anchor:middle;dominant-baseline:central}.note{font-size:13px;fill:#222}</style>']
for pts, _ in E:
    d = "M " + " L ".join(f"{x} {y}" for x, y in pts)
    s.append(f'<path d="{d}" fill="none" stroke="{LINE}" stroke-width="1.6" stroke-linejoin="round" marker-end="url(#ar)"/>')
for d, _ in LOOPS:
    s.append(f'<path d="{d}" fill="none" stroke="{LINE}" stroke-width="1.6" marker-end="url(#ar)"/>')
for n, (cx, cy, w, h) in N.items():
    s.append(f'<rect x="{cx-w/2}" y="{cy-h/2}" width="{w}" height="{h}" rx="12" fill="{BOX}" stroke="{STROKE}" stroke-width="1.6"/>')
    s.append(f'<text x="{cx}" y="{cy}" class="nm">{n}</text>')
for x, y in starts:
    s.append(f'<circle cx="{x}" cy="{y}" r="9" fill="#222"/>')
for x, y in ends:
    s.append(f'<circle cx="{x}" cy="{y}" r="10" fill="#fff" stroke="#222" stroke-width="2"/><circle cx="{x}" cy="{y}" r="5.5" fill="#222"/>')
# note attached to SignIn
s.append(f'<rect x="1000" y="70" width="380" height="101" fill="#fff8c5" stroke="#b59b1a" stroke-width="1.4"/>')
for i, t in enumerate(["Interrupt from ANY browser state: first sign-in,",
    "session expired, or a code needed at payment.",
    "After the OTP, return to that state.",
    "Any state also stops on deadline / loop guard / caps."]):
    s.append(f'<text x="1010" y="{93+i*21}" class="note">{t}</text>')
s.append(f'<path d="M 1380 110 L 1410 110" stroke="#b59b1a" stroke-width="1.4" stroke-dasharray="4 3" fill="none"/>')
# note attached to NeedInput (above it)
s.append(f'<rect x="1640" y="170" width="370" height="80" fill="#fff8c5" stroke="#b59b1a" stroke-width="1.4"/>')
for i, t in enumerate(["Interrupt from ANY browser state for the",
    "unforeseen (CAPTCHA, pack size). Answer returns",
    "to that state; never pays."]):
    s.append(f'<text x="1650" y="{192+i*21}" class="note">{t}</text>')
s.append(f'<path d="M 1820 250 L 1820 278" stroke="#b59b1a" stroke-width="1.4" stroke-dasharray="4 3" fill="none"/>')
for _, l in E:
    if l: s.append(halo(l))
for _, l in LOOPS:
    s.append(halo(l))
s.append("</svg>")
svg = "\n".join(s)

html = f'''<html><head><meta charset="utf-8"><style>
body{{margin:0;padding:24px 30px;font-family:Helvetica,Arial,sans-serif;background:#fff;width:{W}px}}
h1{{font-size:26px;margin:0 0 4px}} p{{margin:0 0 10px;color:#555;font-size:14px}}
</style></head><body><h1>FreshCart agent: run states</h1>
{svg}</body></html>'''

prefix = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": W + 60, "height": H + 120})
    pg.set_content(html)
    pg.screenshot(path=prefix + ".png", full_page=True)
    pg.pdf(path=prefix + ".pdf", width=f"{W+60}px", height=f"{H+130}px", print_background=True, page_ranges="1")
    b.close()
