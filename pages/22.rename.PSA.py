import io
import os
import re
import zipfile
import tempfile
import streamlit as st
import fitz  # PyMuPDF
import pytesseract
from PIL import Image, ImageEnhance

st.set_page_config(page_title="Auto Rename PDF (OCR)", page_icon="📝", layout="wide")

st.title("📝 Auto Rename PDF - Wajib Pajak & Nomor STP")
st.write(
    "Upload banyak file PDF. Program akan otomatis mendeteksi jika halaman **terbalik/miring (90°/180°/270°)**, "
    "membaca **halaman pertama** menggunakan OCR, mengambil **Nama Wajib Pajak** dan **Nomor STP** (tanpa `/`), "
    "lalu menghasilkan **ZIP berisi PDF yang sudah di-rename** dan **script PowerShell siap copy-paste**."
)

def bersihkan_nama_file(teks: str) -> str:
    """Hapus karakter terlarang Windows dan simbol noise hasil OCR (termasuk $)."""
    teks = re.sub(r'[\\/*?:"<>|$#@!%^&+=~`{}\[\];]', "", teks)
    teks = re.sub(r'\s+', " ", teks).strip()
    return teks

def proses_gambar_ocr(img: Image.Image) -> Image.Image:
    """Konversi ke grayscale dan naikkan kontras agar teks scan lebih tajam."""
    img = img.convert("L")
    img = ImageEnhance.Contrast(img).enhance(1.8)
    return img

def putar_otomatis_osd(img: Image.Image) -> Image.Image:
    """Deteksi orientasi otomatis menggunakan Tesseract OSD."""
    try:
        osd = pytesseract.image_to_osd(img)
        match = re.search(r"Rotate:\s*(\d+)", osd)
        if match:
            angle = int(match.group(1))
            if angle in (90, 180, 270):
                # PIL rotate berlawanan arah jarum jam, jadi pakai -angle
                return img.rotate(-angle, expand=True)
    except Exception:
        pass
    return img

def parse_data(text: str):
    nama_wp = ""
    nomor_stp = ""

    # 1. Cari Nama Wajib Pajak setelah frasa 'dari Wajib Pajak'
    match_nama = re.search(
        r"(?:dari\s+)?wajib\s+pajak[\s\S]{0,200}?n\s*a\s*m\s*a\s*[:;.\-=]?\s*([^\n\r]+)",
        text,
        re.IGNORECASE
    )
    if match_nama:
        kandidat = match_nama.group(1)
        # Buang semua karakter selain huruf/angka di awal kalimat (termasuk $, :, -, titik)
        kandidat = re.sub(r"^[^A-Za-z0-9]+", "", kandidat).strip()
        nama_wp = bersihkan_nama_file(kandidat)

    # Fallback Nama WP: jika ada lebih dari 1 baris "Nama", ambil yang kedua
    if not nama_wp:
        semua_nama = re.findall(r"^\s*Nama\s*[:;.\-=]?\s*([^\n\r]+)", text, re.IGNORECASE | re.MULTILINE)
        if len(semua_nama) >= 2:
            kandidat = re.sub(r"^[^A-Za-z0-9]+", "", semua_nama[1]).strip()
            nama_wp = bersihkan_nama_file(kandidat)
        elif len(semua_nama) == 1:
            kandidat = re.sub(r"^[^A-Za-z0-9]+", "", semua_nama[0]).strip()
            nama_wp = bersihkan_nama_file(kandidat)

    # 2. Cari Nomor STP (contoh: 00182/107/20/005/20)
    match_nomor = re.search(
        r"No(?:mor)?\s*[:;.\-=]?\s*([0-9][0-9/\-\s]{10,28}[0-9])",
        text,
        re.IGNORECASE
    )
    if match_nomor:
        nomor_stp = re.sub(r"[^0-9]", "", match_nomor.group(1))
    else:
        match_fallback = re.search(r"\b\d{4,6}\s*/\s*\d{2,4}\s*/\s*\d{2}\s*/\s*\d{2,4}\s*/\s*\d{2}\b", text)
        if match_fallback:
            nomor_stp = re.sub(r"[^0-9]", "", match_fallback.group(0))

    return nama_wp, nomor_stp

def ekstrak_dan_parse_halaman_1(pdf_bytes: bytes):
    """
    Membaca halaman pertama.
    Jika hasil OCR masih belum menemukan Nama/Nomor (misal halaman terbalik),
    otomatis mencoba putar 180°, 90°, dan 270°.
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc.load_page(0)
    text = page.get_text("text")

    # 1. Cek jika PDF sudah berisi teks asli (bukan scan)
    if len(text.strip()) >= 50:
        nama_wp, nomor_stp = parse_data(text)
        if nama_wp or nomor_stp:
            doc.close()
            return text, nama_wp, nomor_stp, "Teks Asli"

    # 2. Jika hasil scan/gambar, render halaman 1 ke gambar
    pix = page.get_pixmap(dpi=300)
    doc.close()

    base_img = proses_gambar_ocr(Image.open(io.BytesIO(pix.tobytes("png"))))

    # Coba deteksi orientasi otomatis dulu (OSD)
    img_osd = putar_otomatis_osd(base_img)
    text_terbaik = pytesseract.image_to_string(img_osd, config="--psm 3")
    nama_terbaik, nomor_terbaik = parse_data(text_terbaik)
    sudut_terbaik = "OSD Auto"

    if nama_terbaik and nomor_terbaik:
        return text_terbaik, nama_terbaik, nomor_terbaik, sudut_terbaik

    # 3. Pengaman tambahan: Jika OSD meleset, coba putar manual 180°, 90°, 270°
    for sudut in [180, 90, 270]:
        img_rot = base_img.rotate(sudut, expand=True)
        txt = pytesseract.image_to_string(img_rot, config="--psm 3")
        nama, nomor = parse_data(txt)

        if nama and nomor:
            return txt, nama, nomor, f"Auto-Rotate {sudut}°"

        if (nama or nomor) and not (nama_terbaik or nomor_terbaik):
            text_terbaik, nama_terbaik, nomor_terbaik, sudut_terbaik = txt, nama, nomor, f"Auto-Rotate {sudut}°"

    return text_terbaik, nama_terbaik, nomor_terbaik, sudut_terbaik

def escape_ps(teks: str) -> str:
    return teks.replace("'", "''")

# ================= UI STREAMLIT =================
uploaded_files = st.file_uploader(
    "Pilih file PDF (bisa banyak file sekaligus)",
    type=["pdf"],
    accept_multiple_files=True
)

if uploaded_files:
    st.info(f"**{len(uploaded_files)} file PDF** siap diproses.")

    if st.button("🚀 Ekstrak & Siapkan Hasil Rename", type="primary"):
        progress_bar = st.progress(0)
        status_text = st.empty()

        hasil_tabel = []
        debug_ocr = []
        ps_lines = [
            "# Script PowerShell untuk merename file PDF secara lokal",
            "# Jalankan perintah ini di dalam folder yang sama dengan file PDF asli Anda.",
            ""
        ]

        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp_zip:
            zip_path = tmp_zip.name

        nama_terpakai = {}

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zip_file:
            total = len(uploaded_files)

            for idx, uploaded_file in enumerate(uploaded_files):
                orig_name = uploaded_file.name
                status_text.text(f"Memproses ({idx + 1}/{total}): {orig_name}")

                try:
                    uploaded_file.seek(0)
                    pdf_bytes = uploaded_file.read()

                    raw_text, nama_wp, nomor_stp, metode = ekstrak_dan_parse_halaman_1(pdf_bytes)
                    debug_ocr.append((orig_name, metode, raw_text))

                    if nama_wp and nomor_stp:
                        base_new_name = f"{nama_wp} {nomor_stp}"
                        status = "Berhasil"
                    elif nama_wp or nomor_stp:
                        base_new_name = f"{nama_wp or 'TANPA_NAMA'} {nomor_stp or 'TANPA_NO'}"
                        status = "Sebagian"
                    else:
                        base_new_name = os.path.splitext(orig_name)[0]
                        status = "Gagal Parse"

                    new_name = f"{base_new_name}.pdf"
                    if new_name.lower() in nama_terpakai:
                        nama_terpakai[new_name.lower()] += 1
                        new_name = f"{base_new_name}_{nama_terpakai[new_name.lower()]}.pdf"
                    else:
                        nama_terpakai[new_name.lower()] = 1

                    zip_file.writestr(new_name, pdf_bytes)

                    if orig_name != new_name:
                        ps_lines.append(
                            f"if (Test-Path -LiteralPath '{escape_ps(orig_name)}') {{ "
                            f"Rename-Item -LiteralPath '{escape_ps(orig_name)}' -NewName '{escape_ps(new_name)}' "
                            f"}} else {{ Write-Warning 'File tidak ditemukan: {escape_ps(orig_name)}' }}"
                        )

                    hasil_tabel.append({
                        "Nama Asli": orig_name,
                        "Nama Wajib Pajak": nama_wp,
                        "Nomor STP": nomor_stp,
                        "Nama Baru": new_name,
                        "Orientasi/Metode": metode,
                        "Status": status
                    })

                except Exception as e:
                    hasil_tabel.append({
                        "Nama Asli": orig_name,
                        "Nama Wajib Pajak": "",
                        "Nomor STP": "",
                        "Nama Baru": orig_name,
                        "Orientasi/Metode": "-",
                        "Status": f"Error: {e}"
                    })

                progress_bar.progress((idx + 1) / total)

        status_text.success(f"Selesai memproses {total} file!")

        st.subheader("📊 Preview Hasil Ekstraksi")
        st.dataframe(hasil_tabel, use_container_width=True)

        with open(zip_path, "rb") as f:
            zip_bytes = f.read()

        ps_script = "\n".join(ps_lines)

        st.subheader("⬇️ Output Hasil")
        st.download_button(
            label="📦 Download Semua PDF (ZIP Sudah Di-rename)",
            data=zip_bytes,
            file_name="pdf_renamed.zip",
            mime="application/zip",
            type="primary"
        )

        st.subheader("💻 Script PowerShell (Klik ikon Copy di pojok kanan atas)")
        st.code(ps_script, language="powershell")

        with st.expander("🔍 Debug: Lihat Teks Mentah Hasil OCR"):
            for fname, metode, txt in debug_ocr:
                st.markdown(f"**{fname}** — *{metode}*")
                st.text(txt if txt.strip() else "(Kosong - tidak ada teks terbaca)")
                st.divider()
