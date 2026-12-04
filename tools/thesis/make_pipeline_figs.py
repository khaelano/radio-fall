"""Generate the pipeline diagrams as PowerPoint-friendly SVGs.

For WiFall and FallDeFi, writes a data-processing, an inference and a device-setup
diagram; for our squared-difference CNN (``sqdiff-cnn``) and principal-component
spectrum GRU (``pcspec-gru``), a data-processing and an inference diagram. Each comes
in light and dark variants (``*-dark``), in English and Indonesian (``*-id``). All
styling is inline presentation attributes and arrowheads are polygons, so PowerPoint's SVG
import keeps them. Backgrounds are transparent; the dark variant is for dark slides.

Usage:
    python3 tools/thesis/make_pipeline_figs.py docs/figures
"""

import sys
from pathlib import Path

FONT = "Arial, Helvetica, sans-serif"
BOX_H = 56
PALETTES = {
    "light": {
        "ink": "#17232b",
        "muted": "#5b6b75",
        "line": "#b9c6ce",
        "fill": "#f3f6f8",
        "accent": "#0d7468",
        "accent_soft": "#e3f2ef",
        "streams": ("#0d7468", "#b8622a", "#4b5ba6"),
        "pcb": "#2f7a52",
        "pcb_edge": "#1f5a3a",
        "chip": "#1c2a23",
        "gold": "#c79a2a",
    },
    "dark": {
        "ink": "#e3eaee",
        "muted": "#9aa9b2",
        "line": "#46575f",
        "fill": "#1f2a31",
        "accent": "#3fc7b4",
        "accent_soft": "#173a36",
        "streams": ("#3fc7b4", "#eea06a", "#93a3ea"),
        "pcb": "#2b6a49",
        "pcb_edge": "#5fae80",
        "chip": "#14201a",
        "gold": "#d8ad45",
    },
}
P = PALETTES["light"]
LANG = "en"
# English label -> Indonesian label; anything missing stays English.
INDONESIAN = {
    "Raw CSI packet": "Paket CSI mentah",
    "3×3 antennas × 30 subcarriers": "3×3 antena × 30 subcarrier",
    "Amplitude": "Amplitudo",
    "phase discarded": "fase dibuang",
    "Moving average": "Rata-rata bergerak",
    "weights m, m−1, …, 1": "bobot m, m−1, …, 1",
    "Mean over subcarriers": "Rata-rata subcarrier",
    "9 values per packet": "9 nilai per paket",
    "Keep all subcarriers": "Semua subcarrier",
    "270 values per packet": "270 nilai per paket",
    "2 s window": "Jendela 2 detik",
    "200 packets × 270": "200 paket × 270",
    "Detector input": "Masukan detektor",
    "9 smoothed time series": "9 deret waktu terhaluskan",
    "Features, version A": "Fitur versi A",
    "7 statistics per stream": "7 statistik per stream",
    "Features, version B": "Fitur versi B",
    "top 3 singular values (SVD)": "3 nilai singular teratas (SVD)",
    "Live CSI stream": "Aliran CSI langsung",
    "100 packets/s": "100 paket/detik",
    "Pre-process": "Praproses",
    "amplitude, smoothing": "amplitudo, penghalusan",
    "Activity detector": "Detektor aktivitas",
    "LOF, majority of 9": "LOF, mayoritas dari 9",
    "Resting profile": "Profil diam",
    "recorded at setup": "direkam saat penyiapan",
    "Activity?": "Aktivitas?",
    "yes": "ya",
    "no": "tidak",
    "Cut 2 s window": "Jendela 2 detik",
    "200 × 270 values": "200 × 270 nilai",
    "Extract features": "Ekstraksi fitur",
    "7 statistics or SVD": "7 statistik atau SVD",
    "Classifier": "Klasifikator",
    "SVM or random forest": "SVM atau random forest",
    "Fall?": "Jatuh?",
    "Fall alarm": "Alarm jatuh",
    "notify phone app": "kirim ke ponsel",
    "keep listening": "terus memantau",
    "not a fall: keep listening": "bukan jatuh: terus memantau",
    # FallDeFi
    "Raw CSI": "CSI mentah",
    "2×2 antennas × 30 subcarriers": "2×2 antena × 30 subcarrier",
    "Linear interpolation": "Interpolasi linear",
    "refill lost packets, 1000/s": "isi paket hilang, 1000/detik",
    "Wavelet denoising": "Denoising wavelet",
    "sym3, per subcarrier": "sym3, per subcarrier",
    "PCA per antenna pair": "PCA pasangan antena",
    "keep 95 % of variance": "simpan 95 % varians",
    "STFT spectrogram": "Spektrogram STFT",
    "512-sample Hamming window": "jendela Hamming 512 sampel",
    "Average spectrograms": "Rerata spektrogram",
    "over PCs and antenna pairs": "atas PC dan pasangan antena",
    "Noise threshold": "Ambang derau",
    "μ + kσ of noise above 250 Hz": "μ + kσ derau di atas 250 Hz",
    "Isolate main event": "Isolasi kejadian utama",
    "dilation, drop stray regions": "dilasi, buang region lepas",
    "Power burst curve": "Kurva power burst",
    "sum of 5–25 Hz per frame": "jumlah 5–25 Hz per frame",
    "Event interval": "Interval kejadian",
    "PBC above Σ noise threshold": "PBC di atas Σ ambang derau",
    "cleaned spectrogram, event frames only": "spektrogram bersih, hanya frame kejadian",
    "Features per event": "Fitur per kejadian",
    "Event duration": "Durasi kejadian",
    "seconds above threshold": "detik di atas ambang",
    "Spectral entropy": "Entropi spektral",
    "1–10 Hz band": "pita 1–10 Hz",
    "10–30 Hz band": "pita 10–30 Hz",
    "Fractal dimension": "Dimensi fraktal",
    "extreme-frequency curve": "kurva frekuensi ekstrem",
    "SVM input": "Masukan SVM",
    "4 values per event": "4 nilai per kejadian",
    "one row per detected event": "satu baris per kejadian terdeteksi",
    "1000 packets/s": "1000 paket/detik",
    "interpolate, denoise, PCA": "interpolasi, denoising, PCA",
    "Spectrogram": "Spektrogram",
    "STFT, average, clean-up": "STFT, rerata, pembersihan",
    "sum of 5–25 Hz": "jumlah 5–25 Hz",
    "calibrated per room": "dikalibrasi per ruangan",
    "Event?": "Kejadian?",
    "duration, entropy, fractal": "durasi, entropi, fraktal",
    "RBF SVM": "SVM RBF",
    # WiFall setup
    "desktop + Intel 5300 NIC": "desktop + NIC Intel 5300",
    "router, TP-LINK TL-WDR7500": "router TP-LINK TL-WDR7500",
    "Each link": "Setiap link",
    "3×3 MIMO, 802.11n, 5 GHz": "MIMO 3×3, 802.11n, 5 GHz",
    "9 antenna pairs": "9 pasangan antena",
    "× 30 subcarriers": "× 30 subcarrier",
    "line colour = AP antenna": "warna garis = antena AP",
    "forwarded": "diteruskan",
    "also MATLAB server": "sekaligus server MATLAB",
    # FallDeFi setup
    "Receiver laptop": "Laptop penerima",
    "Transmitter laptop": "Laptop pemancar",
    "Linux + Intel 5300 NIC": "Linux + NIC Intel 5300",
    "monitor mode, logs CSI": "mode monitor, merekam CSI",
    "injects packets in monitor mode": "menginjeksi paket dalam mode monitor",
    "in laptop": "di dalam laptop",
    "The link": "Link",
    "2×2 MIMO, 802.11n, 5.2 GHz": "MIMO 2×2, 802.11n, 5,2 GHz",
    "4 antenna pairs × 30 subcarriers": "4 pasangan antena × 30 subcarrier",
    "1000 packets/s of 100 bytes": "1000 paket/detik, 100 byte per paket",
    "10 s per activity": "10 detik per aktivitas",
    "line colour = transmit antenna": "warna garis = antena pemancar",
    "One link per room": "Satu link per ruangan",
    "Kitchen": "Dapur",
    "Corridor": "Koridor",
    "Bedrooms": "Kamar tidur",
    "Bathroom": "Kamar mandi",
    "4 m, line of sight, cluttered": "4 m, line of sight, banyak perabot",
    "9 m, line of sight, uncluttered": "9 m, line of sight, lapang",
    "7 m, no line of sight, cluttered": "7 m, tanpa line of sight, banyak perabot",
    "5 m, through one wall": "5 m, menembus satu dinding",
    "5 m, through two walls": "5 m, menembus dua dinding",
    # Our approaches
    "4 receivers × 245 subcarriers": "4 penerima × 245 subcarrier",
    "120 Hz grid, gaps kept": "grid 120 Hz, celah tetap",
    "Hampel filter": "Filter Hampel",
    "centred 0.5 s, 3 × MAD": "terpusat 0,5 detik, 3 × MAD",
    "Squared difference": "Selisih kuadrat",
    "consecutive samples, log1p": "sampel berurutan, log1p",
    "Standardize": "Standardisasi",
    "training mean and spread": "rerata dan sebaran data latih",
    "Add flags": "Tambah penanda",
    "validity, receiver presence": "validitas, kehadiran penerima",
    "4 s window": "Jendela 4 detik",
    "480 samples × 1964": "480 sampel × 1964",
    "CNN input": "Masukan CNN",
    "980 values + 984 flags": "980 nilai + 984 penanda",
    "every subcarrier kept": "semua subcarrier dipertahankan",
    "Signed difference": "Selisih bertanda",
    "consecutive samples": "sampel berurutan",
    "per subcarrier, training stats": "per subcarrier, statistik latih",
    "480 samples": "480 sampel",
    "Per receiver": "Per penerima",
    "computed in Rust when live": "dihitung di Rust saat live",
    "Interior subcarriers": "Subcarrier interior",
    "238 of 245, edges dropped": "238 dari 245, tepi dibuang",
    "PCA on the window": "PCA pada jendela",
    "5 leading components": "5 komponen utama",
    "STFT per component": "STFT per komponen",
    "64-sample Hann, hop 8": "Hann 64 sampel, hop 8",
    "Sum power, log": "Jumlah daya, log",
    "bins 1–32, 1.9–60 Hz": "bin 1–32, 1,9–60 Hz",
    "Combine receivers": "Gabung penerima",
    "mean, max per bin, share": "rerata, maks per bin, porsi",
    "GRU input": "Masukan GRU",
    "53 frames × 65 features": "53 frame × 65 fitur",
    "one frame every 67 ms": "satu frame tiap 67 ms",
    "4 receivers, 120 Hz": "4 penerima, 120 Hz",
    "Cut 4 s window": "Potong jendela 4 detik",
    "every 250 ms hop": "hop setiap 250 ms",
    "Coverage?": "Cakupan?",
    "≥ 70 % per receiver": "≥ 70 % per penerima",
    "Hampel, squared diff, log1p": "Hampel, selisih kuadrat, log1p",
    "Hampel, signed diff": "Hampel, selisih bertanda",
    "2 conv layers, mean pool": "2 lapis konvolusi, rerata",
    "PC spectrum": "Spektrum PC",
    "Rust: PCA, STFT, 53 × 65": "Rust: PCA, STFT, 53 × 65",
    "64 units, last + max": "64 unit, akhir + maks",
    "Threshold": "Ambang",
    "calibrated on 10 movements": "dikalibrasi dengan 10 gerakan",
    "Score ≥ t?": "Skor ≥ t?",
    "shown in csi-live": "ditampilkan di csi-live",
    "unknown: wait for next hop": "tidak diketahui: tunggu hop berikutnya",
    "not a fall: next hop": "bukan jatuh: hop berikutnya",
}
ARIA_ID = {
    "sqdiff-cnn-processing": (
        "Pemrosesan data pendekatan selisih kuadrat: CSI mentah dari empat penerima "
        "dengan 245 subcarrier menjadi amplitudo pada grid 120 Hz, difilter Hampel, "
        "diselisihkan antarsampel berurutan, dikuadratkan dan diberi log1p. Nilai "
        "distandardisasi dengan statistik data latih, digabung dengan penanda "
        "validitas dan kehadiran penerima, lalu dipotong menjadi jendela 4 detik "
        "berukuran 480 sampel × 1964 fitur sebagai masukan CNN."
    ),
    "pcspec-gru-processing": (
        "Pemrosesan data pendekatan spektrum komponen utama: CSI mentah dari empat "
        "penerima dengan 245 subcarrier menjadi amplitudo pada grid 120 Hz, difilter "
        "Hampel, diselisihkan antarsampel berurutan dengan tanda dipertahankan, "
        "distandardisasi per subcarrier dan dipotong menjadi jendela 4 detik. Per "
        "penerima, 238 subcarrier interior direduksi menjadi lima komponen utama "
        "jendela; setiap komponen melalui STFT dengan jendela Hann 64 sampel dan "
        "hop 8, dan daya yang dijumlahkan atas komponen disimpan sebagai log daya "
        "pada bin 1–32, 1,9–60 Hz. Rerata dan maksimum antarpenerima per bin serta "
        "porsi penerima menghasilkan 53 frame × 65 fitur sebagai masukan GRU. Tahap "
        "per penerima dihitung di Rust pada detektor live."
    ),
    "sqdiff-cnn-inference": (
        "Alur inferensi pendekatan selisih kuadrat: aliran langsung empat penerima "
        "pada 120 Hz dipotong menjadi jendela 4 detik setiap 250 ms. Jendela dengan "
        "cakupan penerima di bawah 70 % dinyatakan tidak diketahui. Selain itu, "
        "jendela dipraproses dengan filter Hampel, selisih kuadrat, log1p dan "
        "standardisasi, lalu dinilai CNN 1D melalui ONNX Runtime. Skor di atas ambang "
        "yang dikalibrasi dengan sepuluh gerakan bukan jatuh memicu alarm jatuh di "
        "csi-live; jika tidak, detektor menunggu hop berikutnya."
    ),
    "pcspec-gru-inference": (
        "Alur inferensi pendekatan spektrum komponen utama: aliran langsung empat "
        "penerima pada 120 Hz dipotong menjadi jendela 4 detik setiap 250 ms. Jendela "
        "dengan cakupan penerima di bawah 70 % dinyatakan tidak diketahui. Selain itu, "
        "jendela dipraproses dengan filter Hampel, selisih bertanda dan "
        "standardisasi; Rust menghitung spektrum komponen utama berukuran 53 × 65, "
        "lalu GRU melalui ONNX Runtime menilainya. Skor di atas ambang yang "
        "dikalibrasi dengan sepuluh gerakan bukan jatuh memicu alarm jatuh di "
        "csi-live; jika tidak, detektor menunggu hop berikutnya."
    ),
    "falldefi-processing": (
        "Pemrosesan data FallDeFi: CSI mentah diinterpolasi, di-denoise dengan wavelet, "
        "direduksi dengan PCA per pasangan antena, diubah menjadi spektrogram STFT lalu "
        "dirata-rata, diberi ambang derau, dan dibersihkan hingga tersisa kejadian utama. "
        "Kurva power burst, jumlah 5–25 Hz per frame, menandai interval kejadian saat "
        "melewati ambang derau terjumlah. Per kejadian dihitung empat fitur: durasi "
        "kejadian, entropi spektral 1–10 Hz dan 10–30 Hz dari spektrogram bersih, serta "
        "dimensi fraktal kurva frekuensi ekstrem. Empat nilai ini adalah masukan SVM."
    ),
    "falldefi-inference": (
        "Alur inferensi FallDeFi: aliran CSI langsung dipraproses dan diubah menjadi "
        "spektrogram serta kurva power burst. Jika kurva melewati ambang derau, fitur "
        "diekstraksi dan SVM RBF memutuskan apakah terjadi jatuh, yang memicu alarm; "
        "jika tidak, sistem terus memantau."
    ),
    "falldefi-setup": (
        "Konfigurasi perangkat FallDeFi: satu link MIMO 2×2 pada 5,2 GHz per ruangan. Di "
        "bawah, laptop pemancar Linux dengan kartu Intel 5300 menginjeksi 1000 paket per "
        "detik dalam mode monitor melalui dua antena eksternal; di atas, laptop penerima "
        "Linux dengan kartu Intel 5300 dan dua antena eksternal merekam CSI. Garis "
        "menghubungkan setiap antena pemancar ke setiap antena penerima, empat pasangan. "
        "Panel samping mencantumkan lima ruangan: dapur 4 m line of sight, koridor 9 m "
        "line of sight, lab 7 m tanpa line of sight, kamar tidur 5 m menembus satu "
        "dinding, dan kamar mandi 5 m menembus dua dinding."
    ),
    "wifall-processing": (
        "Pemrosesan data WiFall: CSI mentah menjadi amplitudo lalu dihaluskan dengan "
        "rata-rata bergerak, kemudian dibagi menjadi rata-rata 9 nilai untuk detektor "
        "aktivitas dan 270 nilai yang dipotong menjadi jendela 2 detik, tempat 7 statistik "
        "per stream atau 3 nilai singular teratas diekstraksi."
    ),
    "wifall-setup": (
        "Konfigurasi perangkat WiFall: dua link MIMO 3×3 pada 5 GHz. Setiap access point "
        "TP-LINK TL-WDR7500 dengan tiga antena dipasangkan dengan satu monitoring point, "
        "desktop dengan NIC Intel 5300 dan tiga antena, sehingga setiap link memiliki "
        "sembilan pasangan antena. Monitoring point 1 meneruskan CSI ke monitoring point 2, "
        "yang juga menjadi server MATLAB."
    ),
    "wifall-inference": (
        "Alur inferensi WiFall: aliran CSI langsung diproses lalu diperiksa detektor "
        "aktivitas terhadap profil diam. Tanpa aktivitas sistem terus memantau; dengan "
        "aktivitas jendela 2 detik dipotong, fitur diekstraksi, dan klasifikator "
        "memutuskan apakah terjadi jatuh, yang memicu alarm."
    ),
}


def t(text: str) -> str:
    """Return ``text`` in the current language."""
    return INDONESIAN.get(text, text) if LANG == "id" else text


def box(
    x: float,
    y: float,
    w: float,
    title: str,
    sub: str,
    kind: str = "plain",
    h: float = BOX_H,
) -> str:
    """Return a titled box; ``kind`` is ``plain``, ``out`` or ``side``."""
    fill, stroke, dash, width = P["fill"], P["line"], "", 1.3
    if kind == "out":
        fill, stroke, width = P["accent_soft"], P["accent"], 1.6
    if kind == "side":
        fill, dash = "none", ' stroke-dasharray="5 4"'
    cx = x + w / 2
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="7" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="{width}"{dash}/>'
        f'<text x="{cx}" y="{y + 24}" text-anchor="middle" font-family="{FONT}" '
        f'font-size="15" font-weight="bold" fill="{P["ink"]}">{t(title)}</text>'
        f'<text x="{cx}" y="{y + 43}" text-anchor="middle" font-family="{FONT}" '
        f'font-size="12.5" fill="{P["muted"]}">{t(sub)}</text>'
    )


def diamond(
    cx: float, cy: float, label_text: str, hw: float = 58, hh: float = 40
) -> str:
    """Return a decision diamond centred on (cx, cy)."""
    pts = f"{cx - hw},{cy} {cx},{cy - hh} {cx + hw},{cy} {cx},{cy + hh}"
    return (
        f'<polygon points="{pts}" fill="none" stroke="{P["ink"]}" stroke-width="1.4"/>'
        f'<text x="{cx}" y="{cy + 5}" text-anchor="middle" font-family="{FONT}" '
        f'font-size="14" font-weight="bold" fill="{P["ink"]}">{t(label_text)}</text>'
    )


def head(x: float, y: float, direction: str, color: str) -> str:
    """Return an arrowhead polygon whose tip is at (x, y)."""
    s, w = 9, 5
    pts = {
        "r": f"{x},{y} {x - s},{y - w} {x - s},{y + w}",
        "d": f"{x},{y} {x - w},{y - s} {x + w},{y - s}",
        "u": f"{x},{y} {x - w},{y + s} {x + w},{y + s}",
    }[direction]
    return f'<polygon points="{pts}" fill="{color}"/>'


def path(
    points: list[tuple[float, float]],
    direction: str | None = None,
    color: str | None = None,
    width: float = 1.5,
    dash: bool = False,
) -> str:
    """Return an orthogonal polyline; the arrowhead tip sits on the last point."""
    color = color or P["muted"]
    pts = list(points)
    tip = pts[-1]
    if direction:  # end the line under the arrowhead
        x, y = tip
        dx, dy = {"r": (-8, 0), "d": (0, -8), "u": (0, 8)}[direction]
        pts[-1] = (x + dx, y + dy)
    d = " ".join(f"{x},{y}" for x, y in pts)
    extra = ' stroke-dasharray="5 4"' if dash else ""
    out = f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{width}"{extra}/>'
    if direction:
        out += head(*tip, direction, color)
    return out


def label(
    x: float,
    y: float,
    text: str,
    anchor: str = "middle",
    color: str | None = None,
    bold: bool = False,
) -> str:
    """Return a small text label."""
    weight = ' font-weight="bold"' if bold else ""
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{FONT}" '
        f'font-size="12.5" fill="{color or P["muted"]}"{weight}>{t(text)}</text>'
    )


def svg(w: int, h: int, aria: str, body: list[str]) -> str:
    """Wrap drawn elements in a standalone SVG with a transparent background."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'width="{w}" height="{h}" role="img" aria-label="{aria}">'
        + "".join(body)
        + "</svg>\n"
    )


def wifall_processing() -> str:
    """Draw raw CSI to detector input and the two feature sets."""
    top, main = 30, 170
    mt, mm = top + BOX_H / 2, main + BOX_H / 2
    fa_y, fb_y = 128, 236
    body = [
        box(20, main, 180, "Raw CSI packet", "3×3 antennas × 30 subcarriers"),
        path([(200, mm), (238, mm)], "r"),
        box(240, main, 150, "Amplitude", "phase discarded"),
        path([(390, mm), (428, mm)], "r"),
        box(430, main, 170, "Moving average", "weights m, m−1, …, 1"),
        path([(600, mm), (620, mm), (620, mt), (648, mt)], "r"),
        path([(620, mm), (648, mm)], "r"),
        box(650, top, 190, "Mean over subcarriers", "9 values per packet"),
        box(650, main, 190, "Keep all subcarriers", "270 values per packet"),
        path([(840, mt), (1078, mt)], "r"),
        path([(840, mm), (878, mm)], "r"),
        box(880, main, 160, "2 s window", "200 packets × 270"),
        path([(1040, mm), (1058, mm), (1058, fa_y + 28), (1078, fa_y + 28)], "r"),
        path([(1058, mm), (1058, fb_y + 28), (1078, fb_y + 28)], "r"),
        box(1080, top, 220, "Detector input", "9 smoothed time series", "out"),
        box(1080, fa_y, 220, "Features, version A", "7 statistics per stream", "out"),
        box(
            1080, fb_y, 220, "Features, version B", "top 3 singular values (SVD)", "out"
        ),
    ]
    aria = (
        "WiFall data processing: raw CSI to amplitude to moving average, then a 9-value "
        "subcarrier mean for the activity detector and a 270-value stream cut into 2 s "
        "windows, from which either 7 statistics per stream or the top 3 singular values "
        "are extracted."
    )
    if LANG == "id":
        aria = ARIA_ID["wifall-processing"]
    return svg(1320, 310, aria, body)


def wifall_inference() -> str:
    """Draw the run-time decision flow from live CSI to the fall alarm."""
    y = 130
    my = y + BOX_H / 2
    d1x, d2x = 620, 1320
    body = [
        box(20, y, 150, "Live CSI stream", "100 packets/s"),
        path([(170, my), (198, my)], "r"),
        box(200, y, 150, "Pre-process", "amplitude, smoothing"),
        path([(350, my), (378, my)], "r"),
        box(380, y, 160, "Activity detector", "LOF, majority of 9"),
        box(380, 20, 160, "Resting profile", "recorded at setup", "side", h=50),
        path([(460, 70), (460, y)], "d", dash=True),
        path([(540, my), (d1x - 58, my)], "r"),
        diamond(d1x, my, "Activity?"),
        path([(d1x + 58, my), (718, my)], "r"),
        label(689, my - 8, "yes"),
        box(720, y, 150, "Cut 2 s window", "200 × 270 values"),
        path([(870, my), (898, my)], "r"),
        box(900, y, 150, "Extract features", "7 statistics or SVD"),
        path([(1050, my), (1078, my)], "r"),
        box(1080, y, 150, "Classifier", "SVM or random forest"),
        path([(1230, my), (d2x - 58, my)], "r"),
        diamond(d2x, my, "Fall?"),
        path([(d2x + 58, my), (1428, my)], "r", color=P["accent"], width=2),
        label(1399, my - 8, "yes", color=P["accent"], bold=True),
        box(1430, y, 130, "Fall alarm", "notify phone app", "out"),
        path([(d1x, my + 40), (d1x, 250), (110, 250), (110, y + BOX_H)], "u"),
        label(d1x + 8, 234, "no", anchor="start"),
        label(360, 244, "keep listening"),
        path([(d2x, my + 40), (d2x, 282), (70, 282), (70, y + BOX_H)], "u"),
        label(d2x + 8, 234, "no", anchor="start"),
        label(700, 276, "not a fall: keep listening"),
    ]
    aria = (
        "WiFall inference flow: the live CSI stream is pre-processed and checked by an "
        "activity detector against a resting profile. Without activity it keeps listening; "
        "with activity a 2 s window is cut, features are extracted and a classifier decides "
        "whether it is a fall, which raises an alarm."
    )
    if LANG == "id":
        aria = ARIA_ID["wifall-inference"]
    return svg(1580, 300, aria, body)


def rect(
    x: float,
    y: float,
    w: float,
    h: float,
    fill: str,
    stroke: str = "none",
    rx: float = 0,
    width: float = 1.3,
) -> str:
    """Return a rectangle element."""
    return (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="{width}"/>'
    )


def text(
    x: float,
    y: float,
    value: str,
    size: float = 12.5,
    color: str | None = None,
    bold: bool = False,
    anchor: str = "middle",
) -> str:
    """Return a text element in the current language."""
    weight = ' font-weight="bold"' if bold else ""
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{FONT}" '
        f'font-size="{size}" fill="{color or P["muted"]}"{weight}>{t(value)}</text>'
    )


def rubber_duck(x: float, base: float, direction: int, tip: str) -> str:
    """Return a hinged rubber-duck antenna; ``direction`` is -1 for up, 1 for down."""
    length, tip_len = 66, 18
    end = base + direction * length
    top, bottom = sorted((base + direction * 9, end))
    tip_y = end - tip_len if direction > 0 else end
    return (
        rect(x - 6, min(base, base + direction * 9), 12, 9, P["line"], P["ink"], 2, 1)
        + rect(x - 4.5, top, 9, bottom - top, P["ink"], rx=4.5)
        + rect(x - 4.5, tip_y, 9, tip_len, tip, rx=4.5)
    )


def router(ax: float, y: float) -> str:
    """Return a front-view router whose body top is at ``y``, antennas up."""
    out = [rect(ax - 105, y, 210, 46, P["fill"], P["ink"], 10, 1.6)]
    out += [rect(ax - 78 + 14 * i, y + 30, 8, 5, P["accent"], rx=2.5) for i in range(5)]
    out.append(rect(ax + 20, y + 30, 62, 5, P["line"], rx=2.5))
    out += [rect(ax + dx, y + 46, 22, 6, P["ink"], rx=2) for dx in (-90, 68)]
    for i, dx in enumerate((-60, 0, 60)):
        out.append(rubber_duck(ax + dx, y, -1, P["streams"][i]))
        out.append(text(ax + dx + 13, y - 4, str(i + 1), 11, anchor="start"))
    return "".join(out)


def desktop(ax: float, y: float) -> str:
    """Return a monitor and tower whose tops are near ``y``."""
    out = [
        rect(ax - 78, y + 4, 86, 58, P["fill"], P["ink"], 5, 1.6),
        rect(ax - 72, y + 10, 74, 46, P["accent_soft"], rx=2),
        rect(ax - 40, y + 62, 10, 10, P["ink"]),
        rect(ax - 56, y + 72, 42, 5, P["ink"], rx=2),
        rect(ax + 22, y, 40, 78, P["fill"], P["ink"], 4, 1.6),
    ]
    out += [rect(ax + 28, y + 10 + 9 * i, 28, 4, P["line"], rx=1.5) for i in range(2)]
    out.append(f'<circle cx="{ax + 42}" cy="{y + 62}" r="3.5" fill="{P["accent"]}"/>')
    return "".join(out)


def nic(ax: float, y: float) -> str:
    """Return a PCIe Wi-Fi card whose edge fingers are at ``y``, antennas down."""
    out = [rect(ax - 100 + 4 + 15 * i, y, 9, 8, P["gold"], rx=1) for i in range(5)]
    out += [rect(ax - 100 + 96 + 15 * i, y, 9, 8, P["gold"], rx=1) for i in range(6)]
    out += [
        rect(ax - 100, y + 8, 200, 54, P["pcb"], P["pcb_edge"], 5, 1.4),
        rect(ax - 112, y + 2, 12, 66, P["line"], P["ink"], 2, 1.2),
        rect(ax - 82, y + 20, 34, 30, P["chip"], rx=3),
        text(ax + 22, y + 39, "Intel 5300", 12.5, "#ffffff", True),
    ]
    for i, dx in enumerate((-60, 0, 60)):
        out.append(rect(ax + dx - 7, y + 62, 14, 8, P["gold"], rx=1.5))
        out.append(rubber_duck(ax + dx, y + 70, 1, P["ink"]))
        out.append(text(ax + dx + 13, y + 84, str(i + 1), 11, anchor="start"))
    return "".join(out)


def wifall_setup() -> str:
    """Draw WiFall's two 3×3 links as columns: routers below, CSI desktops above."""
    w, h = 840, 900
    axes = (235, 605)
    mp_top, card_y, ap_body = 34, 230, 744
    rx_tip, tx_tip = card_y + 70 + 66, ap_body - 66
    body = []
    for link, ax in enumerate(axes, start=1):
        server = link == 2
        frame_stroke = P["accent"] if server else P["line"]
        body.append(
            rect(
                ax - 140,
                mp_top,
                280,
                rx_tip - mp_top + 14,
                "none",
                frame_stroke,
                12,
                1.8 if server else 1.2,
            )
        )
        body.append(
            text(ax, mp_top + 26, f"Monitoring point {link}", 15, P["ink"], True)
        )
        body.append(text(ax, mp_top + 45, "desktop + Intel 5300 NIC"))
        if server:
            body.append(
                text(ax, mp_top + 63, "also MATLAB server", 12.5, P["accent"], True)
            )
        body.append(desktop(ax - 10, mp_top + 78))
        tower_x = ax - 10 + 42
        body.append(path([(tower_x, mp_top + 156), (tower_x, card_y)], color=P["ink"]))
        body.append(
            text(
                tower_x + 8, (mp_top + 156 + card_y) / 2 + 4, "PCIe", 11, anchor="start"
            )
        )
        body.append(nic(ax, card_y))
        for i in range(3):
            for j in range(3):
                body.append(
                    f'<line x1="{ax + (i - 1) * 60}" y1="{tx_tip}" '
                    f'x2="{ax + (j - 1) * 60}" y2="{rx_tip}" '
                    f'stroke="{P["streams"][i]}" stroke-width="1.6" '
                    f'stroke-opacity="0.85"/>'
                )
        body.append(
            rect(
                ax - 140,
                tx_tip - 14,
                280,
                h - 20 - (tx_tip - 14),
                "none",
                P["line"],
                12,
                1.2,
            )
        )
        body.append(router(ax, ap_body))
        body.append(text(ax, ap_body + 82, f"Access point {link}", 15, P["ink"], True))
        body.append(text(ax, ap_body + 101, "router, TP-LINK TL-WDR7500"))
        side = ax - 100 if link == 1 else ax + 100
        body.append(
            text(
                side,
                (rx_tip + tx_tip) / 2 + 5,
                f"Link {link}",
                15,
                P["ink"],
                True,
                "end" if link == 1 else "start",
            )
        )
    mid = sum(axes) / 2
    block = [
        ("Each link", P["ink"], True),
        ("3×3 MIMO, 802.11n, 5 GHz", None, False),
        ("9 antenna pairs", None, False),
        ("× 30 subcarriers", None, False),
        ("100 packets/s", None, False),
        ("line colour = AP antenna", None, False),
    ]
    top = (rx_tip + tx_tip) / 2 - 50
    for k, (value, color, bold) in enumerate(block):
        body.append(text(mid, top + 20 * k, value, 13.5 if bold else 12.5, color, bold))
    arrow_y = mp_top + 114
    body.append(
        path([(axes[0] + 75, arrow_y), (axes[1] - 92, arrow_y)], "r", dash=True)
    )
    body.append(text(mid, arrow_y - 30, "CSI", 12.5))
    body.append(text(mid, arrow_y - 13, "forwarded", 12.5))
    aria = (
        "WiFall device configuration in two columns, one per 3×3 MIMO link at 5 GHz. "
        "At the bottom of each column a TP-LINK TL-WDR7500 router acts as access point "
        "with three upward antennas; at the top a desktop with an Intel 5300 PCIe card "
        "and three downward antennas acts as monitoring point. Lines join every router "
        "antenna to every card antenna, nine pairs per link. Monitoring point 1 forwards "
        "its CSI to monitoring point 2, which also runs the MATLAB server."
    )
    if LANG == "id":
        aria = ARIA_ID["wifall-setup"]
    return svg(w, h, aria, body)


def laptop(cx: float, y: float) -> str:
    """Return an open laptop whose screen top is at ``y``."""
    base = (
        f"{cx - 82},{y + 84} {cx + 82},{y + 84} {cx + 94},{y + 97} {cx - 94},{y + 97}"
    )
    return (
        rect(cx - 70, y, 140, 84, P["fill"], P["ink"], 6, 1.6)
        + rect(cx - 62, y + 7, 124, 68, P["accent_soft"], rx=2)
        + f'<polygon points="{base}" fill="{P["fill"]}" stroke="{P["ink"]}" '
        f'stroke-width="1.6" stroke-linejoin="round"/>'
        + rect(cx - 16, y + 89, 32, 3, P["line"], rx=1.5)
    )


def mini_card(x: float, y: float, ports_down: bool) -> tuple[str, list[float]]:
    """Return a mini-PCIe Wi-Fi card and the x of its two antenna ports."""
    port_y = y + 38 if ports_down else y
    ports = [x + 44, x + 62]
    out = [rect(x - 6, y + 6 + 7 * i, 6, 4, P["gold"], rx=1) for i in range(4)]
    out += [
        rect(x, y, 76, 38, P["pcb"], P["pcb_edge"], 4, 1.3),
        text(x + 20, y + 23, "5300", 11, "#ffffff", True),
    ]
    out += [
        f'<circle cx="{px}" cy="{port_y}" r="4" fill="{P["gold"]}" '
        f'stroke="{P["chip"]}" stroke-width="1"/>'
        for px in ports
    ]
    return "".join(out), ports


def falldefi_setup() -> str:
    """Draw FallDeFi's single 2×2 laptop link: transmitter below, receiver above."""
    w, h = 720, 880
    ax = 210
    mounts = (ax - 50, ax + 50)
    rx_top, rx_mount, tx_mount, tx_top = 30, 240, 636, 556
    rx_tip, tx_tip = rx_mount + 8 + 66, tx_mount - 66
    body = [
        rect(ax - 150, rx_top, 300, rx_tip + 14 - rx_top, "none", P["accent"], 12, 1.8),
        text(ax, rx_top + 26, "Receiver laptop", 15, P["ink"], True),
        text(ax, rx_top + 45, "Linux + Intel 5300 NIC"),
        text(ax, rx_top + 63, "monitor mode, logs CSI", 12.5, P["accent"], True),
        laptop(ax - 45, rx_top + 82),
    ]
    card, ports = mini_card(ax + 60, rx_top + 110, ports_down=True)
    body.append(card)
    body.append(path([(ax + 27, rx_top + 129), (ax + 54, rx_top + 129)], dash=True))
    body.append(text(ax + 98, rx_top + 104, "in laptop", 11))
    for k, (px, mx) in enumerate(zip(ports, mounts)):
        turn = rx_top + 190 + 10 * k
        body.append(
            path(
                [(px, rx_top + 152), (px, turn), (mx, turn), (mx, rx_mount)],
                color=P["ink"],
                width=1.3,
            )
        )
    for i, mx in enumerate(mounts):
        body.append(rect(mx - 7, rx_mount, 14, 8, P["line"], P["ink"], 2, 1))
        body.append(rubber_duck(mx, rx_mount + 8, 1, P["ink"]))
        body.append(text(mx + 13, rx_mount + 26, str(i + 1), 11, anchor="start"))
    for i, tx in enumerate(mounts):
        for rx in mounts:
            body.append(
                f'<line x1="{tx}" y1="{tx_tip}" x2="{rx}" y2="{rx_tip}" '
                f'stroke="{P["streams"][i]}" stroke-width="1.6" stroke-opacity="0.85"/>'
            )
    body.append(
        text(ax - 75, (rx_tip + tx_tip) / 2 + 5, "Link", 15, P["ink"], True, "end")
    )
    body.append(
        rect(ax - 150, tx_top, 300, h - 20 - tx_top, "none", P["line"], 12, 1.2)
    )
    for i, mx in enumerate(mounts):
        body.append(rect(mx - 7, tx_mount, 14, 8, P["line"], P["ink"], 2, 1))
        body.append(rubber_duck(mx, tx_mount, -1, P["streams"][i]))
        body.append(text(mx + 13, tx_mount - 4, str(i + 1), 11, anchor="start"))
    card_y = tx_mount + 58
    card, ports = mini_card(ax + 60, card_y, ports_down=False)
    for k, (px, mx) in enumerate(zip(ports, mounts)):
        turn = tx_mount + 30 - 10 * k
        body.append(
            path(
                [(mx, tx_mount + 8), (mx, turn), (px, turn), (px, card_y)],
                color=P["ink"],
                width=1.3,
            )
        )
    body.append(card)
    body.append(laptop(ax - 45, tx_mount + 44))
    body.append(path([(ax + 27, card_y + 19), (ax + 54, card_y + 19)], dash=True))
    body.append(text(ax + 98, card_y + 54, "in laptop", 11))
    body.append(text(ax, h - 72, "Transmitter laptop", 15, P["ink"], True))
    body.append(text(ax, h - 53, "Linux + Intel 5300 NIC"))
    body.append(text(ax, h - 35, "injects packets in monitor mode"))
    px0 = 420
    info = [
        ("The link", P["ink"], True),
        ("2×2 MIMO, 802.11n, 5.2 GHz", None, False),
        ("4 antenna pairs × 30 subcarriers", None, False),
        ("1000 packets/s of 100 bytes", None, False),
        ("10 s per activity", None, False),
        ("line colour = transmit antenna", None, False),
    ]
    body.append(
        rect(px0 - 20, rx_top, 300, 30 + 20 * len(info), "none", P["line"], 12, 1.2)
    )
    top = rx_top + 26
    for k, (value, color, bold) in enumerate(info):
        body.append(
            text(px0, top + 20 * k, value, 13.5 if bold else 12.5, color, bold, "start")
        )
    rooms = [
        ("Kitchen", "4 m, line of sight, cluttered"),
        ("Corridor", "9 m, line of sight, uncluttered"),
        ("Lab", "7 m, no line of sight, cluttered"),
        ("Bedrooms", "5 m, through one wall"),
        ("Bathroom", "5 m, through two walls"),
    ]
    panel_y = tx_top
    body.append(
        rect(px0 - 20, panel_y, 300, 50 + 38 * len(rooms), "none", P["line"], 12, 1.2)
    )
    body.append(
        text(px0, panel_y + 26, "One link per room", 13.5, P["ink"], True, "start")
    )
    for k, (room, desc) in enumerate(rooms):
        y = panel_y + 52 + 38 * k
        body.append(text(px0, y, room, 12.5, P["ink"], True, "start"))
        body.append(text(px0, y + 17, desc, 12.5, None, False, "start"))
    aria = (
        "FallDeFi device configuration: one 2×2 MIMO link at 5.2 GHz per room. At the "
        "bottom a Linux transmitter laptop with an Intel 5300 card injects 1000 packets "
        "per second in monitor mode through two external antennas; at the top a Linux "
        "receiver laptop with an Intel 5300 card and two external antennas logs CSI. "
        "Lines join every transmit antenna to every receive antenna, four pairs. A side "
        "panel lists the five rooms: kitchen 4 m line of sight, corridor 9 m line of "
        "sight, lab 7 m without line of sight, bedrooms 5 m through one wall and "
        "bathroom 5 m through two walls."
    )
    if LANG == "id":
        aria = ARIA_ID["falldefi-setup"]
    return svg(w, h, aria, body)


def falldefi_processing() -> str:
    """Draw FallDeFi's raw CSI to power burst curve and cleaned spectrogram."""
    r1, r2, fb_y = 30, 150, 460
    m1, m2 = r1 + BOX_H / 2, r2 + BOX_H / 2
    steps = [
        ("Raw CSI", "2×2 antennas × 30 subcarriers"),
        ("Linear interpolation", "refill lost packets, 1000/s"),
        ("Wavelet denoising", "sym3, per subcarrier"),
        ("PCA per antenna pair", "keep 95 % of variance"),
        ("STFT spectrogram", "512-sample Hamming window"),
        ("Average spectrograms", "over PCs and antenna pairs"),
    ]
    w, step = 190, 220
    body = []
    for i, (title, sub) in enumerate(steps):
        x = 20 + i * step
        body.append(box(x, r1, w, title, sub))
        if i:
            body.append(path([(x - step + w, m1), (x - 2, m1)], "r"))
    last_cx = 20 + 5 * step + w / 2
    gx, gy, gw, gh = 910, 136, 250, 304  # "features per event" group frame
    features = [
        ("Event duration", "seconds above threshold"),
        ("Spectral entropy", "1–10 Hz band"),
        ("Spectral entropy", "10–30 Hz band"),
        ("Fractal dimension", "extreme-frequency curve"),
    ]
    body += [
        # wrap to the second row
        path([(last_cx, r1 + BOX_H), (last_cx, 118), (115, 118), (115, r2)], "d"),
        box(20, r2, 190, "Noise threshold", "μ + kσ of noise above 250 Hz"),
        path([(210, m2), (238, m2)], "r"),
        box(240, r2, 190, "Isolate main event", "dilation, drop stray regions"),
        path([(430, m2), (458, m2)], "r"),
        box(460, r2, 180, "Power burst curve", "sum of 5–25 Hz per frame"),
        path([(640, m2), (668, m2)], "r"),
        box(670, r2, 200, "Event interval", "PBC above Σ noise threshold"),
        path([(870, m2), (gx - 2, m2)], "r"),
        # the cleaned spectrogram, cut to the event's frames, feeds the features
        path(
            [
                (335, r2 + BOX_H),
                (335, fb_y),
                (gx + gw / 2, fb_y),
                (gx + gw / 2, gy + gh),
            ],
            "u",
            dash=True,
        ),
        label(640, fb_y - 8, "cleaned spectrogram, event frames only"),
        (
            f'<rect x="{gx}" y="{gy}" width="{gw}" height="{gh}" rx="10" fill="none" '
            f'stroke="{P["accent"]}" stroke-width="1.4" stroke-dasharray="5 4"/>'
        ),
        text(gx + gw / 2, gy + 22, "Features per event", 14, P["ink"], True),
    ]
    for i, (title, sub) in enumerate(features):
        body.append(box(gx + 20, gy + 36 + i * 66, gw - 40, title, sub))
    out_y = gy + gh / 2
    body += [
        path([(gx + gw, out_y), (1198, out_y)], "r"),
        box(1200, out_y - BOX_H / 2, 190, "SVM input", "4 values per event", "out"),
        label(1295, out_y + BOX_H / 2 + 20, "one row per detected event"),
    ]
    aria = (
        "FallDeFi data processing: raw CSI is interpolated, wavelet-denoised, reduced by "
        "PCA per antenna pair, turned into STFT spectrograms that are averaged, "
        "thresholded against noise and cleaned to the main event. The power burst curve, "
        "the 5–25 Hz sum per frame, marks the event interval where it exceeds the summed "
        "noise threshold. Per event, four features are computed: event duration, spectral "
        "entropy in 1–10 Hz and 10–30 Hz from the cleaned spectrogram, and the fractal "
        "dimension of the extreme-frequency curve. These four values are the SVM input."
    )
    if LANG == "id":
        aria = ARIA_ID["falldefi-processing"]
    return svg(1410, 470, aria, body)


def falldefi_inference() -> str:
    """Draw FallDeFi's run-time decision flow from live CSI to the fall alarm."""
    y = 130
    my = y + BOX_H / 2
    d1x, d2x = 878, 1424
    body = [
        box(20, y, 170, "Live CSI stream", "1000 packets/s"),
        path([(190, my), (218, my)], "r"),
        box(220, y, 170, "Pre-process", "interpolate, denoise, PCA"),
        path([(390, my), (418, my)], "r"),
        box(420, y, 170, "Spectrogram", "STFT, average, clean-up"),
        path([(590, my), (618, my)], "r"),
        box(620, y, 170, "Power burst curve", "sum of 5–25 Hz"),
        path([(790, my), (d1x - 58, my)], "r"),
        box(d1x - 80, 20, 160, "Noise threshold", "calibrated per room", "side", h=50),
        path([(d1x, 70), (d1x, my - 40)], "d", dash=True),
        diamond(d1x, my, "Event?"),
        path([(d1x + 58, my), (964, my)], "r"),
        label(949, my - 8, "yes"),
        box(966, y, 170, "Extract features", "duration, entropy, fractal"),
        path([(1136, my), (1164, my)], "r"),
        box(1166, y, 170, "Classifier", "RBF SVM"),
        path([(1336, my), (d2x - 58, my)], "r"),
        diamond(d2x, my, "Fall?"),
        path([(d2x + 58, my), (1528, my)], "r", color=P["accent"], width=2),
        label(1505, my - 8, "yes", color=P["accent"], bold=True),
        box(1530, y, 130, "Fall alarm", "notify phone app", "out"),
        path([(d1x, my + 40), (d1x, 250), (110, 250), (110, y + BOX_H)], "u"),
        label(d1x + 8, 234, "no", anchor="start"),
        label(480, 244, "keep listening"),
        path([(d2x, my + 40), (d2x, 282), (70, 282), (70, y + BOX_H)], "u"),
        label(d2x + 8, 234, "no", anchor="start"),
        label(780, 276, "not a fall: keep listening"),
    ]
    aria = (
        "FallDeFi inference flow: the live CSI stream is pre-processed into a spectrogram "
        "and a power burst curve. When the curve crosses the noise threshold, features "
        "are extracted and an RBF SVM decides whether it is a fall, which raises an "
        "alarm; otherwise it keeps listening."
    )
    if LANG == "id":
        aria = ARIA_ID["falldefi-inference"]
    return svg(1680, 300, aria, body)


def chain(
    x0: float, y: float, steps: list[tuple[str, str]], w: float, step: float
) -> list[str]:
    """Return a left-to-right row of boxes joined by arrows."""
    my = y + BOX_H / 2
    out = []
    for i, (title, sub) in enumerate(steps):
        x = x0 + i * step
        if i:
            out.append(path([(x - step + w, my), (x - 2, my)], "r"))
        out.append(box(x, y, w, title, sub))
    return out


def wrap(x_from: float, y_from: float, x_to: float, y_to: float) -> str:
    """Return the arrow that wraps from one row's last box to the next row."""
    mid = (y_from + y_to) / 2
    return path([(x_from, y_from), (x_from, mid), (x_to, mid), (x_to, y_to)], "d")


def sqdiff_cnn_processing() -> str:
    """Draw raw CSI to the CNN input of the squared-difference approach."""
    r1, r2 = 30, 150
    w, step = 200, 230
    row1 = [
        ("Raw CSI", "4 receivers × 245 subcarriers"),
        ("Amplitude", "120 Hz grid, gaps kept"),
        ("Hampel filter", "centred 0.5 s, 3 × MAD"),
        ("Squared difference", "consecutive samples, log1p"),
    ]
    m2 = r2 + BOX_H / 2
    body = chain(20, r1, row1, w, step)
    body += [
        wrap(20 + 3 * step + w / 2, r1 + BOX_H, 20 + w / 2, r2),
        box(20, r2, w, "Standardize", "training mean and spread"),
        path([(20 + w, m2), (20 + step - 2, m2)], "r"),
        box(20 + step, r2, w, "Add flags", "validity, receiver presence"),
        path([(20 + step + w, m2), (20 + 2 * step - 2, m2)], "r"),
        box(20 + 2 * step, r2, w, "4 s window", "480 samples × 1964"),
        path([(20 + 2 * step + w, m2), (20 + 3 * step - 2, m2)], "r"),
        box(20 + 3 * step, r2, w, "CNN input", "980 values + 984 flags", "out"),
        label(20 + 3 * step + w / 2, r2 + BOX_H + 20, "every subcarrier kept"),
    ]
    aria = (
        "Data processing of the squared-difference approach: raw CSI from four "
        "receivers with 245 subcarriers each becomes amplitude on a 120 Hz grid, is "
        "Hampel-filtered, differenced between consecutive samples, squared and passed "
        "through log1p. The values are standardized with the training statistics, "
        "joined by validity and receiver-presence flags and cut into 4 s windows of "
        "480 samples by 1964 features, which are the CNN input."
    )
    if LANG == "id":
        aria = ARIA_ID["sqdiff-cnn-processing"]
    return svg(20 + 3 * step + w + 20, 250, aria, body)


def pcspec_gru_processing() -> str:
    """Draw raw CSI to the GRU input of the principal-component spectrum approach."""
    r1, r2 = 30, 190
    w, step = 190, 218
    row1 = [
        ("Raw CSI", "4 receivers × 245 subcarriers"),
        ("Amplitude", "120 Hz grid, gaps kept"),
        ("Hampel filter", "centred 0.5 s, 3 × MAD"),
        ("Signed difference", "consecutive samples"),
        ("Standardize", "per subcarrier, training stats"),
        ("4 s window", "480 samples"),
    ]
    body = chain(20, r1, row1, w, step)
    gx, gy, gw, gh = 20, r2 - 40, 4 * step - 28 + 40, BOX_H + 60
    inner = [
        ("Interior subcarriers", "238 of 245, edges dropped"),
        ("PCA on the window", "5 leading components"),
        ("STFT per component", "64-sample Hann, hop 8"),
        ("Sum power, log", "bins 1–32, 1.9–60 Hz"),
    ]
    m2 = r2 + BOX_H / 2
    body += [
        wrap(20 + 5 * step + w / 2, r1 + BOX_H, gx + 20 + w / 2, r2),
        (
            f'<rect x="{gx}" y="{gy}" width="{gw}" height="{gh}" rx="10" fill="none" '
            f'stroke="{P["accent"]}" stroke-width="1.4" stroke-dasharray="5 4"/>'
        ),
        text(gx + 14, gy + 22, "Per receiver", 14, P["ink"], True, "start"),
        text(
            gx + gw - 14,
            gy + 22,
            "computed in Rust when live",
            12.5,
            P["accent"],
            True,
            "end",
        ),
    ]
    body += chain(gx + 20, r2, inner, w, step)
    cx = gx + gw + 30
    body += [
        path([(gx + 20 + 3 * step + w, m2), (cx - 2, m2)], "r"),
        box(cx, r2, w, "Combine receivers", "mean, max per bin, share"),
        path([(cx + w, m2), (cx + w + 26, m2)], "r"),
        box(cx + w + 28, r2, 200, "GRU input", "53 frames × 65 features", "out"),
        label(cx + w + 128, r2 + BOX_H + 20, "one frame every 67 ms"),
    ]
    aria = (
        "Data processing of the principal-component spectrum approach: raw CSI from "
        "four receivers with 245 subcarriers each becomes amplitude on a 120 Hz grid, "
        "is Hampel-filtered, differenced between consecutive samples with the sign "
        "kept, standardized per subcarrier and cut into 4 s windows. Per receiver, "
        "the 238 interior subcarriers are reduced to the window's five leading "
        "principal components; each component passes through an STFT with a "
        "64-sample Hann window and hop 8, and the power summed over components is "
        "kept as log power in bins 1 to 32, 1.9 to 60 Hz. The mean and maximum over "
        "receivers per bin and the share of receivers give 53 frames by 65 features, "
        "the GRU input. The per-receiver stage runs in Rust in the live detector."
    )
    if LANG == "id":
        aria = ARIA_ID["pcspec-gru-processing"]
    return svg(int(cx + w + 28 + 200 + 20), gy + gh + 20, aria, body)


def ours_inference(prep: str, stages: list[tuple[str, str]], aria: str) -> str:
    """Draw the live detector's decision flow; ``stages`` follow pre-processing."""
    y = 130
    my = y + BOX_H / 2
    w, gap = 200, 30
    body = [
        box(20, y, w, "Live CSI stream", "4 receivers, 120 Hz"),
        path([(20 + w, my), (20 + w + gap - 2, my)], "r"),
        box(20 + w + gap, y, w, "Cut 4 s window", "every 250 ms hop"),
    ]
    d1x = 20 + 2 * w + 2 * gap + 58
    body += [
        path([(20 + 2 * w + gap, my), (d1x - 58, my)], "r"),
        diamond(d1x, my, "Coverage?"),
        label(d1x, my - 50, "≥ 70 % per receiver"),
        label(d1x + 58 + 15, my - 8, "yes"),
    ]
    x = d1x + 58 + gap
    body.append(path([(d1x + 58, my), (x - 2, my)], "r"))
    body.append(box(x, y, w, "Pre-process", prep))
    for title, sub in stages:
        body.append(path([(x + w, my), (x + w + gap - 2, my)], "r"))
        x += w + gap
        body.append(box(x, y, w, title, sub))
    d2x = x + w + gap + 58
    out_x = d2x + 58 + gap + 4
    body += [
        path([(x + w, my), (d2x - 58, my)], "r"),
        box(d2x - 90, 20, 180, "Threshold", "calibrated on 10 movements", "side", 50),
        path([(d2x, 70), (d2x, my - 40)], "d", dash=True),
        diamond(d2x, my, "Score ≥ t?", hw=62),
        path([(d2x + 62, my), (out_x - 2, my)], "r", color=P["accent"], width=2),
        label(d2x + 62 + 15, my - 8, "yes", color=P["accent"], bold=True),
        box(out_x, y, 160, "Fall alarm", "shown in csi-live", "out"),
        path([(d1x, my + 40), (d1x, 250), (110, 250), (110, y + BOX_H)], "u"),
        label(d1x + 8, 234, "no", anchor="start"),
        label((110 + d1x) / 2, 244, "unknown: wait for next hop"),
        path([(d2x, my + 40), (d2x, 282), (70, 282), (70, y + BOX_H)], "u"),
        label(d2x + 8, 234, "no", anchor="start"),
        label((d1x + d2x) / 2, 276, "not a fall: next hop"),
    ]
    return svg(int(out_x + 160 + 20), 300, aria, body)


def sqdiff_cnn_inference() -> str:
    """Draw the squared-difference CNN's run-time flow."""
    aria = (
        "Inference flow of the squared-difference approach: the live stream of four "
        "receivers at 120 Hz is cut into a 4 s window every 250 ms. Windows where a "
        "receiver covers less than 70 % are unknown. Otherwise the window is "
        "pre-processed with the Hampel filter, squared difference, log1p and "
        "standardization, and a 1D CNN run by ONNX Runtime scores it. A score at or "
        "above the threshold calibrated on ten non-fall movements raises a fall "
        "alarm in csi-live; otherwise the detector waits for the next hop."
    )
    if LANG == "id":
        aria = ARIA_ID["sqdiff-cnn-inference"]
    stages = [("1D CNN", "2 conv layers, mean pool")]
    return ours_inference("Hampel, squared diff, log1p", stages, aria)


def pcspec_gru_inference() -> str:
    """Draw the principal-component spectrum GRU's run-time flow."""
    aria = (
        "Inference flow of the principal-component spectrum approach: the live stream "
        "of four receivers at 120 Hz is cut into a 4 s window every 250 ms. Windows "
        "where a receiver covers less than 70 % are unknown. Otherwise the window is "
        "pre-processed with the Hampel filter, signed difference and "
        "standardization; Rust computes the principal-component spectrum, 53 by 65 "
        "features, and a GRU run by ONNX Runtime scores it. A score at or above the "
        "threshold calibrated on ten non-fall movements raises a fall alarm in "
        "csi-live; otherwise the detector waits for the next hop."
    )
    if LANG == "id":
        aria = ARIA_ID["pcspec-gru-inference"]
    stages = [
        ("PC spectrum", "Rust: PCA, STFT, 53 × 65"),
        ("GRU", "64 units, last + max"),
    ]
    return ours_inference("Hampel, signed diff", stages, aria)


FIGURES = {
    "sqdiff-cnn": {
        "processing": sqdiff_cnn_processing,
        "inference": sqdiff_cnn_inference,
    },
    "pcspec-gru": {
        "processing": pcspec_gru_processing,
        "inference": pcspec_gru_inference,
    },
    "wifall": {
        "processing": wifall_processing,
        "inference": wifall_inference,
        "setup": wifall_setup,
    },
    "falldefi": {
        "processing": falldefi_processing,
        "inference": falldefi_inference,
        "setup": falldefi_setup,
    },
}


def main() -> None:
    """Write every figure in every language and palette under the given directory."""
    global P, LANG
    root = Path(sys.argv[1])
    for paper, figures in FIGURES.items():
        out = root / paper
        out.mkdir(parents=True, exist_ok=True)
        for LANG in ("en", "id"):
            for theme, palette in PALETTES.items():
                P = palette
                suffix = ("-id" if LANG == "id" else "") + (
                    "-dark" if theme == "dark" else ""
                )
                for name, draw in figures.items():
                    path_out = out / f"{paper}-{name}{suffix}.svg"
                    path_out.write_text(draw(), encoding="utf-8")
    print("written under", root)


if __name__ == "__main__":
    main()
