import io
import streamlit as st
from PIL import Image
from pypdf import PdfReader, PdfWriter
from streamlit_sortables import sort_items

st.set_page_config(page_title="PDF & Image Merger", page_icon="📄", layout="centered")

# Inisialisasi session state untuk menyimpan password file
if "pdf_passwords" not in st.session_state:
    st.session_state.pdf_passwords = {}

def convert_image_to_pdf(image_file) -> io.BytesIO:
    """Mengonversi file gambar menjadi stream PDF di memori."""
    image_file.seek(0)
    img = Image.open(image_file)
    if img.mode in ("RGBA", "P", "LA"):
        img = img.convert("RGB")
    pdf_bytes = io.BytesIO()
    img.save(pdf_bytes, format="PDF", resolution=100.0)
    pdf_bytes.seek(0)
    return pdf_bytes

def get_encrypted_files(file_list):
    """Mengecek file PDF mana saja yang terkunci dan belum memiliki password valid."""
    locked_files = []
    for f in file_list:
        if f.name.lower().endswith(".pdf"):
            f.seek(0)
            reader = PdfReader(f)
            if reader.is_encrypted:
                saved_pwd = st.session_state.pdf_passwords.get(f.name)
                if not saved_pwd or reader.decrypt(saved_pwd) == 0:
                    locked_files.append(f.name)
    return locked_files

@st.dialog("🔒 Dokumen Terkunci Password")
def prompt_passwords_dialog(locked_filenames):
    """Pop-up dialog untuk meminta password dari file PDF yang terenkripsi."""
    st.write("Beberapa dokumen PDF dilindungi password. Masukkan password untuk melanjutkan proses penggabungan:")
    
    with st.form("password_form"):
        inputs = {}
        for fname in locked_filenames:
            inputs[fname] = st.text_input(
                f"Password untuk **{fname}**", 
                type="password", 
                key=f"pwd_input_{fname}"
            )
            
        submitted = st.form_submit_button("Simpan & Lanjutkan", type="primary")
        if submitted:
            for fname, pwd in inputs.items():
                if pwd:
                    st.session_state.pdf_passwords[fname] = pwd
            st.session_state.trigger_merge = True
            st.rerun()

# --- UI UTAMA ---
st.title("📄 PDF & Image Merger Multi-File")
st.write("Unggah file PDF atau gambar, **geser (drag)** untuk mengatur urutannya, lalu gabungkan.")

# 1. File Uploader
uploaded_files = st.file_uploader(
    "Pilih atau drag-and-drop file PDF / Gambar di sini",
    type=["pdf", "jpg", "jpeg", "png", "webp", "bmp"],
    accept_multiple_files=True
)

if uploaded_files:
    st.write(f"**Total file diunggah:** {len(uploaded_files)}")
    st.subheader("Atur Urutan File (Geser Atas / Bawah):")
    
    # Buat mapping dari label tampilan ke objek file asli
    # Menyertakan indeks awal mencegah error jika ada 2 file dengan nama persis sama
    label_to_file = {}
    sortable_labels = []
    
    for idx, f in enumerate(uploaded_files):
        ext = f.name.split(".")[-1].upper()
        badge = "📄" if ext == "PDF" else "🖼️"
        label = f"{badge} {f.name}"
        
        # Antisipasi jika ada nama file duplikat
        if label in label_to_file:
            label = f"{badge} {f.name} ({idx + 1})"
            
        label_to_file[label] = f
        sortable_labels.append(label)
    
    # Komponen Drag-and-Drop Vertikal
    sorted_labels = sort_items(sortable_labels, direction="vertical")
    
    # Susun ulang daftar objek file berdasarkan hasil drag user
    final_file_list = [label_to_file[lbl] for lbl in sorted_labels]
    
    st.divider()
    
    output_filename = st.text_input("Nama file hasil penggabungan:", value="merged_document.pdf")
    if not output_filename.lower().endswith(".pdf"):
        output_filename += ".pdf"
        
    merge_clicked = st.button("🚀 Gabungkan File", type="primary")
    auto_trigger = st.session_state.pop("trigger_merge", False)

    if merge_clicked or auto_trigger:
        locked_files = get_encrypted_files(final_file_list)
        
        if locked_files:
            if auto_trigger:
                st.error("⚠️ Password yang dimasukkan salah atau masih kosong untuk beberapa file.")
            prompt_passwords_dialog(locked_files)
        else:
            try:
                with st.spinner("Mengonversi dan menggabungkan file..."):
                    merger = PdfWriter()
                    
                    for file_item in final_file_list:
                        file_item.seek(0)
                        
                        if file_item.name.lower().endswith(".pdf"):
                            reader = PdfReader(file_item)
                            if reader.is_encrypted:
                                pwd = st.session_state.pdf_passwords.get(file_item.name, "")
                                reader.decrypt(pwd)
                            merger.append(reader)
                        else:
                            converted_pdf = convert_image_to_pdf(file_item)
                            merger.append(converted_pdf)
                        
                    output_pdf = io.BytesIO()
                    merger.write(output_pdf)
                    merger.close()
                    output_pdf.seek(0)
                
                st.success("✅ Semua file berhasil digabungkan!")
                
                st.download_button(
                    label="📥 Download PDF Hasil Penggabungan",
                    data=output_pdf,
                    file_name=output_filename,
                    mime="application/pdf"
                )
            except Exception as e:
                st.error(f"Terjadi kesalahan saat menggabungkan file: {e}")
