"""Ayrıştır – İngilizce metinler (anahtar: koddaki Türkçe metin). Bkz. dil.py."""
EN = {
 # genel, menü, alt bilgi
 "Günaydın": "Good morning", "İyi günler": "Good afternoon", "İyi akşamlar": "Good evening", "İyi geceler": "Good night",
 "Dene": "Try it", "Nasıl çalışır": "How it works", "Ağacım": "My tree", "Kampüs ormanı": "Campus forest", "Kutular": "Bins",
 "Başarım": "Accuracy", "Hemen dene": "Try now", "Atığını tanıt": "Scan your waste", "Hesabım": "My account",
 "Yapay zekâ ile atığını tanı, doğru kutuya at.": "Identify your waste with AI, put it in the right bin.",
 "Bitirme Projesi": "Graduation Project", "Mersin Üniversitesi Bilgisayar Mühendisliği": "Mersin University Computer Engineering",
 "Çubuk grafik": "Bar chart",
 # giriş bölümü
 "Sıfır Atık · Mersin Üniversitesi": "Zero Waste · Mersin University", "Atığın hangi kutuya?": "Which bin does it go in?",
 "Fotoğrafını çek,": "Snap a photo,", "gerisini yapay zekâ söylesin.": "and let AI tell you the rest.",
 "Ayrıştır, atığın fotoğrafından türünü tanır ve atılacağı Sıfır Atık kutusunu rengiyle gösterir. Uygulama indirmek gerekmez, telefon tarayıcısında çalışır.":
     "Ayrıştır recognises your waste from a photo and shows the Zero Waste bin it belongs in, by colour. Nothing to install: it runs in your phone's browser.",
 "Fotoğrafla dene": "Try with a photo", "Model ne kadar başarılı?": "How accurate is it?",
 "gerçek kampüs fotoğraflarında doğruluk": "accuracy on real campus photos", "özgün fotoğrafla test edildi": "original photos used for testing",
 "sn": "s", "fotoğraf başına sonuç": "per photo", "Sıfır Atık kutusu": "Zero Waste bins",
 "👋 {selam}, **{nick}**. Atığını at, sonra gelişimini Hesabım sayfasında gör.": "👋 {selam}, **{nick}**. Sort your waste, then see your progress on My account.",
 "📍 Bu bir Ayrıştır kutusu: **{kutu} ({sinif})**. Puan kazanmak için: 1) aşağıda atığının fotoğrafını çek, 2) atığı kutuya at, 3) “Kutunun fotoğrafını çek” deyip bu etiketi uygulamanın kamerasıyla çek.":
     "📍 This is an Ayrıştır bin: **{kutu} ({sinif})**. To earn points: 1) take a photo of your waste below, 2) put it in the bin, 3) tap “Photograph the bin” and capture this label with the app's camera.",
 # deneme alanı
 "Atığını <b>tanıt</b>": "Scan your <b>waste</b>", "Atığı tek başına, yeşil karenin ortasına al. Model yalnızca bu kareye bakar.":
     "Place the item on its own, in the middle of the green square. The model only looks inside it.",
 "Fotoğraf çek / yükle": "Take / upload photo", "Örnek atıklar": "Examples", "Telefondan aç": "Open on phone",
 "Çerçeveli kamerayı aç (önerilen)": "Open framed camera (recommended)",
 "Atığı yeşil karenin içine, tek başına al; model yalnızca bu kareye bakar. Tarayıcı bir kez kamera izni ister. Kamera açılmazsa: adres çubuğundaki kilit simgesi → İzinler → Kamera → İzin ver.":
     "Put the item on its own inside the green square; the model only looks there. Your browser will ask for camera permission once. If the camera doesn't open: lock icon in the address bar → Permissions → Camera → Allow.",
 "Atığın fotoğrafını çekin": "Take a photo of the item", "Kamerayı kapat": "Close camera",
 "…ya da galeriden seç / telefonun kendi kamerasıyla çek (bu yolda çerçeve gösterilemez)": "…or pick from your gallery / use the phone's own camera (no frame on this path)",
 "Bu dosya fotoğraf olarak açılamadı. JPG, PNG, WEBP veya HEIC bir fotoğraf seçin.": "This file couldn't be opened as a photo. Please choose a JPG, PNG, WEBP or HEIC image.",
 "Kampüste ve evde çektiğimiz gerçek atık fotoğrafları. Birini seçip sonucu görün.": "Real waste photos taken on campus and at home. Pick one to see the result.",
 "Bunu dene": "Try this", "Telefon kamerasıyla QR kodu okutun.": "Scan the QR code with your phone camera.",
 "Telefon ve bilgisayar aynı Wi-Fi ağında olmalı.": "Phone and computer must be on the same Wi-Fi.",
 "Uygulama internette yayında; her ağdan ve mobil veriyle açılır.": "The app is online; it opens from any network or mobile data.",
 "Sayfanın adresi bulunamadı.": "Couldn't find the page address.",
 # sonuç
 "Atık türü": "Waste type", "güven": "confidence", "tahmin süresi · hedef ≤ 2 sn": "prediction time · target ≤ 2 s",
 "Model emin değil ({p}).": "The model isn't sure ({p}).", "İkinci olasılık: <b>{s}</b> ({p}).": "Second guess: <b>{s}</b> ({p}).",
 "Atığı tek başına, flaşsız, iyi ışıkta ve çerçevenin ortasında tekrar çekin.": "Retake it on its own, without flash, in good light and centred in the frame.",
 "Atığın birden çok parçası var mı?": "Does it have more than one part?", "Önce parçalarına ayırın, her parçayı kendi kutusuna atın.":
     "Separate the parts first and put each one in its own bin.",
 "Tüm sınıfların olasılığı": "Probability of every class", "Model yalnızca çerçevenin içine bakar": "The model only looks inside the frame",
 "Model emin değil. Hangi kutuya atacaksın?": "The model isn't sure. Which bin will you use?",
 "Atığı {kutu}ya at, kutunun fotoğrafını çek": "Put it in the {kutu}, then photograph the bin",
 "Kutu fotoğrafı için süre ({n} dk) doldu. Atığın fotoğrafını yeniden çek.": "Time for the bin photo ({n} min) is up. Take the item's photo again.",
 "Puan, atığı attığın anda kutunun canlı çekilen fotoğrafıyla kazanılır; galeriden fotoğraf seçilemez. Kutuda Ayrıştır QR etiketi varsa {p1}, yoksa {p2} puan. {dk} dakika içinde çek.":
     "You earn points with a live photo of the bin right after throwing; gallery photos aren't accepted. {p1} points if the bin has an Ayrıştır QR label, {p2} otherwise. Take it within {dk} minutes.",
 "Kutunun fotoğrafını çek": "Photograph the bin",
 "Kutunun üzerindeki Ayrıştır QR etiketini yeşil karenin içine al ve çek. Etiket yoksa kutunun kendisini çerçevele; yan yana birkaç kutu varsa yalnızca attığın kutuyu.":
     "Put the Ayrıştır QR label on the bin inside the green square and shoot. No label? Frame the bin itself; if several bins stand side by side, frame only the one you used.",
 "Kutunun fotoğrafı": "Photo of the bin", "Vazgeç": "Cancel",
 "Tekrar çekmek için fotoğrafın altındaki “Yeniden çek” düğmesine bas.": "To try again, press “Clear photo” under the picture.",
 "Bu etiket bir {g}ya ait; atığın {h}ya gitmeli.": "This label belongs to a {g}; your item goes in the {h}.",
 "Bu bir {g} gibi görünüyor; atığın {h}ya gitmeli. Doğru kutuya attıysan kutuyu ya da etiketini yakından tekrar çek.":
     "This looks like a {g}; your item goes in the {h}. If you used the right bin, take a closer photo of the bin or its label.",
 "QR etiketi okundu (kutu {id})": "QR label read (bin {id})", "Kutu fotoğrafla doğrulandı (etiketli kutularda puan iki kat)":
     "Bin verified by photo (labelled bins give double points)",
 "+{p} puan! Ağacın büyüyor 🌱 (gelişimini Hesabım sayfasında görebilirsin)": "+{p} points! Your tree is growing 🌱 (see your progress on My account)",
 "+{p} puan": "+{p} points", "Bu atık zaten sayıldı; yeni bir atıkla devam et.": "This item was already counted; carry on with a new one.",
 "Kutu doğrulandı ✅ Atığın kampüs ormanına katkı sağladı 🌳 Hesap açarsan kendi ağacını da büyütürsün.":
     "Bin verified ✅ Your item helped the campus forest 🌳 Create an account to grow your own tree too.",
 "Bu oturumda yeterince atık sayıldı, teşekkürler!": "Enough items counted in this session, thank you!",
 "Kayıt şu an yapılamadı; biraz sonra tekrar dene.": "Couldn't save right now; please try again shortly.",
 "Sonuç doğru mu?": "Is the result right?", "Doğru": "Right", "Yanlış": "Wrong",
 "Hesap açarsan geri bildirimin modeli geliştirmek için kaydedilir.": "With an account, your feedback is saved to improve the model.",
 "Doğrusu hangisiydi?": "What was it really?",
 "Bu fotoğrafın, modeli geliştirmek için saklanmasına izin veriyorum (yüz, isim veya kişisel bilgi içermediğinden emin ol).":
     "I allow this photo to be stored to improve the model (make sure it shows no faces, names or personal details).",
 "Gönder": "Send", "Geri bildirimin için teşekkürler!": "Thanks for your feedback!",
 "Kaydedildi, model geliştirilirken kullanılacak.": "Saved; it will be used to improve the model.",
 "Yeni atık fotoğrafı": "New item photo", "Bu oturumda {n} atık sınıflandırıldı": "{n} items classified in this session",
 "geri bildirime göre doğru: <b>{a}/{b}</b>": "correct by feedback: <b>{a}/{b}</b>",
 # kutu doğrulama mesajları
 "Bu QR geçerli bir Ayrıştır kutu etiketi değil.": "This QR isn't a valid Ayrıştır bin label.",
 "QR etiket doğrulaması bu sunucuda henüz açılmadı (KUTU_SIRRI ayarlanmamış).": "QR label verification isn't enabled on this server yet (KUTU_SIRRI not set).",
 "Etiket bir ekranda gibi görünüyor. Kutunun üzerindeki etiketi canlı çek.": "The label seems to be on a screen. Photograph the label on the bin itself.",
 "Ekran ya da basılı bir fotoğraf gibi görünüyor. Kutunun kendisini canlı çek.": "This looks like a screen or a printed photo. Photograph the actual bin.",
 "Fotoğrafta atık kutusu göremedim. Kutuyu yeşil karenin içine alıp tekrar çek.": "I couldn't see a bin in the photo. Put the bin inside the green square and try again.",
 "Bu fotoğraf atığın kendisine çok benziyor. Atığı attığın kutuyu çek.": "This photo looks just like the item itself. Photograph the bin you used.",
 # nasıl çalışır
 "Üç adımda <b>doğru kutu</b>": "The <b>right bin</b> in three steps",
 "Model, fotoğrafın ortasındaki çerçeveye bakar. Atığı tek başına ve çerçevenin ortasına alırsan en doğru sonucu verir.":
     "The model looks at the frame in the middle of the photo. You get the best result with the item on its own, centred in the frame.",
 "1. Fotoğrafını çek": "1. Take a photo", "Atığı yere ya da masaya koy, tek başına ve yakından çek. Flaşı kapat.":
     "Put the item on the ground or a table and shoot it alone, up close. Turn off the flash.",
 "2. Yapay zekâ tanısın": "2. AI recognises it",
 "CLIP görüntü modeli fotoğrafı inceler; kampüs fotoğraflarıyla eğitilen sınıflandırıcı beş sınıfın her biri için bir olasılık hesaplar.":
     "A CLIP vision model reads the photo; a classifier trained on campus photos gives a probability for each of the five classes.",
 "3. Doğru kutuya at, puanını al": "3. Use the right bin, earn points",
 "Sonuç, kutunun renginde gösterilir. Atığı attıktan sonra kutunun QR etiketini çekersen ağacın büyür.":
     "The result appears in the bin's colour. Photograph the bin's QR label after throwing and your tree grows.",
 # ağacım, giriş
 "Attığın her atık <b>ağacını büyütür</b>": "Every item you sort <b>grows your tree</b>",
 "Hesap isteğe bağlı. Yalnızca bir takma ad ve 4 haneli PIN istenir; e-posta, ad-soyad ya da telefon tutulmaz. Puan, fotoğraf çekince değil atığı doğru kutuya atıp kutunun fotoğrafını canlı çektiğinde kazanılır.":
     "An account is optional: just a nickname and a 4-digit PIN; no e-mail, name or phone number is stored. Points come not from taking photos but from putting the item in the right bin and photographing that bin live.",
 "Örnek: 250 puanla kampüste bir ağaç. 2000 puanda bir ekosisteme dönüşür. Sahne mevsime göre değişir.":
     "Example: a tree on campus at 250 points. At 2000 points it becomes an ecosystem. The scene changes with the seasons.",
 "Giriş yap": "Log in", "Hesap aç": "Sign up", "Takma ad": "Nickname", "PIN": "PIN", "4 haneli PIN": "4-digit PIN",
 "Bu cihazda beni hatırla (30 gün)": "Remember me on this device (30 days)", "Ortak kullanılan bir bilgisayardaysan işaretleme.": "Leave unticked on a shared computer.",
 "Çok fazla hatalı deneme. Sayfayı yenileyip biraz sonra tekrar dene.": "Too many failed attempts. Reload the page and try again later.",
 "Takma ad ya da PIN hatalı.": "Wrong nickname or PIN.", "3–20 karakter; harf, rakam ve _ . Gerçek adını kullanma.": "3–20 characters; letters, digits and _ . Don't use your real name.",
 "Fakülten (isteğe bağlı)": "Your faculty (optional)", "Takma adımın kampüs ormanı sıralamasında görünmesini kabul ediyorum.":
     "I agree that my nickname appears in the campus forest rankings.",
 "Devam etmek için sıralama onayını işaretle.": "Tick the rankings consent to continue.",
 "PIN'ini unutursan geri alınamaz; yeni bir takma adla hesap açabilirsin.": "A forgotten PIN can't be recovered; you can sign up with a new nickname.",
 "Hesap şu an açılamadı; biraz sonra tekrar dene.": "Couldn't create the account right now; please try again shortly.",
 "Takma ad 3–20 karakter olmalı; yalnızca harf, rakam ve _ kullanılabilir.": "The nickname must be 3–20 characters: letters, digits and _ only.",
 "PIN 4 rakamdan oluşmalı.": "The PIN must be 4 digits.", "Bu takma ad alınmış, başka bir tane dene.": "That nickname is taken; try another one.",
 "Bu fotoğraf zaten sayıldı; yeni bir atıkla tekrar dene.": "This photo was already counted; try again with a new item.",
 "Saatte en fazla 30 atık sayılıyor; biraz sonra devam et.": "At most 30 items per hour are counted; carry on a bit later.",
 "Bu kutuya az önce atık attın; bir dakika sonra yeni atıkla tekrar dene.": "You just used this bin; try again with a new item in a minute.",
 "Hesabım: gelişimim, temalar, fakültem": "My account: progress, themes, faculty", "Çıkış yap": "Log out",
 "puan": "points", "atık": "items", "gün üst üste": "day streak",
 # kampüs ormanı
 "Birlikte <b>{n}</b> atık doğru kutuya atıldı": "Together we've sorted <b>{n}</b> items correctly",
 "Herkesin attığı her 10 atık kampüs ormanına bir ağaç ekler; sıradaki ağaca {n} atık kaldı. Hesabı olmayanların atıkları da sayılır.":
     "Every 10 items sorted by anyone add a tree to the campus forest; {n} more until the next one. Items from people without an account count too.",
 "Deneme modu: puanlar uygulama yeniden başlayınca sıfırlanır.": "Trial mode: points reset when the app restarts.",
 "Fakülteler yarışı": "Faculty race", "Fakülte": "Faculty", "Puan": "Points", "Atık": "Items", "En çok atık atanlar": "Top sorters",
 "Henüz kimse yok, ilk sen ol!": "Nobody yet. Be the first!",
 # kutular
 "Kutu rehberi": "Bin guide", "Hangi kutuya <b>ne atılır?</b>": "<b>What goes</b> in which bin?",
 "Renkler, Sıfır Atık Yönetmeliği’ndeki (Resmî Gazete, 12.07.2019) biriktirme ekipmanı renkleridir.":
     "The colours are the collection-bin colours of Turkey's Zero Waste Regulation (Official Gazette, 12.07.2019).",
 "Parçalarına ayır": "Take it apart",
 "Birden çok malzemeden oluşan atıkları bütün hâlde atmayın; parçalarına ayırıp her parçayı kendi kutusuna atın. (Çevre mühendisi görüşü)":
     "Don't throw multi-material items away whole; separate the parts and put each in its own bin. (Advice from an environmental engineer)",
 "Pet şişe, deterjan şişesi, temiz poşet ve ambalaj.": "PET bottles, detergent bottles, clean bags and packaging.",
 "Şişeyi boşaltıp ezin, kapağını ayrı atın.": "Empty and crush the bottle; throw the cap separately.",
 "Gazete, defter, karton kutu, temiz kâğıt.": "Newspapers, notebooks, cardboard boxes, clean paper.",
 "Kartonu katlayıp yassılaştırın; ıslak kâğıt atmayın.": "Fold cardboard flat; no wet paper.",
 "Cam şişe ve kavanoz.": "Glass bottles and jars.", "Kapağını çıkarın; kırık bardak ve ayna atılmaz.": "Remove the lid; no broken drinking glasses or mirrors.",
 "İçecek kutusu, konserve, metal kapak, alüminyum folyo.": "Drink cans, tins, metal lids, aluminium foil.",
 "İçini boşaltıp mümkünse ezin.": "Empty it and crush it if you can.",
 "Kirli, yağlı veya ayrılamayan karma malzemeli atıklar: kullanılmış peçete, plastik kaplı karton bardak, metalize cips paketi, izmarit.":
     "Dirty, greasy or inseparable mixed-material waste: used napkins, plastic-lined paper cups, metallised crisp packets, cigarette butts.",
 "Birden çok malzemeden oluşan atığı önce parçalarına ayırın (aşağıdaki rehber); ayrılamayanı çöpe atın.":
     "Separate multi-material items first (see the guide below); bin what can't be separated.",
 "Sigara paketi": "Cigarette pack", "Jelatin (dış ambalaj)": "Cellophane (outer wrap)", "Karton kutu": "Cardboard box",
 "Tuzluk, kavanoz": "Salt shaker, jar", "Metal kapak": "Metal lid", "Cam gövde": "Glass body",
 # model başarımı
 "Model başarımı": "Model accuracy", "Gerçek kampüs fotoğraflarında <b>%54,6 → %79,6</b>": "<b>54.6% → 79.6%</b> on real campus photos",
 "Ölçüm, kampüste ve evde çekilen 549 özgün fotoğrafla (48 farklı atık) yapıldı. Nesne bazlı 3 katlı çapraz doğrulama: bir atığın hiçbir fotoğrafı, o atığın test edildiği turda eğitimde yer almadı; ayarlar yalnızca eğitim verisinin içinde seçildi.":
     "Measured on 549 original photos (48 different items) taken on campus and at home, with object-level 3-fold cross-validation: no photo of an item was in the training set while that item was being tested, and settings were chosen inside the training data only.",
 "tüm özgün fotoğraflar": "all original photos", "yalnızca kampüs fotoğrafları": "campus photos only", "atık doğru tanındı": "items recognised correctly",
 "TrashNet test kümesi": "TrashNet test set", "Denenen yaklaşımlar: doğruluk": "Approaches tried: accuracy", "Tablo olarak göster": "Show as table",
 "İyileşme: +25 yüzde puanı, %95 güven aralığı [+10,6, +37,9] (atık bazlı önyükleme). GrabCut ile arka plan silme ve kenar algılama da denendi; doğruluğu artırmadı.":
     "Improvement: +25 percentage points, 95% confidence interval [+10.6, +37.9] (item-level bootstrap). Background removal with GrabCut and edge detection were also tried; neither improved accuracy.",
 "Sınıflara göre doğruluk (şimdiki model)": "Accuracy by class (current model)", "Sınırlılıklar": "Limitations",
 "En çok hata, birden fazla malzemeden yapılmış atıklarda: ilaç blisteri (plastik + alüminyum), sigara paketi, metalize cips ambalajı. Bunlar için uygulama parçalarına ayırma rehberini gösterir.":
     "Most errors are on multi-material items: medicine blisters (plastic + aluminium), cigarette packs, metallised crisp packets. For these the app shows the take-it-apart guide.",
 "Kâğıt-karton ve “diğer” sınıfı en zor sınıflar; düz beyaz kutular ve beyaz poşetler karışabiliyor.": "Paper-cardboard and “other” are the hardest classes; plain white boxes and white bags can be confused.",
 "Fotoğraflar tek bir telefonla çekildi; farklı kameralarda doğruluk değişebilir.": "All photos were taken with one phone; accuracy may differ on other cameras.",
 "Kampüs fotoğrafı sayısı arttıkça doğruluğun yükselmesi bekleniyor (öğrenme eğrisi: eğitimde kampüs fotoğrafı yokken %70,5).":
     "Accuracy is expected to rise with more campus photos (learning curve: 70.5% with no campus photos in training).",
 "Yöntem": "Method", "Görüntü modeli": "Vision model", "Sınıflandırıcı": "Classifier",
 "Lojistik regresyon + sıfır-atış metin eşleşmesi": "Logistic regression + zero-shot text matching", "Eğitim verisi": "Training data",
 "TrashNet + sentetik + 549 özgün fotoğraf": "TrashNet + synthetic + 549 original photos", "Bu sunucuda hesaplama": "Computation on this server",
 "Görüntü modeli ağırlıkları Apple'ın yalnızca araştırma amaçlı kullanım lisansıyla dağıtılır.": "The vision model weights are distributed under Apple's research-only licence.",
 "MobileNetV2 (ilk sürüm)": "MobileNetV2 (first version)", "CLIP ViT-B/16 + sınıflandırıcı": "CLIP ViT-B/16 + classifier",
 "CLIP ViT-B/16 + sıfır-atış": "CLIP ViT-B/16 + zero-shot", "CLIP ViT-L/14 + sıfır-atış (şimdiki)": "CLIP ViT-L/14 + zero-shot (current)",
 # proje
 "Proje": "Project", "Derin öğrenme ile <b>kampüs atıklarının</b> sınıflandırılması": "Classifying <b>campus waste</b> with deep learning",
 "Nasıl geliştirildi?": "How was it built?",
 "<b>Veri:</b> Mersin Üniversitesi kampüsünde ve evde çekilen 549 özgün fotoğraf, TrashNet veri seti ve kampüs zeminleriyle üretilen sentetik görüntüler.":
     "<b>Data:</b> 549 original photos taken on Mersin University's campus and at home, the TrashNet dataset, and synthetic images made with campus ground textures.",
 "<b>Model:</b> İlk sürümde MobileNetV2 (transfer öğrenme) kullanıldı; ResNet50, EfficientNetB0, GrabCut ve CLIP ViT-B/16 ile karşılaştırıldı. Şimdiki model CLIP ViT-L/14 üzerinde doğrusal sınıflandırıcıdır.":
     "<b>Model:</b> The first version used MobileNetV2 (transfer learning) and was compared with ResNet50, EfficientNetB0, GrabCut and CLIP ViT-B/16. The current model is a linear classifier on CLIP ViT-L/14.",
 "<b>Çerçeve:</b> Model fotoğrafın yalnızca ortasına bakar; böylece zemin yerine atığa odaklanır.": "<b>Frame:</b> The model looks only at the centre of the photo, so it focuses on the item rather than the ground.",
 "<b>Doğrulama:</b> Puan için atığın atıldığı kutunun QR etiketi (ya da fotoğrafı) canlı kamerayla çekilir.": "<b>Verification:</b> To earn points, the QR label (or a photo) of the bin used is captured with the live camera.",
 "Gizlilik": "Privacy", "Giriş isteğe bağlı; hesap için yalnızca takma ad ve PIN (şifrelenmiş) tutulur.": "Login is optional; an account stores only a nickname and a PIN (hashed).",
 "Fotoğraflar saklanmaz; yalnızca hesabı olan kullanıcı sonucu “yanlış” diye işaretleyip izin verirse modeli geliştirmek için saklanır.":
     "Photos aren't stored, unless a signed-in user marks a result “wrong” and allows it to be kept to improve the model.",
 "Kutu fotoğrafları saklanmaz; yalnızca tekrar sayılmasın diye özetleri tutulur.": "Bin photos aren't stored; only a fingerprint is kept so they can't be counted twice.",
 # hesabım
 "Atık at (ana sayfa)": "Sort waste (home)", "Hoş geldin": "Welcome",
 "İlk atığını doğru kutuya atıp kutunun fotoğrafını çek; tohumun filizlensin 🌱": "Put your first item in the right bin and photograph the bin; let your seed sprout 🌱",
 "Bugün {n} atık attın, harika gidiyorsun!": "You've sorted {n} items today. Great going!",
 "{n} günlük serin var; bugün bir atık atarsan seri devam eder 🔥": "You're on a {n}-day streak; sort one item today to keep it going 🔥",
 "Bir süredir yoktun; ağacın seni bekliyor. Bugün bir atıkla yeniden başla!": "You've been away a while; your tree is waiting. Start again with one item today!",
 "{ad} seviyesine {n} puan kaldı": "{n} points to {ad}", "En yüksek seviyedesin!": "You're at the top level!",
 "Fakülte seçilmedi": "No faculty chosen", "Kış": "Winter", "İlkbahar": "Spring", "Yaz": "Summer", "Sonbahar": "Autumn",
 "doğrulanmış atık": "verified items", "bu hafta": "this week", "Tema": "Theme", "Sonuç burada görünecek": "Your result will appear here", "Soldan fotoğraf çek, yükle ya da örnek bir atık seç. Atık türü, kutunun rengi ve güven burada çıkar.": "Take or upload a photo on the left, or pick a sample item. The item type, bin colour and confidence appear here.", "Açık temaya geç": "Switch to light theme", "Koyu temaya geç": "Switch to dark theme",
 "🔒 {tema} teması {sev} seviyesinde açılır. Şimdilik önizleme.": "🔒 The {tema} theme unlocks at {sev}. This is a preview.",
 "Sahne mevsime göre değişir: kışın kar, ilkbaharda çiçekler, yazın güneş, sonbaharda dökülen yapraklar.":
     "The scene follows the seasons: snow in winter, blossoms in spring, sunshine in summer, falling leaves in autumn.",
 "Son 14 gün": "Last 14 days", "Her gün kaç atığı doğru kutuya attığın": "How many items you sorted correctly each day",
 "Son 14 günde atılan atıklar": "Items sorted in the last 14 days", "{n} atık": "{n} items", "bugün": "today",
 "Hangi kutuya ne kadar?": "How much in each bin?", "Toplam {n} atık": "{n} items in total",
 "Fakülteni seç, fakültenin yarıştaki ilerlemesini gör": "Choose your faculty to see its progress in the race", "Kaydet": "Save",
 "Kaydedilemedi; biraz sonra tekrar dene.": "Couldn't save; please try again shortly.", "henüz sırada değil": "not ranked yet",
 "Bir üst sırada {f} var; geçmek için {n} puan gerekiyor.": "{f} is one place ahead; {n} points to overtake.",
 "Fakülten yarışta birinci! 🏆": "Your faculty leads the race! 🏆", "İlk atığınla fakülten sıralamaya girer.": "Your first item puts your faculty in the rankings.",
 "fakülteler yarışı": "faculty race", "fakülte puanı": "faculty points", "fakültenin atığı": "faculty items", "senin katkın": "your share",
 "Fakültenin attığı her 10 atık bu ormana bir ağaç ekler; {n} kişi katkı veriyor.": "Every 10 items from your faculty add a tree to this forest; {n} people are contributing.",
 "Rozetler": "Badges", "Son atıkların": "Your recent items", "Henüz atık yok.": "No items yet.",
 "Deneme modu: kalıcı veritabanı bağlı olmadığı için puanlar uygulama yeniden başlayınca sıfırlanır.":
     "Trial mode: no permanent database is connected, so points reset when the app restarts.",
 # yönetici
 "Kutu etiketleri · yönetici": "Bin labels · admin", "Yönetici PIN'i": "Admin PIN", "Giriş": "Enter", "PIN hatalı.": "Wrong PIN.",
 "Çok fazla hatalı deneme.": "Too many failed attempts.", "QR kutu etiketi üret": "Generate QR bin labels",
 "Etiket üretmek için Streamlit Secrets'a **YONETICI_PIN** ve **KUTU_SIRRI** eklenmeli (bkz. README, “QR kutu etiketleri”).":
     "To generate labels, add **YONETICI_PIN** and **KUTU_SIRRI** to Streamlit Secrets (see README, “QR bin labels”).",
 "Her satır bir kutu türü ve konum. Etiketler A4'e altışar basılır; kesip kutunun kapağına ya da ön yüzüne yapıştırın. Her etiketin kendi kodu vardır; aynı yere birden çok kutu için adet artırın.":
     "Each row is a bin type and location. Labels print six per A4 page; cut them out and stick them on the lid or front of the bin. Every label has its own code; raise the count for several bins in one place.",
 "Kutu türü": "Bin type", "Konum": "Location", "Adet": "Count", "Etiketleri üret": "Generate labels",
 "En az bir satıra tür ve konum yazın.": "Fill in a type and location on at least one row.", "{n} etiket hazır.": "{n} labels ready.",
 "Etiketleri indir (PDF, A4)": "Download labels (PDF, A4)", "Kutu listesi (CSV)": "Bin list (CSV)",
 "Kutu listesini sakla: hangi kodun hangi kutuda olduğunu gösterir. Bir etiket kaybolursa yenisini üretmen yeterli.":
     "Keep the bin list: it shows which code is on which bin. If a label goes missing, just generate a new one.",
 # sınıflar, kutular, fakülteler, oyun
 "Plastik": "Plastic", "Kâğıt-Karton": "Paper-Cardboard", "Cam": "Glass", "Metal": "Metal", "Diğer": "Other",
 "Sarı kutu": "Yellow bin", "Mavi kutu": "Blue bin", "Yeşil kutu": "Green bin", "Açık gri kutu": "Light grey bin", "Koyu gri kutu": "Dark grey bin",
 "Denizcilik Fakültesi": "Faculty of Maritime Studies", "Diş Hekimliği Fakültesi": "Faculty of Dentistry", "Eczacılık Fakültesi": "Faculty of Pharmacy",
 "Eğitim Fakültesi": "Faculty of Education", "Fen Fakültesi": "Faculty of Science", "Güzel Sanatlar Fakültesi": "Faculty of Fine Arts",
 "Hemşirelik Fakültesi": "Faculty of Nursing", "İktisadi ve İdari Bilimler Fakültesi": "Faculty of Economics and Administrative Sciences",
 "İlahiyat Fakültesi": "Faculty of Theology", "İletişim Fakültesi": "Faculty of Communication",
 "İnsan ve Toplum Bilimleri Fakültesi": "Faculty of Humanities and Social Sciences", "Mimarlık Fakültesi": "Faculty of Architecture",
 "Mühendislik Fakültesi": "Faculty of Engineering", "Müzik ve Sahne Sanatları Fakültesi": "Faculty of Music and Performing Arts",
 "Sağlık Bilimleri Fakültesi": "Faculty of Health Sciences", "Spor Bilimleri Fakültesi": "Faculty of Sport Sciences",
 "Su Ürünleri Fakültesi": "Faculty of Fisheries", "Tıp Fakültesi": "Faculty of Medicine", "Turizm Fakültesi": "Faculty of Tourism",
 "Yüksekokul / Meslek Yüksekokulu": "School / Vocational School", "Personel": "Staff", "Ziyaretçi": "Visitor",
 "🏫 Kampüs": "🏫 Campus", "🌲 Orman": "🌲 Forest", "🌊 Deniz": "🌊 Sea", "🌸 Bahar": "🌸 Blossom", "🌙 Kampüste gece": "🌙 Campus at night",
 "Tohum": "Seed", "Filiz": "Sprout", "Fidan": "Sapling", "Ağaç": "Tree", "Koru": "Grove", "Orman": "Forest", "Ekosistem": "Ecosystem",
 "İlk adım": "First step", "On atık": "Ten items", "Elli atık": "Fifty items", "Yüz atık": "A hundred items", "Cam avcısı": "Glass hunter",
 "Beş kutu": "All five bins", "Yedi gün": "Seven days", "Model öğretmeni": "Model teacher",
 "İlk atığını doğru kutuya attın": "You sorted your first item correctly", "10 atık attın": "You sorted 10 items", "50 atık attın": "You sorted 50 items",
 "100 atık attın": "You sorted 100 items", "İlk cam atığını attın": "You sorted your first glass item",
 "Beş türün hepsinden atık attın": "You used all five bins", "7 gün üst üste atık attın": "You sorted items 7 days in a row",
 "10 kez geri bildirim verdin": "You gave feedback 10 times",

 # puan düzeni: tanıtma 5, kutuya atma 10
 "✨ +{p} puan: atığı tanıttın. Doğru kutuya atıp kutuyu doğrularsan +{q} puan daha.": "✨ +{p} points for scanning the item. Put it in the right bin and verify the bin for +{q} more.",
 "Hesap açarsan atığı tanıttığın için {p}, kutuya attığın için {q} puan kazanırsın.": "With an account you earn {p} points for scanning an item and {q} for putting it in the bin.",
 "Atığı kutuya attığın anda kutunun Ayrıştır QR etiketini (etiket yoksa kutunun kendisini) canlı çek: +{p} puan. Galeriden fotoğraf seçilemez. {dk} dakika içinde çek.":
     "Right after throwing, take a live photo of the bin's Ayrıştır QR label (or the bin itself if it has none): +{p} points. Gallery photos aren't accepted. Take it within {dk} minutes.",
 "Kutu fotoğrafla doğrulandı": "Bin verified by photo",
 "Hesap isteğe bağlı. Yalnızca bir takma ad ve 4 haneli PIN istenir; e-posta, ad-soyad ya da telefon tutulmaz. Atığı tanıttığında {p} puan, doğru kutuya atıp kutunun QR etiketini ya da fotoğrafını canlı çektiğinde {q} puan kazanırsın.":
     "An account is optional: just a nickname and a 4-digit PIN; no e-mail, name or phone number is stored. You earn {p} points for scanning an item and {q} points for putting it in the right bin and photographing the bin's QR label (or the bin) live.",
 "Ana sayfa": "Home", "tanıtılan atık": "items scanned", "kutuya atılan atık": "items binned", "Atık tanıt": "Scan an item",
 "Atığını tanıt, <b>puanını topla</b>": "Scan your waste, <b>collect points</b>",
 "Tanıttığın her atık {p} puan, doğru kutuya atıp doğruladığın her atık {q} puan.": "Every item you scan earns {p} points; every item you put in the right bin and verify earns {q}.",
 "Bugünkü tanıtma puanı sınırına ulaştın; atığı kutuya atarak puan kazanmaya devam edebilirsin.": "You've reached today's limit for scanning points; you can keep earning by putting items in bins.",
 "tanıtıldı": "scanned", "kutuya atıldı": "binned",
 "Giriş yap / Hesap aç": "Log in / Sign up",
 "Bu atığı bugün zaten tanıttın; yeni bir atıkla devam et.": "You already scanned this item today; carry on with a new one.",
 "Bu atığı bugün zaten kutuya attın; aynı atığın yeni fotoğrafı puan vermez.": "You already binned this item today; a new photo of the same item earns no points.",
}
