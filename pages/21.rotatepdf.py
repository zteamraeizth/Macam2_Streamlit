import io
import zipfile
import streamlit as st
from pypdf import PdfReader, PdfWriter

st.set_page_config(page_title="Batch PDF Rotator", page_icon="🔄", layout="centered")

st.title("🔄 Auto Rotate Banyak File PDF")
st.write("Upload beberapa file PDF sekaligus, pilih arah rotasi, lalu unduh hasilnya dalam satu file ZIP.")

# 1. Upload banyak file PDF
uploaded_files = st.file_uploader(
    "Pilih file PDF (bisa lebih dari satu)",
    type=["pdf"],
    accept_multiple_files=True
)

# 2. Pilihan rotasi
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

# Konversi pilihan ke sudut rotasi pypdf (positif = searah jarum jam)
if "Kanan" in arah_rotasi:
    angle = 90
elif "Kiri" in arah_rotasi:
    angle = -90
else:
    angle = 180

# 3. Tombol Proses
if uploaded_files:
    st.info(f"**{len(uploaded_files)} file PDF** siap diproses.")
    
    if st.button("🚀 Proses & Buat ZIP", type="primary"):
        zip_buffer = io.BytesIO()
        progress_bar = st.progress(0)
        status_text = st.empty()

        try:
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
                total_files = len(uploaded_files)

                for idx, uploaded_file in enumerate(uploaded_files):
                    status_text.text(f"Memproses: {uploaded_file.name} ({idx + 1}/{total_files})")
                    
                    # Baca PDF
                    reader = PdfReader(uploaded_file)
                    writer = PdfWriter()

                    # Rotasi halaman sesuai pilihan
                    for page_num, page in enumerate(reader.pages, start=1):
                        if halaman_target == "Semua halaman":
                            page.rotate(angle)
                        elif halaman_target == "Hanya halaman ganjil" and page_num % 2 != 0:
                            page.rotate(angle)
                        elif halaman_target == "Hanya halaman genap" and page_num % 2 == 0:
                            page.rotate(angle)
                        
                        writer.add_page(page)

                    # Simpan hasil PDF ke memori
                    pdf_output = io.BytesIO()
                    writer.write(pdf_output)
                    pdf_output.seek(0)

                    # Masukkan ke dalam ZIP dengan nama asli (atau tambahkan prefix)
                    output_name = f"rotated_{uploaded_file.name}"
                    zip_file.writestr(output_name, pdf_output.read())

                    # Update progress bar
                    progress_bar.progress((idx + 1) / total_files)

            zip_buffer.seek(0)
            status_text.success("✅ Semua file berhasil diproses!")

            # 4. Tombol Download
            st.download_button(
                label="⬇️ Download Semua PDF (ZIP)",
                data=zip_buffer,
                file_name="hasil_rotate_pdf.zip",
                mime="application/zip"
            )

        except Exception as e:
            st.error(f"Terjadi kesalahan saat memproses file: {e}")
