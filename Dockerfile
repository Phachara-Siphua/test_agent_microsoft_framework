FROM python:3.12-slim

# LibreOffice (แปลง docx -> pdf) + ฟอนต์ไทย
RUN apt-get update && apt-get install -y --no-install-recommends \
        libreoffice-writer \
        fonts-thai-tlwg \
        fontconfig \
    && rm -rf /var/lib/apt/lists/*

# ฟอนต์เพิ่มเติม (เช่น TH Sarabun New) วางไฟล์ .ttf ไว้ในโฟลเดอร์ fonts/
COPY fonts/ /usr/share/fonts/truetype/custom/
RUN fc-cache -f

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --pre -r requirements.txt

COPY . .

# โฟลเดอร์ที่จะ mount จากเครื่องเรา
RUN mkdir -p /data /output
ENV HOME=/tmp

EXPOSE 8000
CMD ["python", "app.py"]
