# Puanlama mantığı

Buradaki bütün puanlar FM Kariyer'in kendi hesabıdır. Football Manager'ın resmî rol puanı değildir. Hesaplar sabit kurallarla yapılır; yapay zekâ modeli, internet ya da rastgelelik yoktur. Aynı kayıt her zaman aynı sonucu verir.

Ağırlıkların ve sınırların tamamı [`veri/puanlama.json`](../veri/puanlama.json) dosyasındadır. Dosyayı değiştirip uygulamayı yeniden açmak yeterlidir. Hesaplar `core/scoring.py`, sıralamalar `core/scout.py`, kadro analizi `core/squad.py` içindedir.

## 1. Rol puanı (0–100)

Her rolün özellik ağırlıkları vardır. Puan, oyuncunun 1–100 ölçeğindeki iç özellik değerlerinin ağırlıklı ortalamasıdır. Ekranda görünen 1–20 değerleri aynı özelliklerin yuvarlanmış hâlidir.

- Okunamayan özellik sıfır sayılmaz, hesaptan çıkar. Ağırlığın %70'inden azı okunabildiyse puan verilmez.
- Sonuç, oyuncunun o mevkideki yeterliliğiyle (1–20) çarpılır: 18+ ×1,00; 15+ ×0,97; 12+ ×0,92; 9+ ×0,82; 5+ ×0,65; daha azı ×0,40.
- CA ve PA rol puanına girmez.

Rol seçilmezse oyuncunun o mevkide en yüksek puan aldığı rol kullanılır.

## 2. Kalite (0–100)

`kalite = 0,45 × (rol puanı − mevki farkı) + 0,45 × CA / 2 + 0,10 × istikrar`

Yalnız bugünü ölçer. PA ve yaş kaliteye hiç girmez. CA ya da istikrar okunamadıysa sıfır sayılmaz, hesaptan çıkar.

**Dayanağı.** İlk sürümdeki 0,75 rol + 0,25 CA bir tercihti. Gerçek bir kayıttaki maç puanı ortalamalarıyla sınandı (bu sezon 9.041 oyuncu, denetim için ayrılan önceki sezon 11.678 oyuncu). Aynı takımın oyuncuları arasında kalite ile maç puanının ilişkisi:

| Ağırlık | Bu sezon | Denetim sezonu |
|---|---|---|
| 0,75 rol + 0,25 CA (eski) | 0,323 | 0,307 |
| 0,50 rol + 0,50 CA | 0,341 | 0,317 |
| 0,45 rol + 0,45 CA + 0,10 istikrar | **0,391** | **0,381** |

İlişki yedi mevki grubunun hepsinde ve iki sezonda da yükseldi. Dayanak tek kayıttır.

**Mevki farkı.** Aynı CA'daki beklerin en iyi rol puanı ortalama 1,8 düşük, stoperlerinki 1,2 yüksek, kalecilerinki 0,5 düşüktür. Bu fark çıkarılmazsa stoperler listelerde haksız yere öne geçer, bekler de kadro analizinde hep zayıf görünür.

## 3. Kadro seviyesi

Scout, sen bir sınır yazmadıysan istenen en düşük kaliteyi kadrondan alır: en iyi on birde o mevkide oynayanların en zayıfı. Mevki dizilişte yoksa kadronun o mevkideki en iyisi, o da yoksa ilk 11 ortalaması kullanılır. Bu sınırın altındaki oyuncu, ne kadar ucuz olursa olsun sıralamaya girmez (potansiyel, genç ve serbest sıralamaları dışında).

## 4. Beklenen değer ve maaş

Kayıttaki bütün erkek oyunculardan, mevki grubuna ve kaliteye göre ortanca değer ve ortanca maaş eğrisi çıkarılır. "Bu kalitede ortanca £26 mn" bu eğridir. Eğri her kayıtta o kaydın piyasasından yeniden hesaplanır.

## 5. Bedel: bilinen en düşük tutar

Kulübün isteyeceği fiyat kayıtta yoktur. Uygulama yalnız kayıttan doğrulanabilen en düşük tutarı kullanır:

- Kulüpsüz oyuncu: 0.
- Piyasa değeri ya da bize açık bir serbest kalma maddesi, hangisi düşükse. Genel madde herkese, yurt dışı maddesi başka ülkenin kulübüne, yurt içi maddesi aynı ülkenin kulübüne açıktır. Küme düşme, yükselememe, üst lig ve anlamı doğrulanamayan süreli maddeler profilde görünür ama hesaba girmez.

Şu durumlarda bedel **doğrulanamamış** sayılır. Oyuncu kaybolmaz, ayrı listede kaliteye göre sıralanır; hiçbir zaman bedelsiz ya da bütçeye uygun sayılmaz, F/P puanı almaz:

- Oyun, 31 yaş ve üstündeki uzun sözleşmelilere değer yerine sabit bir yer tutucu yazar.
- Sözleşme bitişi okunamadıysa yazılı değer benzerlerinin yüzlerce kat altında olabiliyor.
- Oyun değeri serbest kalma maddesiyle sınırlar. Değer, bize **kapalı** bir maddenin tutarındaysa gerçek düzeyi bilinmez.

"Bedele pay" ve "Maaş tahminine pay" alanları, pazarlık payını yüzde olarak bütçe karşılaştırmasına ve toplam maliyete ekler. Finans ekranında ikisi de elle değiştirilebilir.

## 6. Yeni maaş tahmini

Bugünkü maaş, senin kulübünde isteyeceği maaş değildir; ikisi ayrı gösterilir. Tahmin, kayıtta son bir yılda imzalanan sözleşmelerden öğrenilir (CA, oyuncu itibarı, kulüp itibarı, yaş, kulübün ve ülkenin maaş düzeyi). Bugünkü maaş tahminden yüksekse ikisi harmanlanır.

Denetim: kayıttaki, anlaşması yapılmış ama henüz gerçekleşmemiş 228 transferde ortalama hata (logaritmik) 0,36; bugünkü maaş kullanılsaydı 0,50. Gerçek maaşların yarısı tahminin 0,85–1,4 katı arasındaydı; profildeki aralık budur. Dörtte biri daha yüksektir.

## 7. Gelme olasılığı tahmini

Oyuncunun gelme isteği kayıtta yoktur. Puan şu parçaların ağırlıklı ortalamasıdır; bilinmeyen parça hesaptan çıkar ve hiçbir parça tek başına elemez: oyuncu itibarı (35), kulübünün itibarı (20), iki ligin itibarı (10), tahmini maaşının kadronun üst düzey maaşına oranı (15), bedelin bütçeye oranı (10), kalan sözleşme (10). 29 yaşından sonra itibar farkına hoşgörü artar.

Düzeyler: yüksek 65+, orta 45+, düşük 30+, çok düşük. Varsayılan ayar yalnız "çok düşük" olanları gizler, kaç kişinin gizlendiğini söyler ve kapatılabilir.

Denetim: gerçekten anlaşılmış 255 transferin %2,7'si 30'un altında kalıyor, yani yanlışlıkla gizlenirdi. Üst düzey kulüplerin oyuncuları rastgele orta düzey kulüplerle eşleştirildiğinde %96'sı gizleniyor. Bu yalnız "gerçekleşen transferlere benziyor mu" ölçüsüdür, yüzde olarak gelme ihtimali değildir.

Başka bir kulüple anlaşmış oyuncular bütün sıralamalardan çıkarılır ve sayıları yazılır.

## 8. Fiyat/performans (0–100)

Kaliteyi değere bölmek ucuz ve vasat oyuncuları öne çıkarırdı. Bunun yerine parçalar çarpılır:

`F/P = 100 × kalite payı^0,6 × ucuzluk^0,4 × süre^0,5 × (0,9 + 0,1 × ek puan)`

- **Kalite payı:** istenen seviyenin 6 puan altında 0, bütün oyuncuların en iyi binde birinde 1. Çarpım olduğu için düşük kalite, düşük fiyatla telafi edilemez.
- **Ucuzluk:** beklenen fiyatın bilinen bedele oranı, logaritmik ölçekte. Beklenenin sekizde biri ya da altı 1; beklenen fiyat 0,5; sekiz katı 0. %65 bedel, %35 tahmini yeni maaş.
- **Süre:** seçtiğin yılların ne kadarında bugünkü seviyede kalacağı. 33 yaşından (kalecide 36) sonraki her yıl 0,15 kayıp varsayılır. Bu bir varsayımdır; ilk yıl her zaman tamdır ve bugünkü kaliteyi düşürmez. Maliyet süresini 1 yıl seçersen yaşın etkisi kalmaz.
- **Ek puan:** gelişme payı PA − CA (%50) ve biten sözleşme (%50).

## 9. Sıralamalar

| Sıralama | Kural |
|---|---|
| Fiyat/performans | F/P puanı |
| Elit fırsatlar | Dünyanın en tanınmış 30 kulübünün en iyi on birlerindeki alt çeyrek kalitesini (ya da yazdığın en az kaliteyi) geçenler; kalite sırası. Geçenler azsa liste hemen altındakilerle 60 oyuncuya tamamlanır; kaç kişinin geçtiği ve her oyuncunun farkı yazılır. En az kaliteyi sen yazdıysan sınır kesindir |
| En kaliteli | Yalnız kalite |
| Hazır transfer | Kadro seviyesini en az 1 puan aşanlar; kalite sırası. Otomatik yaş sınırı yoktur, yaşı sen sınırlarsın |
| Düşük maliyet | Bilinen bedel + tahmini yeni maaş × 52 × seçilen yıl |
| Potansiyel | 23 yaş ve altı, PA sırası |
| Genç yetenek | 21 yaş ve altı; %50 potansiyel, %30 bugünkü kalite, %20 ucuzluk |
| Serbest | Kulübü olmayanlar, kalite sırası |
| Sözleşmesi biten | 12 ay içinde bitenler, F/P sırası |

Ülke ya da lig seçmezsen kayıttaki bütün erkek oyuncular taranır; ligi bilinmeyen kulüpler de buna dahildir.

## 10. Kadrodaki oyuncunun yerine

Aday, aynı mevki ve aynı rolde hem rol puanı hem de en az 1 puanla kalite olarak daha iyiyse **hazır transfer** listesine girer. PA burada hiç kullanılmaz. Bugün daha iyi olmayan ama 21 yaş ve altında, PA'sı mevcut oyuncudan yüksek ve en az 10 puan gelişebilecek oyuncular ayrı bir **gelecek yatırımı** listesindedir.

## 11. Kadro analizi

En iyi on bir, toplam kaliteyi en yükseğe çıkaran yerleştirmedir (Macar yöntemi). Bir oyuncu ancak yeterliliği 12 ve üstü olan mevkiye yazılır. İkinci on bir, kalan oyunculardan aynı şekilde kurulur. Transfer öncelikleri şu puanların toplamıdır: ilk 11 ortalamasının altında kalmak (fark kadar), yedeğin 8 puandan fazla geride olması (farkın 0,3'ü) ya da hiç olmaması (5), 31 yaş ve üstü (3; kalecide 34), kiralık olmak (4), sözleşmenin 12 ay içinde bitmesi (4). Mevkide oynayabilen kimse yoksa 20.

## Kayıttan okunamayanlar

Bu bilgiler FM26 kaydından güvenilir biçimde çıkarılamıyor; uygulama tahmin etmek yerine "bilinmiyor" der ya da filtreyi hiç sunmaz:

- kulübün isteyeceği bedel, oyuncunun gelme isteği, gelen teklifler
- transfer listesinde ya da kiralık listesinde olma durumu
- birkaç kulübün itibarı (kayıtta 1 yazar; bilinmeyen sayılır)
- bütün oyuncuların yaklaşık dörtte birinin değeri, yedide birinin sözleşme bitişi
- puan tablosu kayıtta tutulmayan liglerdeki kulüplerin ligi (ülke filtresi bunlarda da çalışır)
- bazı taktik rollerinin adı
- oyunda seçilen para birimi ve kuru; tutarlar sterlin tutulur

Ülke ve lig adları kayıtta yazı olarak bulunmaz. Veri tabanı numaraları `veri/ulkeler.json` ve `veri/ligler.json` ile eşlenir; tanınmayan ülke "Ülke #numara", tanınmayan lig en tanınmış iki kulübüyle gösterilir.
