import io
import os
import re
import zipfile
import tempfile
import streamlit as st
import fitz  # PyMuPDF
import pytesseract
from PIL import Image

# Jika di Windows dan tesseract belum masuk PATH, sesuaikan path di bawah ini:
# pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

st.set_page_config(page_title="Auto Rename PDF (OCR)", page_icon="📝", layout="wide")

st.title("📝 Auto Rename PDF - Wajib Pajak & Nomor STP")
st.write(
    "Upload banyak file PDF. Program akan membaca **halaman pertama** menggunakan OCR, "
    "mengambil **Nama Wajib Pajak** (di bawah *dari Wajib Pajak*) dan **Nomor STP** (tanpa tanda `/`), "
    "lalu menghasilkan **ZIP berisi PDF yang sudah di-rename** dan **script PowerShell** untuk rename di lokal."
)

def bersihkan_nama_file(teks: str) -> str:
    """Menghapus karakter yang tidak valid untuk nama file Windows."""
    teks = re.sub(r'[\\/*?:"<>|]', "", teks)
    teks = re.sub(r'\s+', " ", teks).strip()
    return teks

def ekstrak_teks_halaman_1(pdf_bytes: bytes) -> str:
    """Mengambil teks dari halaman pertama. Jika kosong/scan, gunakan OCR."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc.load_page(0)
    
    # Coba ambil teks langsung terlebih dahulu (cepat)
    text = page.get_text("text")
    
    # Jika teks terlalu sedikit (PDF hasil scan/gambar), gunakan OCR
    if len(text.strip()) < 50:
        pix = page.get_pixmap(dpi=300)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        # Konversi ke grayscale agar OCR lebih akurat pada hasil scan
        img = img.convert("L")
        text = pytesseract.image_to_string(img, config="--psm 6")
    
    doc.close()
    return text

def parse_data(text: str):
    """
    Mencari:
    1. Nama setelah paragraf 'dari Wajib Pajak' -> 'Nama : ...'
    2. Nomor STP setelah 'Nomor : ...' -> hanya angka (tanpa /)
    """
    nama_wp = ""
    nomor_stp = ""

    # 1. Cari Nama Wajib Pajak (setelah frasa 'dari Wajib Pajak')
    match_nama = re.search(
        r"dari\s+Wajib\s+Pajak[\s\S]{0,80}?Nama\s*[:;]\s*([^\n\r]+)",
        text,
        re.IGNORECASE
    )
    if match_nama:
        nama_wp = bersihkan_nama_file(match_nama.group(1))
        # Kadang OCR membaca titik dua atau spasi berlebih di awal
        nama_wp = re.sub(r"^[:;\-\s]+", "", nama_wp).strip()

    # 2. Cari Nomor STP (format seperti 00182/107/20/005/20)
    # Prioritas: cari yang diawali kata "Nomor"
    match_nomor = re.search(
        r"Nomor\s*[:;]\s*([0-9/\-\s]{10,30})",
        text,
        re.IGNORECASE
    )
    if match_nomor:
        # Ambil hanya angka (buang '/', spasi, dll)
        nomor_stp = re.sub(r"[^0-9]", "", match_nomor.group(1))
    else:
        # Fallback: cari pola angka dengan garis miring seperti 00182/107/20/005/20
        match_fallback = re.search(r"\b\d{4,6}/\d{2,4}/\d{2}/\d{2,4}/\d{2}\b", text)
        if match_fallback:
            nomor_stp = re.sub(r"[^0-9]", "", match_fallback.group(0))

    return nama_wp, nomor_stp

def escape_ps(teks: str) -> str:
    """Escape karakter petik tunggal untuk PowerShell."""
    return teks.replace("'", "''")

# ================= UI STREAMLIT =================
uploaded_files = st.file_uploader(
    "Pilih file PDF (bisa banyak file sekaligus)",
    type=["pdf"],
    accept_multiple_files=True
)

with st.expander("⚙️ Pengaturan Path Tesseract (Opsional untuk Windows)"):
    tesseract_path = st.text_input(
        "Path tesseract.exe (kosongkan jika sudah ada di PATH sistem)",
        value=r"C:\Program Files\Tesseract-OCR\tesseract.exe" if os.name == "nt" else ""
    )
    if tesseract_path and os.path.exists(tesseract_path):
        pytesseract.pytesseract.tesseract_cmd = tesseract_path

if uploaded_files:
    st.info(f"**{len(uploaded_files)} file PDF** siap diproses.")

    if st.button("🚀 Ekstrak & Siapkan Hasil Rename", type="primary"):
        progress_bar = st.progress(0)
        status_text = st.empty()

        hasil_tabel = []
        ps_lines = [
            "# Script PowerShell untuk merename file PDF secara lokal",
            "# Letakkan file .ps1 ini di dalam folder yang sama dengan file PDF Anda, lalu jalankan.",
            ""
        ]

        # Simpan ZIP ke file sementara agar hemat RAM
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

                    raw_text = ekstrak_teks_halaman_1(pdf_bytes)
                    nama_wp, nomor_stp = parse_data(raw_text)

                    if nama_wp and nomor_stp:
                        base_new_name = f"{nama_wp} {nomor_stp}"
                        status = "Berhasil"
                    elif nama_wp or nomor_stp:
                        base_new_name = f"{nama_wp or 'TANPA_NAMA'} {nomor_stp or 'TANPA_NO'}"
                        status = "Sebagian"
                    else:
                        base_new_name = os.path.splitext(orig_name)[0]
                        status = "Gagal Parse"

                    # Cegah duplikat nama file jika ada 2 dokumen dengan WP & STP sama
                    new_name = f"{base_new_name}.pdf"
                    if new_name.lower() in nama_terpakai:
                        nama_terpakai[new_name.lower()] += 1
                        new_name = f"{base_new_name}_{nama_terpakai[new_name.lower()]}.pdf"
                    else:
                        nama_terpakai[new_name.lower()] = 1

                    # 1. Masukkan PDF ke ZIP dengan nama baru
                    zip_file.writestr(new_name, pdf_bytes)

                    # 2. Tambahkan perintah rename ke script PowerShell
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
                        "Status": status
                    })

                except Exception as e:
                    hasil_tabel.append({
                        "Nama Asli": orig_name,
                        "Nama Wajib Pajak": "",
                        "Nomor STP": "",
                        "Nama Baru": orig_name,
                        "Status": f"Error: {e}"
                    })

                progress_bar.progress((idx + 1) / total)

        status_text.success(f"Selesai memproses {total} file!")

        # Tampilkan preview hasil
        st.subheader("📊 Preview Hasil Ekstraksi")
        st.dataframe(hasil_tabel, use_container_width=True)

        # Siapkan file output
        with open(zip_path, "rb") as f:
            zip_bytes = f.read()

        ps_script = "\n".join(ps_lines)

        st.subheader("⬇️ Download Output")
        col1, col2 = st.columns(2)
        with col1:
            st.download_button(
                label="📦 Download Semua PDF (ZIP Sudah Di-rename)",
                data=zip_bytes,
                file_name="pdf_renamed.zip",
                mime="application/zip",
                type="primary"
            )
        with col2:
            st.download_button(
                label="💻 Download Script PowerShell (.ps1)",
                data=ps_script.encode("utf-8-sig"),
                file_name="rename_pdf_lokal.ps1",
                mime="text/plain"
            )

        with st.expander("Lihat Isi Script PowerShell"):
            st.code(ps_script, language="powershell")
