"""Regression Benchmark for Batch 2 Real Uploaded Documents (11 formats across 7 classes):
1. Invoice: PT. Mekar Armada Jaya (new armada)
2. Invoice: PT. Metindo Erasakti (MES)
3. Invoice: PT. Namicoh Indonesia Component (3-page)
4. Invoice: PT. Putra Wijaya Teknik (unlabeled Grand Total + 'Mai' date)
5. Kwitansi: KWT00002380 (2-line terbilang + 'Jumlah Rp. :' + signer above title)
6. Faktur Pajak: PT AFIXKOGYO INDONESIA (KAB. SUKABUMI + multi-line address + FP ref)
7. KK 1: ANDI TANTU (6 members)
8. KK 2: HJ. ROPIAH (2 members + NIP guard)
9. NPWP Old: SUGIARDI (next-line Tanggal terdaftar + 3-line address)
10. NPWP New: SUKARNO (no NAMA label + NIK + KPP PRATAMA)
11. STNK: B 0910 S (TRISNA YUDHIANTO PRAKOSO + SKPD total)
12. Slip Gaji: PT Alfarian Trikusuma (Sulistiawati Ningrum)
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.parsers import parse_document


def blk(text: str, x1: float, y1: float, x2: float = None, y2: float = None):
    if x2 is None:
        x2 = x1 + max(40.0, len(text) * 8.0)
    if y2 is None:
        y2 = y1 + 18.0
    return {"text": text, "confidence": 0.98, "box": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]}


def main():
    tests = [
        (
            "1. Invoice - PT. Mekar Armada Jaya",
            "invoice",
            [
                blk("PT. MEKAR ARMADA JAYA", 40, 20),
                blk("INVOICE", 650, 50),
                blk("Sold To :", 40, 90),
                blk("PT. ASTRA DAIHATSU MOTOR", 40, 115),
                blk("JL. GAYA MOTOR III/5 / SUNTER II", 40, 140),
                blk("Invoice No. : ADM-0352", 520, 90),
                blk("Invoice Date : 11/04/2022", 520, 115),
                blk("PO Number : D26", 520, 140),
                blk("Term Of Payment : 30 Days", 520, 165),
                blk("JUMLAH", 520, 380),
                blk("226.371.228", 720, 380),
                blk("TAX", 520, 405),
                blk("24.900.835", 720, 405),
                blk("TOTAL", 520, 430),
                blk("251.272.063", 720, 430),
                blk("BANK MANDIRI CABANG MAGELANG AC : 136.00.9889989.8", 40, 500),
            ],
            {
                "merchant_or_header": "MEKAR ARMADA JAYA",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "ADM-0352",
                "date": "11/04/2022",
                "po_number": "D26",
                "payment_terms": "30 Days",
                "subtotal": "226.371.228",
                "tax": "24.900.835",
                "total": "251.272.063",
                "bank_account": "136.00.9889989.8",
            },
        ),
        (
            "2. Invoice - PT. Metindo Erasakti",
            "invoice",
            [
                blk("PT. METINDO ERASAKTI", 40, 20),
                blk("INVOICE", 150, 60),
                blk("NO", 40, 90),
                blk("MES2204/013", 180, 90),
                blk("FAKTUR PAJAK", 40, 115),
                blk("010.002-22.52116478", 180, 115),
                blk("NO PO", 40, 145),
                blk("4501749383", 180, 145),
                blk("To :", 440, 60),
                blk("PT. ASTRA DAIHATSU MOTOR", 540, 60),
                blk("Subtotal", 520, 380),
                blk("Rp. 272,418,019.00", 700, 380),
                blk("PPN", 520, 405),
                blk("Rp. 29,965,982.09", 700, 405),
                blk("Total", 520, 435),
                blk("Rp. 302,384,001.09", 700, 435),
                blk("Terbilang : tiga ratus dua juta tiga ratus delapan puluh empat ribu satu rupiah", 40, 465),
                blk("Bekasi, 12 April 2022", 620, 500),
            ],
            {
                "merchant_or_header": "METINDO ERASAKTI",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "MES2204/013",
                "faktur_pajak_no": "010.002-22.52116478",
                "po_number": "4501749383",
                "date": "12 April 2022",
                "subtotal": "272,418,019.00",
                "tax": "29,965,982.09",
                "total": "302,384,001.09",
                "terbilang": "tiga ratus dua juta",
            },
        ),
        (
            "3. Invoice - PT. Namicoh Indonesia Component",
            "invoice",
            [
                blk("PT. Namicoh Indonesia Component", 40, 20),
                blk("To: PT. ASTRA DAIHATSU MOTOR", 40, 80),
                blk("Invoice No: 003/INV/190/02/2022", 520, 80),
                blk("Date: 21 February 2022", 520, 105),
                blk("PO No.order: 4142237044/D3TR", 40, 130),
                blk("TOTAL", 520, 380),
                blk("IDR 40,421,131", 700, 380),
                blk("PPN 10%", 520, 405),
                blk("IDR 4,042,113", 700, 405),
                blk("GRAND TOTAL", 520, 435),
                blk("IDR 44,463,244", 700, 435),
                blk("BANK RESONA PERDANIA IDR 0103.3482.007", 40, 480),
            ],
            {
                "merchant_or_header": "Namicoh Indonesia Component",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "003/INV/190/02/2022",
                "date": "21 February 2022",
                "po_number": "4142237044/D3TR",
                "subtotal": "40,421,131",
                "tax": "4,042,113",
                "total": "44,463,244",
                "bank_account": "RESONA",
            },
        ),
        (
            "4. Invoice - PT. Putra Wijaya Teknik",
            "invoice",
            [
                blk("PT. PUTRA WIJAYA TEKNIK", 240, 20),
                blk("PT. ASTRA DAIHATSU MOTOR", 40, 70),
                blk("Jakarta , 13 Mai 2022", 580, 70),
                blk("PO No : 4020121080", 560, 100),
                blk("INV No : 1462/ADM/V/22", 560, 125),
                blk("Total", 520, 360),
                blk("170,000", 720, 360),
                blk("Tax 11 %", 520, 385),
                blk("18,700", 720, 385),
                blk("188,700", 720, 410),
                blk("Pembayaran Harap Ditransfer ke Bank BCA , No Rek : 705.088.5555 , A/N : PT. Putra Wijaya Teknik", 40, 470),
            ],
            {
                "merchant_or_header": "PUTRA WIJAYA TEKNIK",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "1462/ADM/V/22",
                "po_number": "4020121080",
                "date": "13 Mai 2022",
                "subtotal": "170,000",
                "tax": "18,700",
                "total": "188,700",
                "bank_account": "705.088.5555",
            },
        ),
        (
            "5. Kwitansi - KWT00002380",
            "kwitansi",
            [
                blk("No Kwitansi : KWT00002380", 40, 40),
                blk("Sudah Terima dari : PT. ASTRA DAIHATSU MOTOR", 40, 70),
                blk("Banyaknya Uang : SEPULUH MILYAR TUJUH RATUS DELAPAN PULUH SEMBILAN JUTA TUJUH RATUS ENAM PULUH DE", 40, 100),
                blk("LAPAN RIBU DELAPAN RATUS SEMBILAN PULUH LIMA RUPIAH.", 160, 125),
                blk("Untuk Pembayaran : INVOICE NO. ADM20220581 & ADM20220583", 40, 165),
                blk("Jakarta, 13/04/2022", 540, 210),
                blk("Jumlah Rp. :10,789,768,895.00", 40, 240),
                blk("PRANITI", 580, 290),
                blk("Finance Dept. Head", 560, 315),
            ],
            {
                "no_kwitansi": "KWT00002380",
                "telah_terima_dari": "ASTRA DAIHATSU",
                "uang_sejumlah_terbilang": "SEPULUH MILYAR",
                "untuk_pembayaran": "ADM20220581",
                "nominal": "10,789,768,895.00",
                "tanggal": "13/04/2022",
                "kota_tempat": "Jakarta",
                "penerima": "PRANITI",
            },
        ),
        (
            "6. Faktur Pajak - PT AFIXKOGYO INDONESIA",
            "faktur_pajak",
            [
                blk("Faktur Pajak", 350, 20),
                blk("Kode dan Nomor Seri Faktur Pajak : 010.001-22.87280211", 40, 50),
                blk("Pengusaha Kena Pajak", 40, 80),
                blk("Nama : PT AFIXKOGYO INDONESIA", 40, 105),
                blk("Alamat : JL. TENJOAYU NO.47 , KAB. SUKABUMI", 40, 130),
                blk("NPWP : 01.451.192.7-052.000", 40, 155),
                blk("Pembeli Barang Kena Pajak / Penerima Jasa Kena Pajak", 40, 190),
                blk("Nama : PT. ASTRA DAIHATSU MOTOR", 40, 215),
                blk("Alamat : JL.GAYA MOTOR III SUNTER II NO.5 SUNGAI BAMBU TANJUNG PRIOK JAKARTA UTARA DKI JAKARTA", 40, 240),
                blk("14330", 40, 260),
                blk("NPWP : 01.000.571.8-092.000", 40, 285),
                blk("Harga Jual / Penggantian 5.000,00", 40, 360),
                blk("Dikurangi Potongan Harga 0,00", 40, 385),
                blk("Dikurangi Uang Muka 0,00", 40, 410),
                blk("Dasar Pengenaan Pajak 5.000,00", 40, 435),
                blk("PPN = 10% x Dasar Pengenaan Pajak 500,00", 40, 460),
                blk("Total PPnBM (Pajak Penjualan Barang Mewah) 0,00", 40, 485),
                blk("KAB. SUKABUMI, 06 Januari 2022", 460, 530),
                blk("Krisdiana Ginanti", 460, 580),
                blk("FP22000021", 40, 600),
            ],
            {
                "kode_nomor_seri": "010.001-22.87280211",
                "nama_pkp_penjual": "AFIXKOGYO INDONESIA",
                "npwp_pkp_penjual": "01.451.192.7-052.000",
                "nama_pembeli": "ASTRA DAIHATSU",
                "alamat_pembeli": "14330",
                "npwp_pembeli": "01.000.571.8-092.000",
                "dasar_pengenaan_pajak": "5.000,00",
                "total_ppn": "500,00",
                "tanggal_faktur": "06 Januari 2022",
                "penandatangan": "Krisdiana Ginanti",
                "referensi": "FP22000021",
            },
        ),
        (
            "7. KK 1 - ANDI TANTU",
            "kk",
            [
                blk("KARTU KELUARGA", 300, 20),
                blk("No. 7308180205083848", 300, 45),
                blk("Nama Kepala Keluarga : ANDI TANTU", 40, 80),
                blk("Kecamatan : AJANGALE", 520, 80),
                blk("Alamat : DUSUN LEMO LEMO", 40, 105),
                blk("Kabupaten/Kota : BONE", 520, 105),
                blk("RT/RW : 002/001", 40, 130),
                blk("Kode Pos : 92755", 520, 130),
                blk("Desa/Kelurahan : PINCENG PUTE", 40, 155),
                blk("Provinsi : SULAWESI SELATAN", 520, 155),
                blk("1 ANDI TANTU 7308180107470058 LAKI-LAKI BONE 01-07-1947", 40, 220),
                blk("2 DARNA 7308184107720116 PEREMPUAN BONE 01-07-1972", 40, 245),
                blk("Dikeluarkan Tanggal : 21-05-2015", 40, 450),
                blk("NIP.196212121985031027", 540, 480),
            ],
            {
                "no_kk": "7308180205083848",
                "nama_kepala_keluarga": "ANDI TANTU",
                "alamat": "DUSUN LEMO LEMO",
                "rt_rw": "002/001",
                "desa_kelurahan": "PINCENG PUTE",
                "kecamatan": "AJANGALE",
                "kabupaten_kota": "BONE",
                "kode_pos": "92755",
                "provinsi": "SULAWESI SELATAN",
                "tanggal_dikeluarkan": "21-05-2015",
                "jumlah_anggota": "2",
            },
        ),
        (
            "8. NPWP Old - SUGIARDI",
            "npwp",
            [
                blk("DEPARTEMEN KEUANGAN REPUBLIK INDONESIA", 100, 20),
                blk("DIREKTORAT JENDERAL PAJAK", 140, 45),
                blk("NPWP : 44.793.427.4-517.000", 40, 90),
                blk("NAMA : SUGIARDI", 40, 120),
                blk("JL. KARANGREJO NO. 31 RT 004 RW 002", 40, 160),
                blk("KARANGREJO - GAJAH MUNGKUR", 40, 185),
                blk("SEMARANG - JAWA TENGAH", 40, 210),
                blk("Tanggal terdaftar", 500, 240),
                blk("10-02-2012", 520, 265),
            ],
            {
                "no_npwp": "44.793.427.4-517.000",
                "nama_wajib_pajak": "SUGIARDI",
                "alamat": "SEMARANG",
                "tanggal_terdaftar": "10-02-2012",
                "status_wp": "ORANG PRIBADI",
            },
        ),
        (
            "9. NPWP New - SUKARNO",
            "npwp",
            [
                blk("KEMENTERIAN KEUANGAN REPUBLIK INDONESIA", 100, 20),
                blk("DIREKTORAT JENDERAL PAJAK", 140, 45),
                blk("NPWP : 86.825.760.1-517.000", 40, 90),
                blk("SUKARNO", 40, 120),
                blk("NIK : 3374112103850004", 40, 150),
                blk("JL JATINGALEH TRANGKIL NO. 30 RT. 007 RW. 002", 40, 190),
                blk("NGESREP, BANYUMANIK", 40, 215),
                blk("KOTA SEMARANG JAWA TENGAH", 40, 240),
                blk("KPP PRATAMA SEMARANG CANDISARI", 200, 280),
            ],
            {
                "no_npwp": "86.825.760.1-517.000",
                "nama_wajib_pajak": "SUKARNO",
                "nik_npwp16": "3374112103850004",
                "alamat": "BANYUMANIK",
                "kpp": "KPP PRATAMA SEMARANG CANDISARI",
            },
        ),
        (
            "10. STNK - B 0910 S",
            "stnk",
            [
                blk("SURAT TANDA NOMOR KENDARAAN BERMOTOR", 120, 40),
                blk("NOMOR REGISTRASI : B 0910 S", 40, 70),
                blk("NAMA PEMILIK : TRISNA YUDHIANTO PRAKOSO", 40, 95),
                blk("ALAMAT : JL. KECAPI III NO.9 A RT13/5 JAKSEL", 40, 120),
                blk("MERK : CHEVROLET", 40, 155),
                blk("WARNA : HITAM METALIK", 360, 155),
                blk("TYPE : FUK 52 S", 40, 180),
                blk("BAHAN BAKAR : SOLAR", 360, 180),
                blk("JENIS : MOBIL PENUMPANG", 40, 205),
                blk("WARNA TNKB : HITAM", 360, 205),
                blk("MODEL : JEEP L.C.HDTP", 40, 230),
                blk("TAHUN REGISTRASI : 2010", 360, 230),
                blk("TAHUN PEMBUATAN : 1985", 40, 255),
                blk("NOMOR BPKB : 6480573B", 360, 255),
                blk("ISI SILINDER : 02238", 40, 280),
                blk("NOMOR RANGKA/NIK/VIN : UB352CUN4469891", 40, 305),
                blk("NOMOR MESIN : 790603", 40, 330),
                blk("BERLAKU SAMPAI : 16-05-2020", 360, 330),
                blk("550.000 107.200 657.200", 420, 500),
            ],
            {
                "no_registrasi": "B 0910 S",
                "nama_pemilik": "TRISNA YUDHIANTO",
                "merk": "CHEVROLET",
                "tahun_pembuatan": "1985",
                "nomor_rangka": "UB352CUN4469891",
                "nomor_mesin": "790603",
                "warna": "HITAM METALIK",
                "bahan_bakar": "SOLAR",
                "nomor_bpkb": "6480573B",
                "berlaku_sampai": "16-05-2020",
                "total_pajak_skpd": "657.200",
            },
        ),
        (
            "11. Slip Gaji - PT Alfarian Trikusuma",
            "slip_gaji",
            [
                blk("PT Alfarian Trikusuma", 240, 20),
                blk("SLIP GAJI KARYAWAN", 240, 55),
                blk("Periode 1 Juni 2020 - 30 Juni 2020", 200, 80),
                blk("NIK : AT-1243", 40, 120),
                blk("Nama : Sulistiawati Ningrum", 40, 145),
                blk("Jabatan: Pramuniaga", 40, 170),
                blk("Status : Karyawan Kontrak", 40, 195),
                blk("Gaji Pokok = 2.500.000", 40, 240),
                blk("PPh 21 = 250.000", 420, 240),
                blk("Total (A) 4.675.000", 140, 340),
                blk("Total (B) 250.000", 480, 340),
                blk("Penerimaan Bersih (A-B) = Rp 4.425.000", 180, 390),
                blk("Terbilang: Empat juta empat ratus dua puluh lima ribu rupiah", 120, 420),
                blk("Jakarta Utara, 30 Juni 2020", 460, 470),
            ],
            {
                "nama_perusahaan": "Alfarian Trikusuma",
                "periode": "1 Juni 2020",
                "nik_karyawan": "AT-1243",
                "nama_karyawan": "Sulistiawati Ningrum",
                "jabatan": "Pramuniaga",
                "status_karyawan": "Karyawan Kontrak",
                "gaji_pokok": "2.500.000",
                "total_penghasilan": "4.675.000",
                "pph21": "250.000",
                "total_potongan": "250.000",
                "penerimaan_bersih": "4.425.000",
                "terbilang": "Empat juta empat ratus",
                "tanggal": "30 Juni 2020",
            },
        ),
    ]

    passed_docs = 0
    total_checks = 0
    passed_checks = 0

    for name, dtype, blocks, expected in tests:
        res = parse_document(dtype, blocks)
        f = res.get("fields", {})
        fails = []
        for k, exp in expected.items():
            total_checks += 1
            actual = str(f.get(k) or "")
            if exp.lower() in actual.lower():
                passed_checks += 1
            else:
                fails.append(f"  FAIL {k}: expected '{exp}', got '{actual}'")
        status = "PASS" if not fails else "FAIL"
        if not fails:
            passed_docs += 1
        print(f"[{status}] {name:44s} | class={dtype:12s} | fields={res.get('detected_fields_count', 0)}")
        for fl in fails:
            print(fl)

    print(f"\nSUMMARY: {passed_docs}/{len(tests)} documents 100% PASS | {passed_checks}/{total_checks} assertions passed")
    assert passed_docs == len(tests)


if __name__ == "__main__":
    main()
