import io
import re
import pdfplumber
import pandas as pd
import streamlit as st

MAX_PESERTA = 8


def clean_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def extract_nama_peserta_from_lines(lines: list[str]) -> list[str]:
    nama_list = []

    for line in lines:
        low = line.lower()

        # Berhenti jika sudah masuk bagian pelaksanaan tugas
        if re.search(r"\buntuk\s+melaksanakan\s+tugas\b", low):
            break

        # Tangkap baris yang mengandung 'nama/NIP' atau 'nama / nip'
        m = re.search(r"nama\s*/\s*nip\s*[:\-]?\s*(.+)", line, re.IGNORECASE)
        if m:
            raw_val = m.group(1).strip()
            nama_part = raw_val.split("/")[0] if "/" in raw_val else raw_val
            nama_bersih = clean_spaces(nama_part)
            nama_bersih = re.sub(r"^\d+[\.\)]\s*", "", nama_bersih).strip()
            if nama_bersih:
                nama_list.append(nama_bersih)

    return nama_list


def extract_field_block(lines: list[str], start_pattern: str, stop_patterns: list[str]) -> str:
    capturing = False
    collected = []

    start_re = re.compile(start_pattern, re.IGNORECASE)
    stop_res = [re.compile(p, re.IGNORECASE) for p in stop_patterns]

    for line in lines:
        if not capturing:
            if start_re.search(line):
                capturing = True
                after_label = re.split(r":", line, maxsplit=1)
                val = after_label[1].strip() if len(after_label) > 1 else ""
                if val:
                    collected.append(val)
        else:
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
                txt = page.extract_text() or page.extract_text(layout=True)
                if txt:
                    pages_raw.append(txt)
                    for ln in txt.splitlines():
                        ln_clean = clean_spaces(ln)
                        if ln_clean:
                            all_lines.append(ln_clean)
    except Exception as e:
        st.error(f"Gagal membaca file {pdf_file.name}: {e}")
        return None, ""

    raw_combined = "\n".join(pages_raw)
    full_text_all_pages = clean_spaces(raw_combined)

    # 1. NOMOR SURAT TUGAS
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

    # 2. NAMA PESERTA & JUMLAH ORANG
    daftar_nama_peserta = extract_nama_peserta_from_lines(all_lines)
    if daftar_nama_peserta:
        jumlah_orang = len(daftar_nama_peserta)
    else:
        nip_matches = re.findall(r"\b\d{8}\s?\d{6}\s?\d{1}\s?\d{3}\b", full_text_all_pages)
        jumlah_orang = len(nip_matches) if nip_matches else "-"

    # 3. HARI & TANGGAL PELAKSANAAN
    hari_tgl_raw = extract_field_block(
        all_lines,
        start_pattern=r"hari\s*[/:\s]*tanggal\s*:",
        stop_patterns=[
            r"\bwaktu\s*:",
            r"\btempat\s*:",
            r"\bagenda\s*:",
            r"\bkendaraan\s*:",
            r"\bsurat\s+tugas\s+ini\b",
        ],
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

    # 4. WAKTU
    waktu = extract_field_block(
        all_lines,
        start_pattern=r"\bwaktu\s*:",
        stop_patterns=[
            r"\btempat\s*:",
            r"\bagenda\s*:",
            r"\bkendaraan\s*:",
            r"\bsurat\s+tugas\s+ini\b",
        ],
    )

    # 5. TEMPAT
    tempat = extract_field_block(
        all_lines,
        start_pattern=r"\btempat\s*:",
        stop_patterns=[
            r"\bagenda\s*:",
            r"\bkendaraan\s*:",
            r"\bsurat\s+tugas\s+ini\b",
            r"\bdemikian\b",
        ],
    )

    # 6. AGENDA
    agenda = extract_field_block(
        all_lines,
        start_pattern=r"\bagenda\s*:",
        stop_patterns=[
            r"\bkendaraan\s*:",
            r"\bsurat\s+tugas\s+ini\b",
            r"\bdemikian\b",
            r"\bbiaya\b",
            r"\bsegala\s+biaya\b",
            r"\bdibebankan\b",
        ],
    )

    # 7. JENIS KENDARAAN
    kendaraan = extract_field_block(
        all_lines,
        start_pattern=r"\bkendaraan\s*:",
        stop_patterns=[
            r"\bsurat\s+tugas\s+ini\b",
            r"\bdemikian\b",
            r"\bbiaya\b",
            r"\bsegala\s+biaya\b",
            r"\bdibebankan\b",
        ],
    )

    # 8. TANGGAL PENETAPAN SURAT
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

    # 9. VALIDASI PEMBEBANAN DIPA (lintas halaman)
    dipa_pattern = re.compile(
        r"dipa.*?ba[\s\.\-]*015.*?kpp\s+pratama\s+jakarta\s+duren\s+sawit",
        re.IGNORECASE,
    )
    status_dipa = (
        "Ada (DIPA BA 015 KPP Pratama Jakarta Duren Sawit)"
        if dipa_pattern.search(full_text_all_pages)
        else "Tidak Ada"
    )

    result = {
        "Nama File": pdf_file.name,
        "Nomor ST": nomor_st,
        "Hari": hari,
        "Tanggal Pelaksanaan": tanggal,
        "Waktu": waktu,
        "Tempat": tempat,
        "Agenda": agenda,
        "Jenis Kendaraan": kendaraan,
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

    return result, raw_combined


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
    debug_texts = {}

    with st.spinner("Sedang memproses file PDF..."):
        for pdf_file in uploaded_files:
            res, raw_txt = extract_surat_tugas_data(pdf_file)
            debug_texts[pdf_file.name] = raw_txt
            if res:
                data_list.append(res)

    if data_list:
        df = pd.DataFrame(data_list).fillna("-")

        st.subheader(f"Hasil Ekstraksi ({len(data_list)} File)")
        st.dataframe(df, use_container_width=True)

        with st.expander("🔍 Cek Teks Mentah Hasil Ekstraksi PDF (Debug)"):
            selected_file = st.selectbox("Pilih file untuk diperiksa:", list(debug_texts.keys()))
            st.text(
                debug_texts[selected_file]
                or "[KOSONG - Kemungkinan file scan/gambar atau tidak memiliki lapisan teks]"
            )

        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Data Surat Tugas")

        st.download_button(
            label="📥 Download Data Excel",
            data=buffer.getvalue(),
            file_name="rekap_surat_tugas.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
