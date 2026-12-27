"""Basit TR/EN çeviri. Anahtar Türkçe metindir; İngilizce yoksa Türkçe gösterilir."""
LANG = "tr"

EN = {
    "Dosya": "File", "Düzenle": "Edit", "Görünüm": "View", "Devre": "Circuit", "Simülasyon": "Simulation",
    "Araçlar": "Tools", "Örnek Devreler": "Examples", "Yardım": "Help", "Yeni": "New", "Aç...": "Open...",
    "Son Açılanlar": "Recent Files", "Kaydet": "Save", "Farklı Kaydet...": "Save As...",
    "Dışa Aktar": "Export", "PDF Şema...": "PDF Drawing...", "SVG Şema...": "SVG Drawing...",
    "PNG Görüntü...": "PNG Image...", "Malzeme Listesi (BOM)...": "Bill of Materials (BOM)...",
    "Bağlantı Listesi...": "Netlist...", "Antet Bilgileri...": "Title Block...", "Çıkış": "Exit",
    "Geri Al": "Undo", "Yinele": "Redo", "Kopyala": "Copy", "Yapıştır": "Paste", "Çoğalt": "Duplicate",
    "Sil": "Delete", "Tümünü Seç": "Select All", "Döndür": "Rotate", "Hizala": "Align",
    "Sola": "Left", "Sağa": "Right", "Üste": "Top", "Alta": "Bottom", "Yatay Ortala": "Center H",
    "Dikey Ortala": "Center V", "Yatay Eşit Dağıt": "Distribute H", "Dikey Eşit Dağıt": "Distribute V",
    "Seçimi Kütüphaneye Ekle...": "Save Selection as Block...",
    "Yakınlaştır": "Zoom In", "Uzaklaştır": "Zoom Out", "Sığdır": "Fit", "Yakınlaştırmayı Sıfırla": "Reset Zoom",
    "Koyu Tema": "Dark Theme", "Dil": "Language", "Terminal Numaralarını Göster": "Show Terminal Numbers",
    "Akım Animasyonu": "Current Animation",
    "Besleme / Bara Ayarları...": "Supply / Bar Settings...",
    "Seçili Kabloyu Otomatik Bağla": "Auto-connect Selected Wire", "Yeni Sayfa": "New Page",
    "Sayfayı Yeniden Adlandır...": "Rename Page...", "Sayfayı Sil": "Delete Page",
    "Devreyi Doğrula": "Validate Circuit", "Başlat": "Start", "Duraklat / Devam": "Pause / Resume",
    "Adım İlerle": "Step", "Durdur": "Stop", "Zaman Ölçeği": "Time Scale",
    "Rastgele Gizli Arıza Ekle": "Add Random Hidden Fault", "Gizli Arızaları Göster": "Reveal Hidden Faults",
    "Tüm Arızaları Temizle": "Clear All Faults", "Seç": "Select", "Kablo Çiz": "Draw Wire",
    "Multimetre": "Multimeter", "Kullanım Kılavuzu": "User Guide", "Hakkında": "About",
    "Bileşen Kütüphanesi": "Component Library", "Özellikler": "Properties", "Sinyal Tablosu": "Signal Table",
    "Zaman Diyagramı": "Timing Diagram", "Bildirimler": "Messages", "Mini Harita": "Mini Map",
    "Ara...": "Search...", "Kullanıcı Blokları": "User Blocks", "SİMÜLASYON": "SIMULATION",
}


def set_lang(lang):
    global LANG
    LANG = lang


def tr(s):
    return EN.get(s, s) if LANG == "en" else s
