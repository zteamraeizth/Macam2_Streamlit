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

st.set_page_config(page_title="Auto Rotate & Rename PDF", page_icon="📄", layout="wide")

# Inisialisasi key dinamis untuk tombol Clear
if "uploader_key" not in st.session_state:
    st.session_state["uploader_key"] = 0

def clear_all():
    st.session_state["uploader_key"] += 1

# ==============================================================================
# FUNGSI BANTUAN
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

def cocok_perihal_permohonan(text: str) -> bool:
    """Cek apakah teks halaman mengandung frasa 'Permohonan Pengurangan atau Penghapusan Sanksi Administratif'."""
    pola = r"permohonan\s+pengurangan\s+(?:atau\s+)?penghapusan\s+sanksi\s+administratif"
    return bool(re.search(pola, text, re.IGNORECASE))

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

    # 2. Cari Nomor STP (Prioritas: format ber-garis miring '/' 5 atau 6 segmen)
    # Contoh: 00182/107/20/005/20 atau 00270/101/25/005/CT/26
    pola_segmen_stp = r"[A-Za-z0-9]{2,6}\s*/\s*[A-Za-z0-9]{2,4}\s*/\s*[A-Za-z0-9]{2}\s*/\s*[A-Za-z0-9]{2,4}(?:\s*/\s*[A-Za-z0-9]{1,4}){1,2}"

    # Prioritas 1: setelah label "Nomor" atau "No" yang diikuti format '/'
    match_nomor = re.search(
        rf"No(?:mor)?\s*[:;.\-=]?\s*({pola_segmen_stp})",
        text,
        re.IGNORECASE
    )
    if match_nomor:
        nomor_stp = re.sub(r"[^A-Za-z0-9]", "", match_nomor.group(1)).upper()
    else:
        # Prioritas 2: cari langsung pola 5 atau 6 segmen '/' di mana saja pada halaman
        match_fallback = re.search(rf"\b({pola_segmen_stp})\b", text, re.IGNORECASE)
        if match_fallback:
            nomor_stp = re.sub(r"[^A-Za-z0-9]", "", match_fallback.group(1)).upper()

    return nama_wp, nomor_stp

def rotate_pdf_bytes(pdf_bytes: bytes, angle: int, halaman_target: str) -> bytes:
    """Merotasi file PDF sesuai sudut dan halaman target."""
    if angle == 0:
        return pdf_bytes

    reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
    if reader.is_encrypted and reader.decrypt("") == 0:
        raise ValueError("PDF terkunci password.")

    writer = PdfWriter()
    for page_num, page in enumerate(reader.pages, start=1):
        if halaman_target == "Semua halaman":
            page.rotate(angle)
        elif halaman_target == "Hanya halaman ganjil" and page_num % 2 != 0:
            page.rotate(angle)
        elif halaman_target == "Hanya halaman genap" and page_num % 2 == 0:
            page.rotate(angle)
        writer.add_page(page)

    output = io.BytesIO()
    writer.write(output)
    output.seek(0)
    return output.read()

def baca_teks_halaman(page):
    """Membaca teks asli atau OCR (dengan auto-orientasi OSD dan rotasi 180/90/270)."""
    text = page.get_text("text")
    if len(text.strip()) >= 50:
        nama_wp, nomor_stp = parse_data(text)
        if cocok_perihal_permohonan(text) or nama_wp or nomor_stp:
            return text, nama_wp, nomor_stp, "Teks Asli"

    pix = page.get_pixmap(dpi=300)
    base_img = proses_gambar_ocr(Image.open(io.BytesIO(pix.tobytes("png"))))

    img_osd = putar_otomatis_osd(base_img)
    text_terbaik = pytesseract.image_to_string(img_osd, config="--psm 3")
    nama_terbaik, nomor_terbaik = parse_data(text_terbaik)
    sudut_terbaik = "OSD Auto"

    if cocok_perihal_permohonan(text_terbaik) and nama_terbaik and nomor_terbaik:
        return text_terbaik, nama_terbaik, nomor_terbaik, sudut_terbaik

    for sudut in [180, 90, 270]:
        img_rot = base_img.rotate(sudut, expand=True)
        txt = pytesseract.image_to_string(img_rot, config="--psm 3")
        nama, nomor = parse_data(txt)

        if cocok_perihal_permohonan(txt) and nama and nomor:
            return txt, nama, nomor, f"Auto-OCR {sudut}°"

        skor_baru = (2 if cocok_perihal_permohonan(txt) else 0) + (1 if nama else 0) + (1 if nomor else 0)
        skor_lama = (2 if cocok_perihal_permohonan(text_terbaik) else 0) + (1 if nama_terbaik else 0) + (1 if nomor_terbaik else 0)

        if skor_baru > skor_lama:
            text_terbaik, nama_terbaik, nomor_terbaik, sudut_terbaik = txt, nama, nomor, f"Auto-OCR {sudut}°"

    return text_terbaik, nama_terbaik, nomor_terbaik, sudut_terbaik

def ekstrak_dan_parse_semua_halaman(pdf_bytes: bytes):
    """
    Memindai semua halaman PDF untuk mencari halaman dengan perihal
    'Permohonan Pengurangan atau Penghapusan Sanksi Administratif'.
    Jika tidak ketemu, akan menggunakan hasil parsing terbaik dari halaman lain.
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    total_halaman = len(doc)

    kandidat_terbaik = ("", "", "", "Gagal Parse")
    skor_terbaik = -1

    for i in range(total_halaman):
        page = doc.load_page(i)
        txt, nama, nomor, metode = baca_teks_halaman(page)
        ketemu_perihal = cocok_perihal_permohonan(txt)
        label_metode = f"Hal {i + 1} ({metode})"

        if ketemu_perihal and nama and nomor:
            doc.close()
            return txt, nama, nomor, f"{label_metode} [Perihal Cocok]"

        skor = (10 if ketemu_perihal else 0) + (2 if nama else 0) + (2 if nomor else 0)
        if skor > skor_terbaik:
            skor_terbaik = skor
            tag_perihal = " [Perihal Cocok]" if ketemu_perihal else ""
            kandidat_terbaik = (txt, nama, nomor, f"{label_metode}{tag_perihal}")

    doc.close()
    return kandidat_terbaik

def escape_ps(teks: str) -> str:
    return teks.replace("'", "''")

# ==============================================================================
# UI UTAMA (1 HALAMAN - 2 PROSES SEKALIGUS)
# ==============================================================================
col_title, col_clear = st.columns([4, 1])
with col_title:
    st.title("📄 Auto Rotate & Rename PDF (OCR)")
with col_clear:
    st.write("")
    st.button("🗑️ Clear / Reset", on_click=clear_all, use_container_width=True)

st.write(
    "Upload banyak file PDF. Dalam **satu kali klik**, setiap file akan **di-rotate** terlebih dahulu "
    "(jika dipilih), lalu **dipindai seluruh halamannya** untuk mencari surat dengan perihal "
    "*Permohonan Pengurangan atau Penghapusan Sanksi Administratif* dan di-rename menjadi "
    "`NAMA WAJIB PAJAK NOMORSTP.pdf`."
)

# Pengaturan Rotate
col1, col2 = st.columns(2)
with col1:
    arah_rotasi = st.selectbox(
        "Arah Rotasi PDF",
        options=[
            "Tidak Rotate (0°)",
            "Putar Kanan (90° searah jarum jam)",
            "Putar Kiri (90° berlawanan jarum jam)",
            "Putar Balik (180°)"
        ]
    )
with col2:
    halaman_target = st.selectbox(
        "Terapkan Rotasi pada Halaman",
        options=["Semua halaman", "Hanya halaman ganjil", "Hanya halaman genap"]
    )

if "Tidak Rotate" in arah_rotasi:
    angle = 0
elif "Kanan" in arah_rotasi:
    angle = 90
elif "Kiri" in arah_rotasi:
    angle = -90
else:
    angle = 180

# Upload File
uploaded_files = st.file_uploader(
    "Pilih file PDF (bisa banyak file sekaligus)",
    type=["pdf"],
    accept_multiple_files=True,
    key=f"uploader_{st.session_state['uploader_key']}"
)

if uploaded_files:
    st.info(f"**{len(uploaded_files)} file PDF** siap diproses (Rotasi: **{arah_rotasi}**).")

    if st.button("🚀 Proses Rotate & Rename", type="primary"):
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

                    # PROSES 1: ROTATE PDF (jika angle != 0)
                    processed_bytes = rotate_pdf_bytes(pdf_bytes, angle, halaman_target)

                    # PROSES 2: SCAN SEMUA HALAMAN, OCR & RENAME
                    raw_text, nama_wp, nomor_stp, metode = ekstrak_dan_parse_semua_halaman(processed_bytes)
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

                    # Masukkan PDF yang sudah di-rotate & di-rename ke ZIP
                    zip_file.writestr(new_name, processed_bytes)

                    # Tambahkan perintah rename ke script PowerShell
                    if orig_name != new_name:
                        ps_lines.append(
                            f"if (Test-Path -LiteralPath '{escape_ps(orig_name)}') {{ "
                            f"Rename-Item -LiteralPath '{escape_ps(orig_name)}' -NewName '{escape_ps(new_name)}' "
                            f"}} else {{ Write-Warning 'File tidak ditemukan: {escape_ps(orig_name)}' }}"
                        )

                    hasil_tabel.append({
                        "Nama Asli": orig_name,
                        "Rotasi": arah_rotasi,
                        "Nama Wajib Pajak": nama_wp,
                        "Nomor STP": nomor_stp,
                        "Nama Baru": new_name,
                        "Metode & Halaman": metode,
                        "Status": status
                    })

                    del pdf_bytes, processed_bytes

                except Exception as e:
                    hasil_tabel.append({
                        "Nama Asli": orig_name,
                        "Rotasi": arah_rotasi,
                        "Nama Wajib Pajak": "",
                        "Nomor STP": "",
                        "Nama Baru": orig_name,
                        "Metode & Halaman": "-",
                        "Status": f"Error: {e}"
                    })

                progress_bar.progress((idx + 1) / total)

        status_text.success(f"Selesai memproses {total} file!")

        st.subheader("📊 Preview Hasil Proses")
        st.dataframe(hasil_tabel, use_container_width=True)

        with open(zip_path, "rb") as f:
            zip_bytes = f.read()

        ps_script = "\n".join(ps_lines)

        st.subheader("⬇️ Output Hasil")
        st.download_button(
            label="📦 Download Semua PDF (ZIP Sudah Di-rotate & Di-rename)",
            data=zip_bytes,
            file_name="pdf_rotated_renamed.zip",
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
