import io
import os
import re
import zipfile
import tempfile
import streamlit as st
import fitz  # PyMuPDF
import pytesseract
from PIL import Image, ImageEnhance
from pypdf import PdfReader, PdfWriter

st.set_page_config(page_title="PDF Tools: Rename & Rotate", page_icon="📄", layout="wide")

st.title("📄 PDF Tools: Auto Rename (OCR) & Batch Rotate")

# Inisialisasi key dinamis untuk reset file_uploader
if "rename_uploader_key" not in st.session_state:
    st.session_state["rename_uploader_key"] = 0
if "rotate_uploader_key" not in st.session_state:
    st.session_state["rotate_uploader_key"] = 0

def clear_rename():
    st.session_state["rename_uploader_key"] += 1

def clear_rotate():
    st.session_state["rotate_uploader_key"] += 1

tab_rename, tab_rotate = st.tabs(["📝 Auto Rename (OCR)", "🔄 Batch Rotate PDF"])

# ==============================================================================
# FUNGSI BANTUAN TAB RENAME
# ==============================================================================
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
        kandidat = re.sub(r"^[^A-Za-z0-9]+", "", match_nama.group(1)).strip()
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
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc.load_page(0)
    text = page.get_text("text")

    if len(text.strip()) >= 50:
        nama_wp, nomor_stp = parse_data(text)
        if nama_wp or nomor_stp:
            doc.close()
            return text, nama_wp, nomor_stp, "Teks Asli"

    pix = page.get_pixmap(dpi=300)
    doc.close()

    base_img = proses_gambar_ocr(Image.open(io.BytesIO(pix.tobytes("png"))))

    img_osd = putar_otomatis_osd(base_img)
    text_terbaik = pytesseract.image_to_string(img_osd, config="--psm 3")
    nama_terbaik, nomor_terbaik = parse_data(text_terbaik)
    sudut_terbaik = "OSD Auto"

    if nama_terbaik and nomor_terbaik:
        return text_terbaik, nama_terbaik, nomor_terbaik, sudut_terbaik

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

# ==============================================================================
# TAB 1: AUTO RENAME PDF (OCR)
# ==============================================================================
with tab_rename:
    col_title1, col_clear1 = st.columns([4, 1])
    with col_title1:
        st.subheader("Auto Rename PDF - Wajib Pajak & Nomor STP")
    with col_clear1:
        st.button("🗑️ Clear Rename", on_click=clear_rename, use_container_width=True, key="btn_clear_rename")

    st.write(
        "Upload banyak file PDF. Program akan otomatis mendeteksi orientasi halaman pertama, "
        "mengambil **Nama Wajib Pajak** dan **Nomor STP** (tanpa `/`), lalu menghasilkan "
        "**ZIP PDF yang sudah di-rename** dan **script PowerShell siap copy-paste**."
    )

    uploaded_rename = st.file_uploader(
        "Pilih file PDF untuk di-rename",
        type=["pdf"],
        accept_multiple_files=True,
        key=f"uploader_rename_{st.session_state['rename_uploader_key']}"
    )

    if uploaded_rename:
        st.info(f"**{len(uploaded_rename)} file PDF** siap diproses.")

        if st.button("🚀 Ekstrak & Siapkan Hasil Rename", type="primary", key="btn_rename"):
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
                total = len(uploaded_rename)

                for idx, uploaded_file in enumerate(uploaded_rename):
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
                type="primary",
                key="dl_rename_zip"
            )

            st.subheader("💻 Script PowerShell (Klik ikon Copy di pojok kanan atas)")
            st.code(ps_script, language="powershell")

            with st.expander("🔍 Debug: Lihat Teks Mentah Hasil OCR"):
                for fname, metode, txt in debug_ocr:
                    st.markdown(f"**{fname}** — *{metode}*")
                    st.text(txt if txt.strip() else "(Kosong - tidak ada teks terbaca)")
                    st.divider()

# ==============================================================================
# TAB 2: BATCH ROTATE PDF
# ==============================================================================
with tab_rotate:
    col_title2, col_clear2 = st.columns([4, 1])
    with col_title2:
        st.subheader("Auto Rotate Banyak File PDF")
    with col_clear2:
        st.button("🗑️ Clear Rotate", on_click=clear_rotate, use_container_width=True, key="btn_clear_rotate")

    st.write("Versi stabil: melewati file yang rusak/terkunci secara otomatis tanpa menghentikan proses.")

    uploaded_rotate = st.file_uploader(
        "Pilih file PDF untuk di-rotate",
        type=["pdf"],
        accept_multiple_files=True,
        key=f"uploader_rotate_{st.session_state['rotate_uploader_key']}"
    )

    col1, col2 = st.columns(2)
    with col1:
        arah_rotasi = st.selectbox(
            "Arah Rotasi",
            options=[
                "Tidak Rotate (0°)",
                "Putar Kanan (90° searah jarum jam)",
                "Putar Kiri (90° berlawanan jarum jam)",
                "Putar Balik (180°)"
            ],
            key="arah_rotasi"
        )

    with col2:
        halaman_target = st.selectbox(
            "Terapkan pada halaman",
            options=["Semua halaman", "Hanya halaman ganjil", "Hanya halaman genap"],
            key="halaman_target"
        )

    if "Tidak Rotate" in arah_rotasi:
        angle = 0
    elif "Kanan" in arah_rotasi:
        angle = 90
    elif "Kiri" in arah_rotasi:
        angle = -90
    else:
        angle = 180

    if uploaded_rotate:
        st.info(f"**{len(uploaded_rotate)} file PDF** siap diproses.")

        if st.button("🔄 Proses Rotate & Buat ZIP", type="primary", key="btn_rotate"):
            progress_bar = st.progress(0)
            status_text = st.empty()

            berhasil = []
            gagal = []

            with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp_zip:
                zip_path = tmp_zip.name

            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zip_file:
                total_files = len(uploaded_rotate)

                for idx, uploaded_file in enumerate(uploaded_rotate):
                    status_text.text(f"Memproses: {uploaded_file.name} ({idx + 1}/{total_files})")

                    try:
                        uploaded_file.seek(0)
                        reader = PdfReader(uploaded_file, strict=False)

                        if reader.is_encrypted and reader.decrypt("") == 0:
                            raise ValueError("PDF terkunci password.")

                        writer = PdfWriter()
                        for page_num, page in enumerate(reader.pages, start=1):
                            if angle != 0:
                                if halaman_target == "Semua halaman":
                                    page.rotate(angle)
                                elif halaman_target == "Hanya halaman ganjil" and page_num % 2 != 0:
                                    page.rotate(angle)
                                elif halaman_target == "Hanya halaman genap" and page_num % 2 == 0:
                                    page.rotate(angle)
                            writer.add_page(page)

                        pdf_output = io.BytesIO()
                        writer.write(pdf_output)
                        pdf_output.seek(0)

                        prefix = "rotated_" if angle != 0 else ""
                        output_name = f"{prefix}{uploaded_file.name}"
                        zip_file.writestr(output_name, pdf_output.read())
                        berhasil.append(uploaded_file.name)

                        del reader, writer, pdf_output

                    except Exception as e:
                        gagal.append(f"{uploaded_file.name} -> Alasan: {e}")

                    progress_bar.progress((idx + 1) / total_files)

            status_text.success(f"Selesai! Berhasil: {len(berhasil)} file | Gagal: {len(gagal)} file.")

            if gagal:
                with st.expander(f"⚠️ Lihat {len(gagal)} file yang gagal diproses"):
                    for item in gagal:
                        st.write(f"- {item}")

            if berhasil:
                with open(zip_path, "rb") as f:
                    zip_bytes = f.read()

                st.download_button(
                    label=f"⬇️ Download {len(berhasil)} PDF (ZIP)",
                    data=zip_bytes,
                    file_name="hasil_rotate_pdf.zip",
                    mime="application/zip",
                    type="primary",
                    key="dl_rotate_zip"
                )
