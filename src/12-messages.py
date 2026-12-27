# English is the source text; this is what the Turkish locale reads instead.
TURKISH = {
    "Missing Python dependency: {error}.\nInstall: sudo apt install python3-opencv python3-pil python3-reportlab\nUsing a custom Python? Check the PAPER_EXORCIST_PYTHON variable.":
        "Eksik Python bağımlılığı: {error}.\nKurulum: sudo apt install python3-opencv python3-pil python3-reportlab\nÖzel Python ortamı kullanıyorsanız PAPER_EXORCIST_PYTHON değişkenini kontrol edin.",
    "Crop must look like X,Y,WIDTH,HEIGHT; X/Y >= 0, width/height >= 2.":
        "Kırpma X,Y,GENİŞLİK,YÜKSEKLİK biçiminde olmalı; X/Y >= 0, genişlik/yükseklik >= 2.",
    "examples:\n  paper-exorcist photo.jpg                     one photo, one pdf: photo.pdf\n  paper-exorcist --mode scan -o book.pdf pages.zip\n  paper-exorcist --rotate auto -k -o all.pdf ./photos\n  paper-exorcist -o notes.docx pages.zip       editable text, no photos\n  paper-exorcist --book math -o math.docx ./photos   stop, go on, add pages\n\nexit status: 0 done, 1 error, 2 done but pages were skipped (--keep-going),\n130 cancelled.\nlanguage: turkish when the locale is turkish; PAPER_EXORCIST_LANG=en or tr\ndecides instead.\nmore: man paper-exorcist":
        "örnekler:\n  paper-exorcist foto.jpg                      tek fotoğraf, tek pdf: foto.pdf\n  paper-exorcist --mode scan -o kitap.pdf sayfalar.zip\n  paper-exorcist --rotate auto -k -o hepsi.pdf ./fotograflar\n  paper-exorcist -o notlar.docx sayfalar.zip   düzenlenebilir metin, fotoğrafsız\n  paper-exorcist --book mat -o mat.docx ./fotograflar   dur, sürdür, sayfa ekle\n\nçıkış kodu: 0 tamam, 1 hata, 2 tamam ama sayfa atlandı (--keep-going),\n130 iptal.\ndil: yerel ayar Türkçeyse Türkçe; PAPER_EXORCIST_LANG=en veya tr ile\nseçilebilir.\nayrıntılar: man paper-exorcist",
    "Crop document photos, fix their perspective, add searchable text\nand bind them into one PDF, or retype their text into an editable DOCX.":
        "Belge fotoğraflarını kırp, perspektiflerini düzelt, aranabilir metin\nekle ve tek PDF'te topla, ya da metinlerini düzenlenebilir bir DOCX'e dök.",
    "Photos, ZIP archives or folders, in page order":
        "Sayfa sırasıyla fotoğraflar, ZIP arşivleri veya klasörler",
    "IMAGE_ZIP_DIR":
        "RESİM_ZIP_KLASÖR",
    "N":
        "SAYI",
    "DIR":
        "KLASÖR",
    "FILE":
        "DOSYA",
    "RATIO":
        "ORAN",
    "LANG":
        "DİL",
    "SECONDS":
        "SANİYE",
    "Output PDF, or .docx, .md or .tex for editable text; for a single input defaults to INPUT_NAME.pdf here":
        "Çıktı PDF yolu, düzenlenebilir metin için .docx, .md veya .tex; tek girdide varsayılan: bu klasörde GİRDİ_ADI.pdf",
    "Look inside subfolders too":
        "Klasörlerin altına da bak",
    "Overwrite an existing PDF":
        "Mevcut PDF'in üzerine yaz",
    "Pages processed at once (default: cores, at most 4)":
        "Aynı anda işlenecek sayfa sayısı (varsayılan: çekirdek sayısı, en fazla 4)",
    "Skip pages that fail and build the PDF from the rest (exit status 2)":
        "İşlenemeyen sayfaları atla; PDF'i kalan sayfalarla oluştur (çıkış kodu 2)",
    "Save the detected corners and the final page image in this folder":
        "Algılanan köşeleri ve son sayfa görüntüsünü bu klasöre kaydet",
    "Crop by hand, in pixels":
        "Piksel cinsinden elle kırp",
    "Use the whole image":
        "Görüntünün tamamını kullan",
    "Stop without a PDF when no document is found":
        "Belge algılanamazsa PDF oluşturmadan dur",
    "Smallest share of the image a document must cover (default: 0.15)":
        "Belgenin kaplaması gereken en küçük alan oranı (varsayılan: 0.15)",
    "Color, gray, black-and-white or shadow-reduced scan (default: color)":
        "Renkli, gri, siyah-beyaz veya gölge azaltılmış tarama (varsayılan: color)",
    "Image compression in the PDF; auto recompresses JPEG/HEIC sources as JPEG (default: auto)":
        "PDF resim sıkıştırması; auto: JPEG/HEIC kaynakları JPEG olarak sıkıştır (varsayılan: auto)",
    "JPEG quality (default: 92)":
        "JPEG sıkıştırma kalitesi (varsayılan: 92)",
    "Rotate clockwise after cropping; auto lets Tesseract guess (default: 0)":
        "Kırpmadan sonra saat yönünde döndür; auto: Tesseract yönü tahmin eder (varsayılan: 0)",
    "Page size; image: the image's own size at --dpi (default: a4)":
        "Sayfa boyutu; image: görüntünün --dpi ile kendi boyutu (varsayılan: a4)",
    "DPI for --paper image (default: 300)":
        "--paper image için DPI (varsayılan: 300)",
    "Page margin in the PDF (default: 5 mm)":
        "PDF sayfa kenar boşluğu (varsayılan: 5 mm)",
    "Limit on the total unpacked image size from ZIPs (default: 1024 MiB)":
        "ZIP'lerden açılacak toplam resim boyutu sınırı (varsayılan: 1024 MiB)",
    "Limit on the number of images taken from ZIPs (default: 5000)":
        "ZIP'lerden açılacak toplam resim sayısı sınırı (varsayılan: 5000)",
    "Add selectable text (default)":
        "Seçilebilir metin ekle (varsayılan)",
    "Images only, no OCR":
        "OCR yapmadan yalnızca görüntüyü ekle",
    "Tesseract languages, e.g. tur+eng or eng (default: tur+eng)":
        "Tesseract dilleri; örnek: tur+eng veya eng (varsayılan: tur+eng)",
    "OCR layout: 3 automatic, 4 columns, 6 one text block, 11 scattered text (default: 3)":
        "OCR yerleşimi: 3 otomatik, 4 sütun, 6 metin bloğu, 11 dağınık metin (varsayılan: 3)",
    "Shadow cleanup for OCR only; the PDF image is unchanged (default: scan)":
        "OCR için gölge temizliği; PDF görüntüsünü değiştirmez (varsayılan: scan)",
    "OCR time limit per page (default: 120 seconds)":
        "Sayfa başına OCR süre sınırı (varsayılan: 120 saniye)",
    "Show the version and exit":
        "Sürümü göster ve çık",
    "--min-area must be between 0.01 and 0.95 (0.95 excluded).":
        "--min-area 0.01 ile 0.95 arasında olmalı (0.95 hariç).",
    "--dpi must be between 36 and 1200.":
        "--dpi 36 ile 1200 arasında olmalı.",
    "--margin-mm must be between 0 and 50.":
        "--margin-mm 0 ile 50 arasında olmalı.",
    "--strict only works with automatic cropping.":
        "--strict yalnızca otomatik kırpma ile kullanılabilir.",
    "--strict stops at the first problem, --keep-going carries on; pick one.":
        "--strict ilk sorunda durur, --keep-going devam eder; birlikte kullanılamaz.",
    "--zip-max-mb and --zip-max-files must be at least 1.":
        "--zip-max-mb ve --zip-max-files en az 1 olmalı.",
    "--jpeg-quality must be between 1 and 100.":
        "--jpeg-quality 1 ile 100 arasında olmalı.",
    "--jobs must be between 1 and 64.":
        "--jobs 1 ile 64 arasında olmalı.",
    "--ocr-lang must look like tur+eng.":
        "--ocr-lang dil kodları tur+eng biçiminde olmalı.",
    "--ocr-timeout must be positive and finite.":
        "--ocr-timeout pozitif ve sonlu olmalı.",
    "No supported images or ZIPs in the folder: {path}":
        "Klasörde desteklenen resim veya ZIP bulunamadı: {path}",
    "No supported image, ZIP or folder: {path}":
        "Desteklenen resim, ZIP veya klasör bulunamadı: {path}",
    "{prefix}Skipped: {label}: {reason}":
        "{prefix}Atlandı: {label}: {reason}",
    "No supported images in the archive.":
        "Arşivde desteklenen resim bulunamadı.",
    "Too many images in ZIPs; raise the limit with --zip-max-files.":
        "ZIP resim sayısı sınırı aşıldı; --zip-max-files ile artırabilirsiniz.",
    "Unpacked ZIP size limit exceeded; raise it with --zip-max-mb.":
        "Açılmış ZIP boyutu sınırı aşıldı; --zip-max-mb ile artırabilirsiniz.",
    "Encrypted ZIP images are not supported.":
        "Şifreli ZIP resmi desteklenmiyor.",
    "Unpacked ZIP size limit exceeded (--zip-max-mb).":
        "Açılmış ZIP boyutu sınırı aşıldı (--zip-max-mb).",
    "Could not open ZIP: {path}: {error}":
        "ZIP açılamadı: {path}: {error}",
    "Content is not {format}: {label}":
        "İçerik {format} biçiminde değil: {label}",
    "Animated or multi-page images are not supported: {label}":
        "Animasyonlu/çok sayfalı resim desteklenmiyor: {label}",
    "The image must be at least 2 x 2 pixels: {label}":
        "Görüntü en az 2 x 2 piksel olmalı: {label}",
    "HEIC conversion timed out.":
        "HEIC dönüştürme zaman aşımı.",
    "Could not convert HEIC: {error}":
        "HEIC dönüştürülemedi: {error}",
    "Could not convert HEIC: {error}\nPhotos from newer iPhones need a newer decoder: pip install --user pillow-heif":
        "HEIC dönüştürülemedi: {error}\nYeni iPhone fotoğrafları daha yeni bir çözücü ister: pip install --user pillow-heif",
    "The HEIC converter produced no image.":
        "HEIC dönüştürücü resim üretmedi.",
    "Warning: the HEIC holds {count} images; only the first is used.":
        "Uyarı: HEIC içinde {count} resim var; yalnızca ilki kullanılıyor.",
    "full image":
        "tam görüntü",
    "The crop goes past the image: {label} ({width}x{height})":
        "Kırpma görüntü sınırlarını aşıyor: {label} ({width}x{height})",
    "cropped by hand":
        "elle kırpıldı",
    "Document border not found":
        "Belge sınırı algılanamadı",
    "Warning: {message}; using the full image.":
        "Uyarı: {message}; tam görüntü kullanılıyor.",
    "document cropped / perspective fixed":
        "belge kırpıldı / perspektif düzeltildi",
    "Corners: {corners}; --crop suggestion: {crop}":
        "Köşeler: {corners}; --crop önerisi: {crop}",
    "Orientation: too little text, left as it was.":
        "Yön: metin az, olduğu gibi bırakıldı.",
    "Orientation: {angle}° suggested but confidence is low ({confidence:.1f}); not rotated.":
        "Yön: {angle}° önerildi ama güven düşük ({confidence:.1f}); döndürülmedi.",
    "Orientation: rotated {angle}° (confidence {confidence:.1f}).":
        "Yön: {angle}° döndürüldü (güven {confidence:.1f}).",
    "Debug: {path}":
        "Hata ayıklama: {path}",
    "Tesseract is needed for selectable text and --rotate auto.\nInstall: sudo apt install tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core\nFor an image-only PDF, use --no-ocr.":
        "Seçilebilir metin ve --rotate auto için Tesseract gerekli.\nKurulum: sudo apt install tesseract-ocr tesseract-ocr-tur tesseract-ocr-eng fonts-dejavu-core\nYalnızca görüntü içeren PDF için --no-ocr kullanabilirsiniz.",
    "Timed out while asking Tesseract for its languages.":
        "Tesseract dil listesi alınırken zaman aşımı oluştu.",
    "Tesseract failed to start: {error}":
        "Tesseract başlatılamadı: {error}",
    "Missing OCR language pack: {languages}.\nTurkish/English: sudo apt install tesseract-ocr-tur tesseract-ocr-eng\nFor --rotate auto: sudo apt install tesseract-ocr-osd\nInstalled languages: tesseract --list-langs":
        "OCR dil paketi eksik: {languages}.\nTürkçe/İngilizce kurulumu: sudo apt install tesseract-ocr-tur tesseract-ocr-eng\n--rotate auto için: sudo apt install tesseract-ocr-osd\nYüklü dilleri görmek için: tesseract --list-langs",
    "No font for the OCR text. Install: sudo apt install fonts-dejavu-core":
        "OCR metin fontu bulunamadı. Kurulum: sudo apt install fonts-dejavu-core",
    "OCR timed out: raise the limit with --ocr-timeout.":
        "OCR zaman aşımı: --ocr-timeout ile süreyi artırabilirsiniz.",
    "Tesseract OCR failed: {error}":
        "Tesseract OCR başarısız: {error}",
    "Tesseract returned no valid TSV text data.":
        "Tesseract geçerli TSV metin verisi döndürmedi.",
    "Tesseract returned invalid word coordinates.":
        "Tesseract geçersiz sözcük koordinatları döndürdü.",
    "The margin is too large for the page.":
        "Kenar boşluğu sayfa için fazla büyük.",
    "OCR: {count} words; {languages}":
        "OCR: {count} sözcük; {languages}",
    "Warning: OCR found no readable text on this page.":
        "Uyarı: Bu sayfada OCR ile okunabilir metin bulunamadı.",
    "Several inputs need an output PDF path: use -o.":
        "Birden fazla girdi için -o ile çıktı PDF yolu verin.",
    "Could not derive an output name; give one with -o.":
        "Çıktı adı türetilemedi; -o ile çıktı PDF yolu verin.",
    "The output must end in .pdf, .docx, .md or .tex.":
        "Çıktı dosyasının uzantısı .pdf, .docx, .md veya .tex olmalı.",
    "A {suffix} is made of the recognized text, so it needs OCR: drop --no-ocr.":
        "{suffix} tanınan metinden oluşur, yani OCR gerekir: --no-ocr'ı kaldırın.",
    "The output folder does not exist: {path}":
        "Çıktı klasörü mevcut değil: {path}",
    "The output cannot be a symbolic link: {path}":
        "Çıktı sembolik bağlantı olamaz: {path}",
    "The output already exists: {path}. Use --force to replace it.":
        "Çıktı zaten var: {path}. Değiştirmek için --force kullanın.",
    "The output cannot be one of the inputs.":
        "Çıktı bir girdi dosyasıyla aynı olamaz.",
    "HEIC/HEIF images need pillow-heif or heif-convert.\nInstall: pip install --user pillow-heif (reads newer iPhones too)\nor: sudo apt install libheif-examples":
        "HEIC/HEIF resimleri için pillow-heif veya heif-convert gerekli.\nKurulum: pip install --user pillow-heif (yeni iPhone'ları da okur)\nya da: sudo apt install libheif-examples",
    "Could not process: {label}: {error}":
        "İşlenemedi: {label}: {error}",
    "No page could be processed; nothing was written.":
        "Hiçbir sayfa işlenemedi; hiçbir şey yazılmadı.",
    "Output appeared while working: {path}":
        "Çıktı işlem sırasında oluşturuldu: {path}",
    "Done: {path} ({count} page)":
        "Hazır: {path} ({count} sayfa)",
    "Done: {path} ({count} pages)":
        "Hazır: {path} ({count} sayfa)",
    "Warning: {count} items skipped: {items}":
        "Uyarı: {count} öğe atlandı: {items}",
    "Keep every page read in this folder: go on after a stop, add photos later":
        "Okunan her sayfayı bu klasörde sakla: yarıda kalırsa sürdür, sonradan fotoğraf ekle",
    "With --book: read these photos again, even if nothing changed":
        "--book ile: değişmemiş olsalar da bu fotoğrafları yeniden oku",
    "Give at least one photo, ZIP archive or folder.":
        "En az bir fotoğraf, ZIP arşivi veya klasör verin.",
    "--reread needs --book and the photos to read again.":
        "--reread için --book ve yeniden okunacak fotoğraflar gerekir.",
    "--book keeps what was read, so it needs OCR: drop --no-ocr.":
        "--book okunanı saklar, bu yüzden OCR gerekir: --no-ocr'ı kaldırın.",
    "The pages read so far are safe in {path}; the same command goes on from there.":
        "Şimdiye dek okunan sayfalar {path} içinde duruyor; aynı komut kaldığı yerden sürdürür.",
    "Not a book, and not empty: {path}. Give --book a folder of its own.":
        "Kitap klasörü değil ve boş da değil: {path}. --book için ayrı bir klasör verin.",
    "Another run is working on this book: {path}":
        "Bu kitap üzerinde başka bir işlem çalışıyor: {path}",
    "The book is damaged: {path}":
        "Kitap kaydı bozuk: {path}",
    "The book comes from another version of paper-exorcist: {path}":
        "Kitap başka bir paper-exorcist sürümünden: {path}",
    "The same photo twice, used once: {label}":
        "Aynı fotoğraf iki kez verildi, bir kez kullanıldı: {label}",
    "Book: {known} photos read before, {new} to read":
        "Kitap: {known} fotoğraf daha önce okunmuş, {new} fotoğraf okunacak",
    "Note: {count} photos were read with other options and stay as they are; --reread reads them again.":
        "Not: {count} fotoğraf başka seçeneklerle okunmuştu, olduğu gibi kalıyor; --reread yeniden okur.",
    "Left out, their photos are gone: {items}":
        "Fotoğrafı artık olmadığı için belgeden çıkarıldı: {items}",
    "Warning: {count} corrections fit nowhere anymore; the text around them was read differently.":
        "Uyarı: {count} düzeltme artık yerini bulamıyor; çevresindeki metin farklı okunmuş.",
    "With --book: compare photo and text in the browser and correct what was misread":
        "--book ile: fotoğrafla metni tarayıcıda karşılaştır, yanlış okunanı düzelt",
    "--check needs --book, and writes no file of its own: drop -o.":
        "--check için --book gerekir; kendisi dosya yazmaz, -o'yu kaldırın.",
    "Right as it is":
        "Doğru",
    "(removed)":
        "(çıkarıldı)",
    "The book is still empty: {path}":
        "Kitap henüz boş: {path}",
    "p. {page}":
        "s. {page}",
    "{count} doubtful places left":
        "{count} şüpheli yer kaldı",
    "Nothing doubtful left":
        "Şüpheli yer kalmadı",
    "Save (Ctrl+Enter)":
        "Kaydet (Ctrl+Enter)",
    "Cancel (Esc)":
        "Vazgeç (Esc)",
    "Back to what was read":
        "Okunana dön",
    "$x^2$ is a formula, **bold**, *italic*, ## heading. A new line starts a new paragraph; empty removes it.":
        "$x^2$ formül, **kalın**, *italik*, ## başlık. Yeni satır yeni paragraf başlatır; boş bırakırsan paragraf çıkar.",
    "paper-exorcist is not running anymore. Start it again with --check.":
        "paper-exorcist artık çalışmıyor. --check ile yeniden başlatın.",
    "Previous page":
        "Önceki sayfa",
    "Next page":
        "Sonraki sayfa",
    "Pages":
        "Sayfalar",
    "Next doubtful place (N)":
        "Sonraki şüpheli yer (N)",
    "Download .docx":
        ".docx indir",
    "Smaller":
        "Küçült",
    "Bigger":
        "Büyüt",
    "The page in the photo":
        "Fotoğraftaki sayfa",
    "Check page: {address}\nCorrections are saved at once. Ctrl+C ends it.":
        "Kontrol sayfası: {address}\nDüzeltmeler anında kaydedilir. Bitirmek için Ctrl+C.",
    "Closed. For the document: paper-exorcist --book {path} -o NAME.docx":
        "Kapatıldı. Belge için: paper-exorcist --book {path} -o AD.docx",
    "Contents":
        "İçindekiler",
    "No headings found, so there is no table of contents.":
        "Başlık bulunamadı, bu yüzden içindekiler tablosu yok.",
    "Start a .docx or .tex with a table of contents made from its headings":
        ".docx veya .tex dosyasını başlıklardan oluşan bir içindekiler tablosuyla başlat",
    "Write colored text in a .docx or .tex in black":
        ".docx veya .tex içindeki renkli metni siyah yaz",
    "{count} photos stay out of the document, as chosen on the check page.":
        "{count} fotoğraf, kontrol sayfasında seçildiği gibi belgenin dışında kalıyor.",
    "Most doubtful first":
        "En şüpheliden başla",
    "Done with this page (D)":
        "Bu sayfa tamam (D)",
    "Not done with it yet":
        "Daha bitmedi",
    "You are done with every page.":
        "Bütün sayfalar tamam.",
    "poor photo":
        "fotoğraf kötü",
    "The letters are small in this photo, so words may be missing. Take it again from closer up.":
        "Bu fotoğrafta harfler küçük, eksik sözcük olabilir. Daha yakından yeniden çek.",
    "This photo is small, so words may be missing. Messaging apps shrink photos; send the original as a file.":
        "Bu fotoğraf küçük, eksik sözcük olabilir. Mesajlaşma uygulamaları fotoğrafı küçültür, aslını dosya olarak gönder.",
    "This photo is blurry, so words may be missing. Take it again and hold still.":
        "Bu fotoğraf bulanık, eksik sözcük olabilir. Telefonu sabit tutup yeniden çek.",
    "Under the same name, {name}, the new photo takes the place of this one.":
        "Yeni fotoğraf aynı adla, {name} olarak verilirse bunun yerine geçer.",
    "Put it back":
        "Geri koy",
    "Take it out":
        "Çıkar",
    "Drag to move it, or use the arrow keys":
        "Taşımak için sürükle ya da ok tuşlarını kullan",
    "Row above":
        "Üste satır",
    "Row below":
        "Alta satır",
    "Take this row out":
        "Bu satırı çıkar",
    "Column before":
        "Sola sütun",
    "Column after":
        "Sağa sütun",
    "Take this column out":
        "Bu sütunu çıkar",
    "Undo the last row or column":
        "Son satır/sütun değişikliğini geri al",
    "A table keeps at least one row and one column.":
        "Tabloda en az bir satır ve bir sütun kalmalı.",
    "Join to the one before":
        "Öncekiyle birleştir",
    "left out":
        "dışarıda",
    "Leave this page out":
        "Bu sayfayı çıkar",
    "Take this page back in":
        "Bu sayfayı geri al",
    "You made “{old}” into “{new}”. It stands in {count} more places:":
        "“{old}” sözcüğünü “{new}” yaptın. {count} yerde daha geçiyor:",
    "Correct all {count}":
        "{count} yerin hepsini düzelt",
    "No, leave them":
        "Hayır, kalsın",
    "Finish the paragraph you are editing first.":
        "Önce düzenlediğin paragrafı bitir.",
    "There is no paragraph before it on this page.":
        "Bu sayfada ondan önce paragraf yok.",
    "\nCancelled.":
        "\nİşlem iptal edildi.",
    "Error: {error}":
        "Hata: {error}",
    "Cut two-page book spreads at the gutter into two pages":
        "Çift sayfalık kitap açılımlarını cilt boşluğundan ikiye böl",
    "Warning: small text (letters about {height:.0f} px, photo {megapixels:.1f} MP): OCR will miss words. Messaging apps shrink photos; send the original as a file.":
        "Uyarı: yazı küçük (harfler yaklaşık {height:.0f} px, fotoğraf {megapixels:.1f} MP): OCR kelime kaçıracak. Mesajlaşma uygulamaları fotoğrafı küçültür; aslını dosya olarak gönderin.",
    "Warning: small text (letters about {height:.0f} px): OCR will miss words. Get closer to the page.":
        "Uyarı: yazı küçük (harfler yaklaşık {height:.0f} px): OCR kelime kaçıracak. Sayfaya yaklaşın.",
    "Warning: the photo looks blurry: OCR will miss words. Hold still and let the camera focus.":
        "Uyarı: fotoğraf bulanık görünüyor: OCR kelime kaçıracak. Kıpırdamayın, kameranın odaklanmasını bekleyin.",
    "Leave formulas in a .docx as OCR reads them, not as equations":
        ".docx içindeki formülleri denkleme çevirme, OCR'ın okuduğu gibi bırak",
    "Leave drawings and photographs out of a .docx":
        ".docx dosyasına çizimleri ve fotoğrafları koyma",
    "Tables: {count} rebuilt":
        "Tablolar: {count} tanesi yeniden kuruldu",
    "Figures: {count} placed in the document":
        "Şekiller: {count} tanesi belgeye yerleştirildi",
    "Program code: {count} pieces kept as code":
        "Program kodu: {count} parça kod olarak yazıldı",
    "Program code stays a piece of its own.":
        "Program kodu ayrı bir parça olarak kalır.",
    "Formulas: {count} turned into equations":
        "Formüller: {count} tanesi denkleme çevrildi",
    "; {count} of them unsure, marked yellow":
        "; {count} tanesi şüpheli, sarıyla işaretli",
    "Warning: formulas stay plain text without onnxruntime. Run `make install-formulas` again.":
        "Uyarı: onnxruntime olmadan formüller düz metin kalır. `make install-formulas` komutunu yeniden çalıştırın.",
    "Leave curved book pages curved":
        "Kavisli kitap sayfalarını düzleştirme",
    "Letters squeezed beside the fold widened (down to {share:.0%} of their width).": "Cilt payında sıkışan harfler genişletildi (en dar yerde genişliklerinin {share:.0%} kadardı).",
    "Curved lines straightened (up to {bend:.1f} letter heights).":
        "Kavisli satırlar düzleştirildi (en çok {bend:.1f} harf boyu).",
    "Blanks to fill in: {count}":
        "Doldurulacak boşluk: {count}",
    "Two columns, read one after the other":
        "İki sütun, sırayla okundu",
    "Warning: no gutter found for --split; kept as one page.":
        "Uyarı: --split için cilt boşluğu bulunamadı; tek sayfa olarak bırakıldı.",
    "split at the gutter":
        "cilt boşluğundan bölündü",
    "Warning: {count} of {total} photos look too small or blurry for good OCR; the warnings above say why.":
        "Uyarı: {total} fotoğraftan {count} tanesi iyi OCR için fazla küçük veya bulanık; nedenleri yukarıda.",
}
EPILOG = (
    "examples:\n"
    "  paper-exorcist photo.jpg                     one photo, one pdf: photo.pdf\n"
    "  paper-exorcist --mode scan -o book.pdf pages.zip\n"
    "  paper-exorcist --rotate auto -k -o all.pdf ./photos\n"
    "  paper-exorcist -o notes.docx pages.zip       editable text, no photos\n"
    "  paper-exorcist --book math -o math.docx ./photos   stop, go on, add pages\n"
    "\n"
    "exit status: 0 done, 1 error, 2 done but pages were skipped (--keep-going),\n"
    "130 cancelled.\n"
    "language: turkish when the locale is turkish; PAPER_EXORCIST_LANG=en or tr\n"
    "decides instead.\n"
    "more: man paper-exorcist"
)
# argparse speaks for itself in a few places and Ubuntu ships it no Turkish.
ARGPARSE_TURKISH = {
    "usage: ": "kullanım: ",
    "positional arguments": "konumsal argümanlar",
    "options": "seçenekler",
    "optional arguments": "seçenekler",
    "show this help message and exit": "bu yardımı göster ve çık",
    "%(prog)s: error: %(message)s\n": "%(prog)s: hata: %(message)s\n",
    "the following arguments are required: %s": "şu argümanlar gerekli: %s",
    "unrecognized arguments: %s": "tanınmayan argümanlar: %s",
    "argument %(argument_name)s: %(message)s": "argüman %(argument_name)s: %(message)s",
    "invalid choice: %(value)r (choose from %(choices)s)": "geçersiz seçim: %(value)r (seçenekler: %(choices)s)",
    "invalid %(type)s value: %(value)r": "geçersiz %(type)s değeri: %(value)r",
    "expected one argument": "bir değer bekleniyor",
    "not allowed with argument %s": "%s ile birlikte kullanılamaz",
}


def say(text, **values):
    """The message in the user's language, with {placeholders} filled in."""
    if LANGUAGE == "tr":
        text = TURKISH.get(text, text)
    return text.format(**values) if values else text
