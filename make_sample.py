"""สร้างเล่มตัวอย่างที่ตั้งใจใส่ข้อผิดพลาดไว้ เพื่อทดสอบระบบ
ใช้: python make_sample.py  -> สร้าง /data/sample_thesis.docx
ข้อผิดพลาดที่ใส่ไว้: ขอบซ้ายผิด, ฟอนต์ Arial 12pt, ไม่มีบทที่ 4-5/บรรณานุกรม, ตารางกว้างล้นขอบ
"""
import os
from docx import Document
from docx.shared import Cm, Pt

out = os.environ.get("SAMPLE_OUT", "/data/sample_thesis.docx")
doc = Document()
s = doc.sections[0]
s.page_width, s.page_height = Cm(21), Cm(29.7)
s.left_margin = Cm(2.54)   # ผิด: ควร 3.81
s.right_margin = Cm(2.54)
s.top_margin = Cm(3.81)
s.bottom_margin = Cm(2.54)

def para(text, size=12, font="Arial"):
    p = doc.add_paragraph()
    r = p.add_run(text)
    r.font.name, r.font.size = font, Pt(size)

para("บทที่ 1 บทนำ", 14)
para("นี่คือเนื้อหาตัวอย่างของเล่มโครงงาน " * 15)
para("บทที่ 2 ทฤษฎีที่เกี่ยวข้อง", 14)
para("เนื้อหาทฤษฎีตัวอย่าง " * 25)
para("บทที่ 3 วิธีดำเนินงาน", 14)
para("ตารางด้านล่างกว้างเกินพื้นที่หน้ากระดาษ:")

t = doc.add_table(rows=3, cols=5)
t.style = "Table Grid"
t.autofit = False
for row in t.rows:
    for c in row.cells:
        c.width = Cm(4.5)  # 5 x 4.5 = 22.5 ซม. > ความกว้างกระดาษ
        c.text = "ข้อมูล"
doc.save(out)
print("saved", out)
