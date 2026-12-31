import io
import zipfile
import tempfile
import streamlit as st
from pypdf import PdfReader, PdfWriter

st.set_page_config(page_title="Batch PDF Rotator", page_icon="🔄", layout="centered")

st.title("🔄 Auto Rotate Banyak File PDF")
st.write("Versi stabil: melewati file yang rusak/terkunci secara otomatis tanpa menghentikan proses.")

uploaded_files = st.file_uploader(
    "Pilih file PDF (bisa lebih dari satu)",
    type=["pdf"],
    accept_multiple_files=True
)

col1, col2 = st.columns(2)
with col1:
    arah_rotasi = st.selectbox(
        "Arah Rotasi",
        options=[
            "Putar Kanan (90° searah jarum jam)",
            "Putar Kiri (90° berlawanan jarum jam)",
            "Putar Balik (180°)"
        ]
    )

with col2:
    halaman_target = st.selectbox(
        "Terapkan pada halaman",
        options=["Semua halaman", "Hanya halaman ganjil", "Hanya halaman genap"]
    )

if "Kanan" in arah_rotasi:
    angle = 90
elif "Kiri" in arah_rotasi:
    angle = -90
else:
    angle = 180

if uploaded_files:
    st.info(f"**{len(uploaded_files)} file PDF** siap diproses.")

    if st.button("🚀 Proses & Buat ZIP", type="primary"):
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        berhasil = []
        gagal = []

        # Simpan ZIP ke file sementara agar hemat RAM
        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp_zip:
            zip_path = tmp_zip.name

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zip_file:
            total_files = len(uploaded_files)

            for idx, uploaded_file in enumerate(uploaded_files):
                status_text.text(f"Memproses: {uploaded_file.name} ({idx + 1}/{total_files})")
                
                try:
                    # Reset pointer file sebelum dibaca
                    uploaded_file.seek(0)
                    reader = PdfReader(uploaded_file, strict=False)

                    # Cek apakah PDF dienkripsi
                    if reader.is_encrypted:
                        # Coba dekripsi dengan password kosong (beberapa PDF hanya terkunci izin cetak/edit)
                        if reader.decrypt("") == 0:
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

                    pdf_output = io.BytesIO()
                    writer.write(pdf_output)
                    pdf_output.seek(0)

                    output_name = f"rotated_{uploaded_file.name}"
                    zip_file.writestr(output_name, pdf_output.read())
                    berhasil.append(uploaded_file.name)

                    # Bersihkan memori segera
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
                mime="application/zip"
            )
