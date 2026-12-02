import io
import re
import pdfplumber
import pandas as pd
import streamlit as st

MAX_PESERTA = 8


def clean_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def extract_nama_peserta_from_lines(lines: list[str]) -> list[str]:
    """
    Mengekstrak nama peserta berdasarkan baris 'nama/NIP :' di mana saja
    setelah paragraf pendahuluan (sebelum blok 'untuk melaksanakan tugas' / 'hari/tanggal').
    """
    nama_list = []
    in_tugas_section = False

    for line in lines:
        low = line.lower()

        # Jika sudah masuk bagian pelaksanaan tugas, hentikan pencarian blok peserta
        if re.search(r"\buntuk\s+melaksanakan\s+tugas\b", low) or re.match(
            r"^(hari\s*[/:\s]*tanggal|waktu|tempat|agenda)\b", low
        ):
            in_tugas_section = True
            break

        if in_tugas_section:
            continue

        # Cocokkan baris seperti: "1. nama/NIP : Sigma Tsalits Najih/ 19971022..."
        m = re.search(r"nama\s*/\s*nip\s*[:\-]?\s*(.+)", line, re.IGNORECASE)
        if m:
            raw_val = m.group(1).strip()
            # Ambil bagian sebelum '/' (biasanya pemisah NIP) jika ada
            nama_part = raw_val.split("/")[0] if "/" in raw_val else raw_val
            nama_bersih = clean_spaces(nama_part)
            # Buang nomor urut di depan jika ikut terbaca
            nama_bersih = re.sub(r"^\d+[\.\)]\s*", "", nama_bersih).strip()
            if nama_bersih:
                nama_list.append(nama_bersih)

    return nama_list


def extract_field_block(lines: list[str], start_pattern: str, stop_patterns: list[str]) -> str:
    """
    Mengambil nilai field mulai dari baris yang cocok dengan `start_pattern`
    (termasuk lanjutan baris multi-line / bernomor 1., 2., dst.) sampai bertemu
    salah satu `stop_patterns`.
    """
    capturing = False
    collected = []

    start_re = re.compile(start_pattern, re.IGNORECASE)
    stop_res = [re.compile(p, re.IGNORECASE) for p in stop_patterns]

    for line in lines:
        if not capturing:
            m = start_re.search(line)
            if m:
                capturing = True
                # Ambil teks setelah titik dua / label pada baris awal
                after_label = re.split(r":", line, maxsplit=1)
                val = after_label[1].strip() if len(after_label) > 1 else line.strip()
                if val:
                    collected.append(val)
        else:
            # Cek apakah baris ini sudah masuk field berikutnya / penutup
            if any(sr.search(line) for sr in stop_res):
                break
            collected.append(line.strip())

    if not collected:
        return "-"

    joined = clean_spaces(" ".join(collected))
    joined = re.sub(r"\s*(\d+\.)\s*", r" \1 ", joined).strip()
    return clean_spaces(joined)


def extract_surat_tugas_data(pdf_file):
    pages_raw = []
    all_lines = []

    try:
        with pdfplumber.open(pdf_file) as pdf:
            for page in pdf.pages:
                txt = page.extract_text()
                if txt:
                    pages_raw.append(txt)
                    for ln in txt.splitlines():
                        ln_clean = clean_spaces(ln)
                        if ln_clean:
                            all_lines.append(ln_clean)
    except Exception as e:
        st.error(f"Gagal membaca file {pdf_file.name}: {e}")
        return None

    full_text_all_pages = clean_spaces("\n".join(pages_raw))

    # -------------------------------------------------------------
    # 1. NOMOR SURAT TUGAS (fleksibel di baris manapun)
    # -------------------------------------------------------------
    nomor_st = "-"
    st_patterns = [
        r"\bNOMOR\s*[:\-]?\s*(ST[-/][A-Z0-9\.\-/]+)",
        r"\b(ST[-/]\d+[A-Z0-9\.\-/]*)",
    ]
    for pat in st_patterns:
        m = re.search(pat, full_text_all_pages, re.IGNORECASE)
        if m:
            nomor_st = re.sub(r"\s+", "", m.group(1)).strip()
            break

    # -------------------------------------------------------------
    # 2. NAMA PESERTA & JUMLAH ORANG
    # -------------------------------------------------------------
    daftar_nama_peserta = extract_nama_peserta_from_lines(all_lines)

    if daftar_nama_peserta:
        jumlah_orang = len(daftar_nama_peserta)
    else:
        nip_matches = re.findall(r"\b\d{8}\s?\d{6}\s?\d{1}\s?\d{3}\b", full_text_all_pages)
        jumlah_orang = len(nip_matches) if nip_matches else "-"

    # -------------------------------------------------------------
    # 3. HARI & TANGGAL PELAKSANAAN
    # -------------------------------------------------------------
    hari_tgl_raw = extract_field_block(
        all_lines,
        start_pattern=r"^hari\s*[/:\s]*tanggal\b",
        stop_patterns=[r"^waktu\b", r"^tempat\b", r"^agenda\b", r"^surat\s+tugas\s+ini\b"],
    )

    hari = "-"
    tanggal = "-"
    if hari_tgl_raw != "-":
        parts = re.split(r"[,/]", hari_tgl_raw, maxsplit=1)
        if len(parts) == 2:
            hari = parts[0].strip() or "-"
            tanggal = parts[1].strip() or "-"
        else:
            tanggal = hari_tgl_raw

    # -------------------------------------------------------------
    # 4. WAKTU
    # -------------------------------------------------------------
    waktu = extract_field_block(
        all_lines,
        start_pattern=r"^waktu\b",
        stop_patterns=[r"^tempat\b", r"^agenda\b", r"^surat\s+tugas\s+ini\b"],
    )

    # -------------------------------------------------------------
    # 5. TEMPAT
    # -------------------------------------------------------------
    tempat = extract_field_block(
        all_lines,
        start_pattern=r"^tempat\b",
        stop_patterns=[r"^agenda\b", r"^surat\s+tugas\s+ini\b", r"^demikian\b"],
    )

    # -------------------------------------------------------------
    # 6. AGENDA
    # -------------------------------------------------------------
    agenda = extract_field_block(
        all_lines,
        start_pattern=r"^agenda\b",
        stop_patterns=[
            r"^surat\s+tugas\s+ini\b",
            r"^demikian\b",
            r"^biaya\b",
            r"^segala\s+biaya\b",
            r"^dibebankan\b",
            r"^beban\s+biaya\b",
        ],
    )

    # -------------------------------------------------------------
    # 7. TANGGAL PENETAPAN SURAT (di halaman manapun, ambil yang paling akhir)
    # -------------------------------------------------------------
    bulan_indo = (
        r"(?:Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|"
        r"September|Oktober|November|Desember)"
    )
    tgl_matches = re.findall(
        rf"([A-Za-z]+,\s*\d{{1,2}}\s+{bulan_indo}\s+\d{{4}})",
        full_text_all_pages,
        re.IGNORECASE,
    )
    tanggal_surat = tgl_matches[-1] if tgl_matches else "-"

    # -------------------------------------------------------------
    # 8. VALIDASI PEMBEBANAN DIPA (cek seluruh halaman termasuk hal. 2+)
    # -------------------------------------------------------------
    dipa_pattern = re.compile(
        r"dipa.*?ba[\s\.\-]*015.*?kpp\s+pratama\s+jakarta\s+duren\s+sawit",
        re.IGNORECASE,
    )
    if dipa_pattern.search(full_text_all_pages):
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
