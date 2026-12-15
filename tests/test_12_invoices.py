"""Comprehensive 12-Vendor Real Indonesian Corporate Invoice Benchmark Suite.

Verifies spatial 2D layout extraction + math cross-check across all 12 real vendor formats:
1. Garuda Indonesia (Delivery Bill / Faktur Pajak Standar)
2. JICT (Jakarta International Container Terminal)
3. Biznet / PT Supra Primatama Nusantara
4. TPK KOJA (Terminal Petikemas KOJA — '=' separators)
5. ICON+ / PT. Indonesia Comnets Plus (4-column header-over-value)
6. IPC Car Terminal / PT Indonesia Kendaraan Terminal Tbk
7. NPCT1 / PT New Priok Container Terminal One
8. PT. Syncrum Logistics (no 'To:' label + '# ... RUPIAH #')
9. PT. Fuji Seat Indonesia (2-page Faktur/Kwitansi)
10. PT. Dela Cemara Indah
11. PT Hitachi Astemo Bekasi Manufacturing (English Month DD, YYYY + vertical headers)
12. PT Inti Pantja Press Industri (IPPI — 2-page automotive invoice)
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.invoice_engine import parse_invoice_smart


def blk(text: str, x1: float, y1: float, x2: float = None, y2: float = None):
    if x2 is None:
        x2 = x1 + max(40.0, len(text) * 8.0)
    if y2 is None:
        y2 = y1 + 18.0
    return {"text": text, "confidence": 0.98, "box": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]}


def run_benchmark():
    cases = [
        (
            "1. Garuda Indonesia",
            [
                blk("DELIVERY BILL / FAKTUR PAJAK STANDAR", 200, 20),
                blk("No : AE 177731 1", 650, 50),
                blk("Date : 19/02/2021", 650, 75),
                blk("DO : 502210007038", 650, 100),
                blk("PENGUSAHA KENA PAJAK * :", 40, 130),
                blk("Nama : PT. GARUDA INDONESIA (PERSERO) TBK", 40, 155),
                blk("NPWP : 01. 001. 634. 3 - 093.000", 40, 180),
                blk("PEMBELI BKP / PENERIMA JKP", 40, 220),
                blk("Nama : PT. ASTRA DAIHATSU MOTOR", 40, 245),
                blk("Alamat : JL. GAYA MOTOR III NO.5 SUNTER II SUNGAI BAMBU TANJUNG PRIOK JAKARTA UTARA", 40, 270),
                blk("Nomor Pokok Wajib Pajak : 01.000.571.8-092.000", 40, 295),
                blk("Handling Charge", 40, 380),
                blk("1,280,523", 700, 380),
                blk("TAX", 520, 440),
                blk("128,052", 700, 440),
                blk("T o t a l", 520, 470),
                blk("1,408,575", 700, 470),
                blk("Amount Received in writing : Satu Juta Empat Ratus Delapan Ribu Lima Ratus Tujuh Puluh Lima Rupiah", 40, 520),
            ],
            {
                "merchant_or_header": "GARUDA INDONESIA",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "AE 177731 1",
                "date": "19/02/2021",
                "vendor_npwp": "01.001.634.3-093.000",
                "tax": "128,052",
                "total": "1,408,575",
                "terbilang": "Satu Juta Empat Ratus",
            },
        ),
        (
            "2. JICT",
            [
                blk("Jakarta International Container Terminal", 40, 20),
                blk("Jl. Sulawesi Ujung No. 1 Tanjung Priok, Jakarta 14310", 40, 45),
                blk("N.P.W.P : 01.886.839.8-092.000", 40, 70),
                blk("NOMOR : 11145329", 620, 45),
                blk("Nomor Faktur Pajak : 010.000-21.11145329", 620, 70),
                blk("Nomor D.O : PKGB71581800", 620, 95),
                blk("Untuk Perusahaan : PT ASTRA DAIHATSU MOTOR", 40, 140),
                blk("Alamat : JL.GAYA MOTOR III/5 SUNTER II JAKARTA UTARA", 40, 165),
                blk("N.P.W.P : 01.000.571.8-092.000", 40, 190),
                blk("Tanggal Tiba : 09/11/2021", 620, 140),
                blk("Dasar Pengenaan Pajak", 400, 400),
                blk("Rp. 8,673,410.00", 680, 400),
                blk("Jumlah PPN 10 %", 400, 425),
                blk("Rp. 867,341.00", 680, 425),
                blk("Bea Meterai Lunas", 400, 450),
                blk("Rp. 10,000.00", 680, 450),
                blk("JUMLAH PEMBAYARAN", 400, 480),
                blk("Rp. 9,550,751.00", 680, 480),
                blk("Terbilang : sembilan juta lima ratus lima puluh ribu tujuh ratus lima puluh satu rupiah", 40, 520),
                blk("JAKARTA, 10 NOV 2021", 620, 560),
            ],
            {
                "merchant_or_header": "Jakarta International Container Terminal",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "11145329",
                "faktur_pajak_no": "010.000-21.11145329",
                "vendor_npwp": "01.886.839.8-092.000",
                "date": "10 NOV 2021",
                "subtotal": "8,673,410.00",
                "tax": "867,341.00",
                "materai": "10,000.00",
                "total": "9,550,751.00",
                "terbilang": "sembilan juta lima ratus",
            },
        ),
        (
            "3. Biznet / Supra Primatama Nusantara",
            [
                blk("Nama Perusahaan/Company Name : PT Supra Primatama Nusantara", 40, 20),
                blk("Alamat NPWP/Tax ID Address : GD. Midplaza 2 LT.8 Sudirman Kav.10-11, Jakarta Pusat - 10220", 40, 45),
                blk("NPWP/Tax ID : 01.967.024.9-073.000", 40, 70),
                blk("Kepada/To", 40, 110),
                blk("PT. ASTRA DAIHATSU MOTOR", 40, 135),
                blk("JL GAYA MOTOR III NO 5 SUNTER II DKI JAKARTA", 40, 160),
                blk("No. Tagihan/Invoice No", 500, 110),
                blk("01/22/00709346", 720, 110),
                blk("Tanggal Tagihan/Invoice Date", 500, 135),
                blk("01-Jan-2022", 720, 135),
                blk("Jatuh Tempo/Due Date", 500, 160),
                blk("15-Jan-2022", 720, 160),
                blk("Bank Virtual Account BCA: 7122700020003382", 40, 210),
                blk("Sub Total", 500, 400),
                blk("121,500,000", 720, 400),
                blk("PPN10%/VAT10%", 500, 425),
                blk("12,150,000", 720, 425),
                blk("Bea Meterai / Stamp Duty", 500, 450),
                blk("10,000", 720, 450),
                blk("Tagihan Bulan Ini/Current Charges", 500, 475),
                blk("133,660,000", 720, 475),
                blk("Total Harus Dibayar/Amount Due", 500, 505),
                blk("142,376,795", 720, 505),
            ],
            {
                "merchant_or_header": "Supra Primatama Nusantara",
                "buyer_name": "ASTRA DAIHATSU",
                "vendor_npwp": "01.967.024.9-073.000",
                "invoice_number": "01/22/00709346",
                "date": "01-Jan-2022",
                "due_date": "15-Jan-2022",
                "subtotal": "121,500,000",
                "tax": "12,150,000",
                "materai": "10,000",
                "bank_account": "7122700020003382",
            },
        ),
        (
            "4. TPK KOJA",
            [
                blk("Kerjasama Operasi Pengelolaan Terminal Petikemas KOJA", 40, 20),
                blk("Jl. Digul No.1 RT.012 RW.007, Koja, Jakarta Utara, DKI Jakarta-14120", 40, 45),
                blk("NPWP : 01.804.534.4-093.000", 40, 70),
                blk("PROFORMA : 202110270093", 600, 45),
                blk("No. Faktur Pajak : 010.000-21.00215269", 600, 70),
                blk("Nomor D.O/PEB. : OOLU4110259959", 600, 95),
                blk("Perusahaan : ASTRA DAIHATSU MOTOR, PT", 40, 130),
                blk("Alamat : JL. GAYA MOTOR III NO. 5 SUNTER II", 40, 155),
                blk("Tanggal Tiba : 2021-10-26", 600, 130),
                blk("BIAYA MATERAI = 0", 420, 380),
                blk("JUMLAH SEBELUM PPN 10 % = 477,340", 420, 405),
                blk("PPN 10 % = 47,734", 420, 430),
                blk("JUMLAH DIBAYARKAN = 525,074", 420, 455),
                blk("TERBILANG : LIMA RATUS DUA PULUH LIMA RIBU TUJUH PULUH EMPAT RUPIAH", 40, 500),
                blk("PEMBAYARAN MELALUI H2H MANDIRI", 40, 530),
                blk("Jakarta, 2021-10-27", 600, 560),
            ],
            {
                "merchant_or_header": "Terminal Petikemas KOJA",
                "buyer_name": "ASTRA DAIHATSU",
                "vendor_npwp": "01.804.534.4-093.000",
                "invoice_number": "202110270093",
                "faktur_pajak_no": "010.000-21.00215269",
                "date": "2021-10-27",
                "subtotal": "477,340",
                "tax": "47,734",
                "total": "525,074",
                "terbilang": "LIMA RATUS DUA PULUH LIMA",
                "bank_account": "H2H MANDIRI",
            },
        ),
        (
            "5. ICON+ / Indonesia Comnets Plus",
            [
                blk("PT. INDONESIA COMNETS PLUS", 40, 20),
                blk("Jalan KH Abdul Rochim No.1 Kuningan Barat Mampang Jakarta Selatan, 12710", 40, 45),
                blk("NPWP : 01.061.190.3-051.000", 40, 70),
                blk("Nama Account / Account Name", 40, 110),
                blk("PT. ASTRA DAIHATSU MOTOR", 40, 135),
                blk("No Kontrak / Contract No : 12161.PJ/061/ICON+/2009", 40, 170),
                blk("No Invoice / Nomor Faktur Pajak", 40, 210, 240, 228),
                blk("202143077", 40, 240, 200, 258),
                blk("Tanggal Tagihan / Invoice Date", 260, 210, 460, 228),
                blk("30-Sep-2021", 260, 240, 400, 258),
                blk("Total Tagihan / Total Amount Due", 480, 210, 680, 228),
                blk("59,190,000", 480, 240, 620, 258),
                blk("Tanggal Jatuh Tempo / Due Date", 700, 210, 900, 228),
                blk("20-Oct-2021", 700, 240, 840, 258),
                blk("Dasar Pengenaan Pajak", 420, 400),
                blk("53,800,000", 720, 400),
                blk("D. PPN 10% / VAT", 420, 425),
                blk("5,380,000", 720, 425),
                blk("G. Biaya Materai Awal / Stamp Duty", 420, 450),
                blk("10,000", 720, 450),
                blk("TOTAL TAGIHAN / TOTAL AMOUNT", 420, 480),
                blk("59,190,000", 720, 480),
                blk("Terbilang / In Words", 40, 520),
                blk("# Lima Puluh Sembilan Juta Seratus Sembilan Puluh Ribu Rupiah #", 40, 545),
                blk("VA Bank Mandiri : 8800410060000053", 40, 580),
            ],
            {
                "merchant_or_header": "INDONESIA COMNETS PLUS",
                "buyer_name": "ASTRA DAIHATSU",
                "vendor_npwp": "01.061.190.3-051.000",
                "invoice_number": "202143077",
                "po_number": "12161.PJ/061/ICON+/2009",
                "date": "30-Sep-2021",
                "due_date": "20-Oct-2021",
                "subtotal": "53,800,000",
                "tax": "5,380,000",
                "materai": "10,000",
                "total": "59,190,000",
                "terbilang": "Lima Puluh Sembilan Juta",
                "bank_account": "8800410060000053",
            },
        ),
        (
            "6. IPC Car Terminal",
            [
                blk("PT INDONESIA KENDARAAN TERMINAL Tbk", 40, 20),
                blk("Jl. Sindang Laut Cilincing, Jakarta Utara 14110", 40, 45),
                blk("NPWP : 03.276.301.3-093.000", 40, 70),
                blk("Nomor Nota : 010.000-21.05.000492", 580, 45),
                blk("Pengguna Jasa : ASTRA DAIHATSU MOTOR, PT", 40, 120),
                blk("Alamat : Jl. Gaya Motor III No. 5, Sunter II, Tanjung Priok", 40, 145),
                blk("JUMLAH", 450, 400),
                blk("Rp. 96.600.000", 700, 400),
                blk("PPN", 450, 425),
                blk("Rp. 9.660.000", 700, 425),
                blk("TOTAL TAGIHAN", 450, 455),
                blk("Rp. 106.260.000", 700, 455),
                blk("TERBILANG : Seratus Enam Juta Dua Ratus Enam Puluh Ribu Rupiah", 40, 500),
                blk("Jakarta, 02 November 2021", 600, 540),
            ],
            {
                "merchant_or_header": "INDONESIA KENDARAAN TERMINAL",
                "buyer_name": "ASTRA DAIHATSU",
                "vendor_npwp": "03.276.301.3-093.000",
                "invoice_number": "010.000-21.05.000492",
                "faktur_pajak_no": "010.000-21.05.000492",
                "date": "02 November 2021",
                "subtotal": "96.600.000",
                "tax": "9.660.000",
                "total": "106.260.000",
                "terbilang": "Seratus Enam Juta",
            },
        ),
        (
            "7. NPCT1",
            [
                blk("PT NEW PRIOK CONTAINER TERMINAL ONE", 40, 20),
                blk("JL. TERMINAL KALIBARU RAYA KAV B No. 1 KEL. KALIBARU KEC. CILINCING JAKARTA UTARA 14110", 40, 45),
                blk("NPWP : 70.536.691.2-043.000", 40, 70),
                blk("No. Faktur Pajak : 010-21.00245208", 580, 45),
                blk("Proforma No : NPCT/20211014/00186", 580, 70),
                blk("No BL : JKTBG2852700", 580, 95),
                blk("Nama Pelanggan : PT ASTRA DAIHATSU MOTOR", 40, 130),
                blk("Alamat : JL. GAYA MOTOR III NO. 5 SUNTER II SUNGAI BAMBU - TANJUNG PRIOK, JAKARTA UTARA", 40, 155),
                blk("Jatuh Tempo : 15 Oktober 2021", 580, 130),
                blk("Dasar Pengenaan Pajak (DPP)", 400, 400),
                blk("IDR 4.024.045", 700, 400),
                blk("Jumlah PPN", 400, 425),
                blk("IDR 402.405", 700, 425),
                blk("BEA MATERAI LUNAS", 400, 450),
                blk("IDR 0", 700, 450),
                blk("Jumlah Pembayaran", 400, 480),
                blk("IDR 4.426.450", 700, 480),
                blk("Terbilang : EMPAT JUTA EMPAT RATUS DUA PULUH ENAM RIBU EMPAT RATUS LIMA PULUH RUPIAH", 40, 520),
                blk("Jakarta, 14 Oktober 2021", 600, 560),
            ],
            {
                "merchant_or_header": "NEW PRIOK CONTAINER TERMINAL ONE",
                "buyer_name": "ASTRA DAIHATSU",
                "vendor_npwp": "70.536.691.2-043.000",
                "invoice_number": "NPCT/20211014/00186",
                "faktur_pajak_no": "010-21.00245208",
                "date": "14 Oktober 2021",
                "due_date": "15 Oktober 2021",
                "subtotal": "4.024.045",
                "tax": "402.405",
                "total": "4.426.450",
                "terbilang": "EMPAT JUTA EMPAT RATUS",
            },
        ),
        (
            "8. PT. Syncrum Logistics",
            [
                blk("PT. Syncrum Logistics", 40, 20),
                blk("Jl. Selayar Blok B2 Kawasan Industri MM 2100 Kel. Mekarwangi Kec. Cikarang Barat Bekasi 17520", 40, 45),
                blk("PT. Astra Daihatsu Motor", 40, 110),
                blk("Jl. Gaya Motor III No.5 Sunter II, Sungai Bambu Tanjung Priok Jakarta Utara", 40, 135),
                blk("Tgl Invoice : 20 Mei 2022", 600, 110),
                blk("No Invoice : 4000012244", 600, 135),
                blk("SUB TOTAL", 480, 380),
                blk("IDR 42.537.100", 700, 380),
                blk("PPN 11 %", 480, 405),
                blk("IDR 4.679.081", 700, 405),
                blk("GRAND TOTAL", 480, 435),
                blk("IDR 47.216.181", 700, 435),
                blk("# EMPAT PULUH TUJUH JUTA DUA RATUS ENAM BELAS RIBU SERATUS DELAPAN PULUH SATU RUPIAH #", 40, 480),
                blk("BANK BCA CABANG PADEMANGAN No. REKENING 487-900-5555 ATAS NAMA PT. SYNCRUM LOGISTICS", 40, 520),
            ],
            {
                "merchant_or_header": "Syncrum Logistics",
                "buyer_name": "Astra Daihatsu Motor",
                "invoice_number": "4000012244",
                "date": "20 Mei 2022",
                "subtotal": "42.537.100",
                "tax": "4.679.081",
                "total": "47.216.181",
                "terbilang": "EMPAT PULUH TUJUH JUTA",
                "bank_account": "487-900-5555",
            },
        ),
        (
            "9. PT. Fuji Seat Indonesia",
            [
                blk("INVOICE", 400, 20),
                blk("PENGUSAHA KENA PAJAK", 40, 60),
                blk("Nama : PT. FUJI SEAT INDONESIA", 40, 85),
                blk("NPWP : 01.071.221.4-052.000", 40, 110),
                blk("PEMBELI BKP / PENERIMA JKP", 40, 150),
                blk("Nama : PT. ASTRA DAIHATSU MOTOR", 40, 175),
                blk("No. Invoice : CDA0004B/22/04/096", 560, 60),
                blk("No. Faktur Pajak : 010.004-22.73728719", 560, 85),
                blk("No. P.O : 4142242676", 560, 110),
                blk("Tanggal Penyerahan : 11-Apr-2022", 560, 135),
                blk("TGL. PEMBAYARAN : 11 May 2022", 560, 160),
                blk("Dasar Pengenaan Pajak", 420, 400),
                blk("441,040", 700, 400),
                blk("PPN 11%", 420, 425),
                blk("48,514", 700, 425),
                blk("JUMLAH Empat Ratus Delapan Puluh Sembilan Ribu Lima Ratus Lima Puluh Empat Rupiah", 40, 460),
                blk("489,554", 700, 460),
            ],
            {
                "merchant_or_header": "FUJI SEAT",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "CDA0004B/22/04/096",
                "faktur_pajak_no": "010.004-22.73728719",
                "po_number": "4142242676",
                "date": "11-Apr-2022",
                "due_date": "11 May 2022",
                "subtotal": "441,040",
                "tax": "48,514",
                "total": "489,554",
            },
        ),
        (
            "10. PT. Dela Cemara Indah",
            [
                blk("PT. DELA CEMARA INDAH", 40, 20),
                blk("INVOICE", 400, 20),
                blk("Invoice No : K/DCI/04/22/0746", 580, 60),
                blk("Faktur Pajak No : 010.005-22.33725866", 580, 85),
                blk("Credit Term : 30Hari", 580, 110),
                blk("Kepada : PT. ASTRA DAIHATSU MOTOR", 40, 110),
                blk("Sub Total", 480, 380),
                blk("1,307,352", 700, 380),
                blk("PPN 11%", 480, 405),
                blk("143,809", 700, 405),
                blk("Grand Total", 480, 435),
                blk("1,451,161", 700, 435),
                blk("BEKASI, 07-Apr-2022", 600, 480),
                blk("Bank Mandiri A/C: 121-00-3773-777-6", 40, 510),
            ],
            {
                "merchant_or_header": "DELA CEMARA INDAH",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "K/DCI/04/22/0746",
                "faktur_pajak_no": "010.005-22.33725866",
                "payment_terms": "30Hari",
                "date": "07-Apr-2022",
                "subtotal": "1,307,352",
                "tax": "143,809",
                "total": "1,451,161",
                "bank_account": "121-00-3773-777-6",
            },
        ),
        (
            "11. PT Hitachi Astemo Bekasi Manufacturing",
            [
                blk("PT Hitachi Astemo Bekasi Manufacturing", 40, 20),
                blk("JL. Jababeka VI Kav. 28-36, Kawasan Industri Jababeka, Cikarang, Bekasi 17530, Indonesia", 40, 45),
                blk("SOLD TO", 40, 100, 160, 118),
                blk("Customer Name & Address", 40, 122, 240, 140),
                blk("ASTRA DAIHATSU MOTOR, PT", 40, 146, 280, 164),
                blk("JL. GAYA MOTOR III NO.5 SUNTER II SUNGAI BAMBU TANJUNG PRIOK", 40, 170),
                blk("No.", 620, 100, 680, 118),
                blk("CD2022001047", 620, 124, 760, 142),
                blk("Date", 780, 100, 840, 118),
                blk("25.04.2022", 780, 124, 890, 142),
                blk("Terms of Payment / Due Date", 580, 180, 820, 198),
                blk("Friday, June 10, 2022", 580, 204, 820, 222),
                blk("TOTAL AMOUNT", 460, 400),
                blk("80,616,060.00", 700, 400),
                blk("VAT 10%", 460, 425),
                blk("8,867,766.00", 700, 425),
                blk("STAMP DUTY", 460, 450),
                blk("0", 700, 450),
                blk("GRAND TOTAL", 460, 480),
                blk("89,483,826.00", 700, 480),
                blk("The Sum of", 40, 520),
                blk("Delapan Puluh Sembilan Juta Empat Ratus Delapan Puluh Tiga Ribu Delapan Ratus Dua Puluh Enam Rupiah", 40, 545),
            ],
            {
                "merchant_or_header": "Hitachi Astemo",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "CD2022001047",
                "date": "25.04.2022",
                "due_date": "June 10, 2022",
                "subtotal": "80,616,060.00",
                "tax": "8,867,766.00",
                "total": "89,483,826.00",
                "terbilang": "Delapan Puluh Sembilan Juta",
            },
        ),
        (
            "12. PT Inti Pantja Press Industri (IPPI)",
            [
                blk("PT Inti Pantja Press Industri", 40, 20),
                blk("Jl. Kaliabang No. 1, Pondok Ungu, Bekasi 17132", 40, 45),
                blk("INVOICE", 350, 70),
                blk("Kepada", 40, 110, 110, 128),
                blk("PT. ASTRA DAIHATSU MOTOR (IPPI)", 140, 110, 420, 128),
                blk("JL. GAYA MOTOR III NO. 5 SUNTER II", 140, 135, 420, 153),
                blk("No.", 580, 110, 620, 128),
                blk("9141023811", 720, 110, 840, 128),
                blk("Tanggal", 580, 135, 650, 153),
                blk("31-Mar-22", 720, 135, 840, 153),
                blk("Tgl. Jatuh Tempo", 580, 160, 700, 178),
                blk("1-May-22", 720, 160, 840, 178),
                blk("1 DV55713 BZ210-00 NT-0267=PANEL COWL TOP SIDE RH", 40, 240),
                blk("17 DV61661 BZ120-00 NT-0411=EXTENSION QTR PANEL TO UPR BACK", 40, 270),
                blk("Total", 480, 400),
                blk("48.390.820", 700, 400),
                blk("PPN 10%", 480, 425),
                blk("4.839.082", 700, 425),
                blk("GRAND TOTAL", 480, 455),
                blk("53.229.902", 700, 455),
                blk("Terbilang : # Lima puluh tiga juta dua ratus dua puluh sembilan ribu sembilan ratus dua rupiah #", 40, 500),
                blk("Bekasi, 31 Maret 2022", 620, 540),
            ],
            {
                "merchant_or_header": "Inti Pantja Press Industri",
                "buyer_name": "ASTRA DAIHATSU",
                "invoice_number": "9141023811",
                "date": "31-Mar-22",
                "due_date": "1-May-22",
                "subtotal": "48.390.820",
                "tax": "4.839.082",
                "total": "53.229.902",
                "terbilang": "Lima puluh tiga juta",
            },
        ),
    ]

    passed_vendors = 0
    total_checks = 0
    passed_checks = 0

    for name, blocks, expected in cases:
        res = parse_invoice_smart(blocks)
        f = res["fields"]
        mc = res["math_check"]
        failures = []
        for k, exp_sub in expected.items():
            total_checks += 1
            actual = str(f.get(k) or "")
            if exp_sub.lower() in actual.lower():
                passed_checks += 1
            else:
                failures.append(f"  FAIL {k}: expected substring '{exp_sub}', got '{actual}'")

        # Guard: never false-match part descriptions
        if "UPR BACK" in str(f.get("buyer_name") or "") or "SIDE RH" in str(f.get("payment_terms") or ""):
            failures.append("  FAIL false-match on automotive part description!")

        status = "PASS" if not failures else "FAIL"
        if not failures:
            passed_vendors += 1
        print(
            f"[{status}] {name:42s} | fields={res['detected_fields_count']:2d}/20 | "
            f"math={'OK' if mc.get('verified') else 'DIFF'} ({mc.get('formula', mc.get('note', ''))[:48]})"
        )
        for fl in failures:
            print(fl)

    print(f"\nSUMMARY: {passed_vendors}/{len(cases)} vendors 100% PASS | {passed_checks}/{total_checks} assertions passed")
    assert passed_vendors == len(cases), f"Expected all {len(cases)} vendors to pass, got {passed_vendors}"


if __name__ == "__main__":
    run_benchmark()
