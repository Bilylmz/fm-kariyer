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

`kalite = 0,75 × rol puanı + 0,25 × CA / 2`

Yalnız bugünü ölçer. PA kaliteye hiç girmez; potansiyel kendi sütununda ve kendi sıralamasındadır.

## 3. Kadro seviyesi

Scout, sen bir sınır yazmadıysan istenen en düşük kaliteyi kadrondan alır: en iyi on birde o mevkide oynayanların en zayıfı. Mevki dizilişte yoksa kadronun o mevkideki en iyisi, o da yoksa ilk 11 ortalaması kullanılır. Bu sınırın altındaki oyuncu, ne kadar ucuz olursa olsun sıralamaya girmez (potansiyel, genç ve serbest sıralamaları dışında).

## 4. Beklenen değer ve maaş

Kayıttaki bütün erkek oyunculardan, mevki grubuna ve kaliteye göre ortanca değer ve ortanca maaş eğrisi çıkarılır. "Bu kalitede ortanca £26 mn" bu eğridir. Eğri her kayıtta o kaydın piyasasından yeniden hesaplanır.

## 5. Fiyat/performans (0–100)

Kaliteyi değere bölmek ucuz ve vasat oyuncuları öne çıkarırdı. Bunun yerine üç parça çarpılır:

`F/P = 100 × kalite payı^0,6 × ucuzluk^0,4 × (0,8 + 0,2 × ek puan)`

- **Kalite payı:** istenen seviyenin 6 puan altında 0, o mevki grubunun en iyi binde birinde 1. Çarpım olduğu için düşük kalite, düşük fiyatla telafi edilemez.
- **Ucuzluk:** beklenen fiyatın gerçek fiyata oranı, logaritmik ölçekte. Beklenenin sekizde biri ya da altı 1; beklenen fiyat 0,5; sekiz katı 0. %65 değer, %35 maaş. Maaş bilinmiyorsa yalnız değer kullanılır; değer bilinmiyorsa puan verilmez.
- **Ek puan:** yaş (%50; 28'den, kalecide 31'den sonra düşer), gelişme payı PA − CA (%25) ve sözleşme süresi (%25; 6 ay içinde biten ya da serbest tam, 12 ay içinde biten %60). Toplam etkisi en çok beşte birdir.

Koşulsuz serbest kalma bedeli okunabiliyor ve değerden düşükse bedel olarak o kullanılır.

## 6. Sıralamalar

| Sıralama | Kural |
|---|---|
| Fiyat/performans | F/P puanı |
| En kaliteli | Yalnız kalite |
| Hazır transfer | Kadro seviyesini en az 1 puan aşan, 30 yaşını (kalecide 34) geçmemiş, değeri ve maaşı bilinenler; kalite sırası |
| Düşük maliyet | Değer + haftalık maaş × 52 × seçilen yıl. Serbest oyuncunun maaşı bilinmediği için benzerlerinin ortancası alınır ve ≈ ile gösterilir |
| Potansiyel | 23 yaş ve altı, PA sırası |
| Genç yetenek | 21 yaş ve altı; %50 potansiyel, %30 bugünkü kalite, %20 ucuzluk |
| Serbest | Kulübü olmayanlar, kalite sırası |
| Sözleşmesi biten | 12 ay içinde bitenler, F/P sırası |

**Gelmesi olası oyuncular** seçeneği bir tahmindir: itibarı, kadrondaki en tanınmış oyuncununkinden 500 puandan fazla yüksek olanları gizler. Oyuncunun gelme isteği kayıttan okunamaz.

## 7. Kadrodaki oyuncunun yerine

Aday, aynı mevki ve aynı rolde hem rol puanı hem de en az 1 puanla kalite olarak daha iyiyse **hazır transfer** listesine girer. PA burada hiç kullanılmaz. Bugün daha iyi olmayan ama 21 yaş ve altında, PA'sı mevcut oyuncudan yüksek ve en az 10 puan gelişebilecek oyuncular ayrı bir **gelecek yatırımı** listesindedir.

## 8. Kadro analizi

En iyi on bir, toplam kaliteyi en yükseğe çıkaran yerleştirmedir (Macar yöntemi). Bir oyuncu ancak yeterliliği 12 ve üstü olan mevkiye yazılır. İkinci on bir, kalan oyunculardan aynı şekilde kurulur. Transfer öncelikleri şu puanların toplamıdır: ilk 11 ortalamasının altında kalmak (fark kadar), yedeğin 8 puandan fazla geride olması (farkın 0,3'ü) ya da hiç olmaması (5), 31 yaş ve üstü (3; kalecide 34), kiralık olmak (4), sözleşmenin 12 ay içinde bitmesi (4). Mevkide oynayabilen kimse yoksa 20.

## Kayıttan okunamayanlar

Bu bilgiler FM26 kaydından güvenilir biçimde çıkarılamıyor; uygulama tahmin etmek yerine "bilinmiyor" der ya da filtreyi hiç sunmaz:

- kulübün isteyeceği bedel, oyuncunun gelme isteği, gelen teklifler
- transfer listesinde ya da kiralık listesinde olma durumu
- bütün oyuncuların yaklaşık dörtte birinin değeri, yedide birinin sözleşme bitişi
- puan tablosu kayıtta tutulmayan liglerdeki kulüplerin ligi (ülke filtresi bunlarda da çalışır)
- bazı taktik rollerinin adı
- oyunda seçilen para birimi ve kuru; tutarlar sterlin tutulur

Ülke ve lig adları kayıtta yazı olarak bulunmaz. Veri tabanı numaraları `veri/ulkeler.json` ve `veri/ligler.json` ile eşlenir; tanınmayan ülke "Ülke #numara", tanınmayan lig en tanınmış iki kulübüyle gösterilir.
