import io
import re
import pdfplumber
import pandas as pd
import streamlit as st

MAX_PESERTA = 8


def normalize_whitespace(text):
    """Menggabungkan seluruh baris dan spasi berlebih menjadi satu spasi tunggal."""
    return re.sub(r"\s+", " ", text).strip()


def extract_nama_peserta_st(full_text_clean):
    """
    Mengekstrak daftar nama peserta ST secara fleksibel tanpa bergantung pada
    panjang paragraf pendahuluan atau nomor baris.
    """
    nama_list = []

    # Ambil blok mulai dari 'dengan ini kami menugasi' atau kemunculan 'nama/NIP' pertama
    # hingga penanda 'untuk melaksanakan tugas' atau 'hari/tanggal'
    blok_peserta_match = re.search(
        r"(?:dengan ini kami menugasi\s*:?|(?=\d+\.\s*nama\s*/\s*NIP))(.*?)(?=untuk melaksanakan tugas|hari\s*[/:\s]*tanggal|$)",
        full_text_clean,
        re.IGNORECASE,
    )

    area_pencarian = blok_peserta_match.group(1) if blok_peserta_match else full_text_clean

    # Tangkap teks setelah 'nama/NIP :' sampai sebelum '/' (pemisah NIP) atau 'pangkat/golongan'
    pattern = re.compile(
        r"nama\s*/\s*NIP\s*:\s*(.*?)(?=\s*/|\s*pangkat\s*/\s*golongan|$)",
        re.IGNORECASE,
    )

    for match in pattern.finditer(area_pencarian):
        nama_bersih = match.group(1).strip()
        # Hapus karakter sisa yang tidak perlu di ujung nama
        nama_bersih = re.sub(r"[:\-]+$", "", nama_bersih).strip()
        if nama_bersih:
            nama_list.append(nama_bersih)

    return nama_list


def extract_surat_tugas_data(pdf_file):
    pages_text = []
    try:
        with pdfplumber.open(pdf_file) as pdf:
            for page in pdf.pages:
                extracted = page.extract_text(layout=False)
                if extracted:
                    pages_text.append(extracted)
    except Exception as e:
        st.error(f"Gagal membaca file {pdf_file.name}: {e}")
        return None

    # Gabungkan seluruh halaman (Hal 1, Hal 2, dst.)
    raw_full_text = "\n".join(pages_text)
    # Teks satu baris panjang (kebal terhadap panjang paragraf & ganti halaman)
    clean_flat_text = normalize_whitespace(raw_full_text)

    # -------------------------------------------------------------
    # 1. NOMOR SURAT TUGAS
    # -------------------------------------------------------------
    nomor_st = "-"
    st_match = re.search(
        r"SURAT\s+TUGAS\s+NOMOR\s+([A-Z0-9\.\-\/]+)",
        clean_flat_text,
        re.IGNORECASE,
    )
    if not st_match:
        st_match = re.search(
            r"\bNOMOR\s*[:\.-]?\s*(ST[-/][A-Z0-9\.\/-]+)",
            clean_flat_text,
            re.IGNORECASE,
        )

    if st_match:
        nomor_st = st_match.group(1).strip()

    # -------------------------------------------------------------
    # 2. NAMA PESERTA & JUMLAH ORANG / PERSONEL
    # -------------------------------------------------------------
    daftar_nama_peserta = extract_nama_peserta_st(clean_flat_text)

    if daftar_nama_peserta:
        jumlah_orang = len(daftar_nama_peserta)
    else:
        nama_nip_matches = re.findall(r"nama\s*/\s*NIP", clean_flat_text, re.IGNORECASE)
        jumlah_orang = len(nama_nip_matches) if nama_nip_matches else "-"

    # -------------------------------------------------------------
    # 3. HARI & TANGGAL PELAKSANAAN
    # -------------------------------------------------------------
    hari_tgl_match = re.search(
        r"hari\s*[/:\s]*tanggal\s*:\s*(.*?)(?=\s*waktu\s*:|\s*tempat\s*:|\s*agenda\s*:|$)",
        clean_flat_text,
        re.IGNORECASE,
    )

    hari = "-"
    tanggal = "-"

    if hari_tgl_match:
        full_hari_tgl = hari_tgl_match.group(1).strip()
        parts = re.split(r"[,/]", full_hari_tgl, maxsplit=1)
        if len(parts) == 2:
            hari = parts[0].strip()
            tanggal = parts[1].strip()
        else:
            tanggal = full_hari_tgl

    # -------------------------------------------------------------
    # 4. WAKTU
    # -------------------------------------------------------------
    waktu_match = re.search(
        r"waktu\s*:\s*(.*?)(?=\s*tempat\s*:|\s*agenda\s*:|\s*Surat Tugas ini|$)",
        clean_flat_text,
        re.IGNORECASE,
    )
    waktu = waktu_match.group(1).strip() if waktu_match else "-"

    # -------------------------------------------------------------
    # 5. TEMPAT
    # -------------------------------------------------------------
    tempat_match = re.search(
        r"tempat\s*:\s*(.*?)(?=\s*agenda\s*:|\s*Surat Tugas ini|$)",
        clean_flat_text,
        re.IGNORECASE,
    )
    if tempat_match:
        tempat = tempat_match.group(1).strip()
        tempat = re.sub(r"\s*(\d+\.)\s*", r" \1 ", tempat).strip()
        tempat = re.sub(r"\s+", " ", tempat)
    else:
        tempat = "-"

    # -------------------------------------------------------------
    # 6. AGENDA
    # -------------------------------------------------------------
    # Berhenti tepat saat bertemu kalimat penutup 'Surat Tugas ini' atau 'Demikian'
    agenda_match = re.search(
        r"agenda\s*:\s*(.*?)(?=\s*Surat Tugas ini|\s*Demikian|\s*Biaya|\s*Segala biaya|$)",
        clean_flat_text,
        re.IGNORECASE,
    )
    if agenda_match:
        agenda = agenda_match.group(1).strip()
        agenda = re.sub(r"\s*(\d+\.)\s*", r" \1 ", agenda).strip()
        agenda = re.sub(r"\s+", " ", agenda)
    else:
        agenda = "-"

    # -------------------------------------------------------------
    # 7. TANGGAL PENETAPAN SURAT (Cari di seluruh halaman, ambil yang terakhir)
    # -------------------------------------------------------------
    tanggal_surat_list = re.findall(
        r"([A-Za-z]+,\s*\d{1,2}\s+[A-Za-z]+\s+\d{4})",
        clean_flat_text,
    )
    tanggal_surat = tanggal_surat_list[-1] if tanggal_surat_list else "-"

    # -------------------------------------------------------------
    # 8. VALIDASI PEMBEBANAN DIPA (Lintas Halaman / Hal 1 - Terakhir)
    # -------------------------------------------------------------
    # Fleksibel terhadap variasi spasi, tanda hubung (BA-015 / BA 015 / BA.015), dan pindah halaman
    dipa_pattern = re.compile(
        r"(?:bebankan|pembebanan).*?dipa.*?ba[\s\.\-]*015.*?kpp\s+pratama\s+jakarta\s+duren\s+sawit",
        re.IGNORECASE,
    )

    if dipa_pattern.search(clean_flat_text):
        status_dipa = "Ada (DIPA BA 015 KPP Pratama Jakarta Duren Sawit)"
    else:
        status_dipa = "Tidak Ada"

    result = {
        "Nama File": pdf_file.name,
        "Nomor ST": nomor_st,
        "Hari": hari,
        "Tanggal Pelaksanaan": tanggal,
        "Waktu": waktu,
        "Tempat": tempat,
        "Agenda": agenda,
        "Tanggal Surat": tanggal_surat,
        "Jumlah Orang": jumlah_orang,
        "Pembebanan DIPA": status_dipa,
    }

    # -------------------------------------------------------------
    # 9. TAMBAHKAN KOLOM NAMA PESERTA 1 s.d. MAX_PESERTA DI AKHIR
    # -------------------------------------------------------------
    total_slot = max(MAX_PESERTA, len(daftar_nama_peserta))
    for idx in range(1, total_slot + 1):
        result[f"Peserta {idx} - Nama"] = (
            daftar_nama_peserta[idx - 1]
            if idx <= len(daftar_nama_peserta)
            else "-"
        )

    return result


# ================= INTERFACE STREAMLIT =================
st.set_page_config(page_title="Ekstraktor Data Surat Tugas", layout="wide")

st.title("📄 Ekstraktor Data Surat Tugas (Batch PDF Processing)")
st.write(
    "Unggah beberapa file Surat Tugas (PDF) untuk mengekstrak data utama beserta nama peserta secara otomatis ke dalam format tabel/Excel."
)

uploaded_files = st.file_uploader(
    "Pilih file PDF Surat Tugas (bisa pilih banyak sekaligus):",
    type=["pdf"],
    accept_multiple_files=True,
)

if uploaded_files:
    data_list = []

    with st.spinner("Sedang memproses file PDF..."):
        for pdf_file in uploaded_files:
            res = extract_surat_tugas_data(pdf_file)
            if res:
                data_list.append(res)

    if data_list:
        df = pd.DataFrame(data_list).fillna("-")

        st.subheader(f"Hasil Ekstraksi ({len(data_list)} File)")
        st.dataframe(df, use_container_width=True)

        # Export ke Excel
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Data Surat Tugas")

        st.download_button(
            label="📥 Download Data Excel",
            data=buffer.getvalue(),
            file_name="rekap_surat_tugas.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
