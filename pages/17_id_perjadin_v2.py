import io
import re
import pandas as pd
import streamlit as st


def parse_multi_data_kegiatan(raw_text):
    """Marse teks log kegiatan multi-row secara presisi."""
    lines = [
        line.strip() for line in raw_text.strip().split("\n") if line.strip()
    ]
    records = []

    # Cari semua baris yang memuat "ID Kegiatan :"
    id_indices = [
        idx
        for idx, line in enumerate(lines)
        if re.search(r"ID\s*Kegiatan\s*:", line, re.IGNORECASE)
    ]

    for idx, i in enumerate(id_indices):
        # 1. Extract ID Kegiatan
        id_kegiatan = lines[i].split(":")[-1].strip()

        # Rentang baris SEBELUM ID Kegiatan saat ini (dari setelah ID Kegiatan sebelumnya)
        start_idx = id_indices[idx - 1] + 1 if idx > 0 else 0
        block_lines = lines[start_idx:i]
        block_text = " ".join(block_lines)

        # 2. Tanggal (Mencari format tanggal Indonesia, contoh "7 Oktober 2026")
        tanggal_str = "-"
        match_tgl = re.search(
            r"(\d{1,2}\s+(?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember)\s+\d{4})",
            block_text,
            re.IGNORECASE,
        )
        if match_tgl:
            tanggal_str = match_tgl.group(1).strip()

        # 3. Nomor Surat Tugas (ST) & Indeks Barisnya
        nomor_st = "-"
        no_st_num = "-"
        st_line_idx = None

        for b_idx, line in enumerate(block_lines):
            match_st = re.search(
                r"ST-\d+/[A-Z0-9.]+/\d{4}", line, re.IGNORECASE
            )
            if match_st:
                nomor_st = match_st.group(0)
                st_digits = re.search(r"ST-(\d+)", nomor_st, re.IGNORECASE)
                if st_digits:
                    no_st_num = st_digits.group(1)
                st_line_idx = b_idx
                break

        # 4. Nama Kegiatan (Baris yang terapit antara Nomor ST dan ID Kegiatan)
        nama_kegiatan = "-"
        if st_line_idx is not None and st_line_idx + 1 < len(block_lines):
            # Menggabungkan baris setelah baris ST hingga tepat sebelum baris ID Kegiatan
            nama_kegiatan = " ".join(block_lines[st_line_idx + 1 :]).strip()
        elif block_lines:
            # Fallback jika baris ST tidak ditemukan, ambil baris terakhir sebelum ID Kegiatan
            nama_kegiatan = block_lines[-1].strip()

        records.append(
            {
                "No ST": no_st_num,
                "ID Kegiatan": id_kegiatan,
                "Nama Kegiatan": nama_kegiatan,
                "Tanggal": tanggal_str,
                "Nomor Surat Tugas": nomor_st,
            }
        )

    return records


def to_excel_bytes(df):
    """Konversi DataFrame ke file Excel (.xlsx) di dalam memori."""
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Data Kegiatan")
    return output.getvalue()


# ================= STREAMLIT UI =================
st.set_page_config(page_title="Extractor Data Kegiatan", layout="wide")

st.title("⚡ Mass Extractor Data Kegiatan ke Excel")
st.write(
    "Mengekstrak ratusan data kegiatan secara presisi ke dalam format file Excel (.xlsx)."
)

input_text = st.text_area(
    "Paste Teks Mentah di Sini:",
    height=350,
    placeholder="""7 Oktober 2026
Laporan Tersedia
ST-716/KPP.2009/2026
Mengirimkan Berkas Wajib Pajak Pindah ke KPP Madya Jakarta Timur
ID Kegiatan : 6acc993e2d1a2c6a053a7767""",
)

if st.button("🚀 Proses dan Generate Excel", type="primary"):
    if not input_text.strip():
        st.warning("Harap masukkan teks terlebih dahulu!")
    else:
        parsed_data = parse_multi_data_kegiatan(input_text)

        if parsed_data:
            df = pd.DataFrame(parsed_data)

            st.success(f"🎉 Berhasil mengekstrak **{len(df)} data kegiatan**!")

            st.subheader("📋 Tampilan Tabel Preview Data")
            st.dataframe(df, use_container_width=True)

            excel_bytes = to_excel_bytes(df)
            st.download_button(
                label=f"📥 Download File Excel ({len(df)} Data .xlsx)",
                data=excel_bytes,
                file_name="data_kegiatan.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            st.error(
                "Gagal memproses data. Pastikan teks memuat 'ID Kegiatan :'"
            )
