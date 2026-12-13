# Windows dağıtımı: MSIX prototipi

FM Kariyer'in GitHub üzerinden indirilen EXE yükleyicisi imzasızdır. Yönetici izni gerektirmeyen kurulum zaten mevcut; UAC ile SmartScreen farklı mekanizmalardır.

## Ücretsiz imzalama yolu

Microsoft Store, sertifikasyondan geçen MSIX paketini kendisi imzalar. Bu yöntem **GitHub'daki EXE'yi imzalamaz**. Store'a EXE/MSI gönderilirse geliştiricinin güvenilir Authenticode imzası gerekir.

1. Partner Center'da uygulama adını ayır ve Package/Identity Name, Publisher ve PublisherDisplayName değerlerini al. Bunları tahmin etme.
2. Windows x64 üzerinde Python 3.14 ve Windows SDK (MakeAppx) kurulu olsun. Repo'nun mevcut derleme bağımlılıkları geçerlidir.
3. Repo kökünden PowerShell ile çalıştır:

```powershell
.\kurulum\msix.ps1 -Identity '<Identity Name>' -Publisher '<Publisher>' -PublisherDisplayName '<PublisherDisplayName>' -Version '1.0.0.0'
```

Çıktı: `kurulum/FM-Kariyer.msix` (imzasız Store gönderim adayı). Bu dosya doğrudan son kullanıcıya dağıtılacak güvenilir imzalı paket değildir. Paketleme sırasında mevcut uygulama ve Python dosyaları kullanılır; özel EXE kurulum/kaldırma programları pakete dahil edilmez. Paket kimliği ve sürüm Partner Center ile eşleşmelidir. `runFullTrust` yeteneği Win32/Python mimarisi için gereklidir ve Store incelemesine tabidir.

## Test kapısı (henüz çalıştırılmadı)

- `python -X utf8 -m unittest discover tests` ve `python kurulum/derle.py` ile mevcut EXE akışını doğrula.
- MSIX üretimini ve manifest/asset doğrulamasını çalıştır; yerel paket testleri için yalnızca kontrollü test makinesinde güvenilen test sertifikası veya Partner Center test dağıtımı kullan. Güvenlik korumalarını kapatma.
- Temiz Windows 10/11 x64 üzerinde standart kullanıcı olarak başlat; WebView2, yerel HTTP sunucusu, kayıt seçme/okuma, ikinci pencere, dışa aktarma, kayıtlı ayarlar, güncelleme/kaldırma ve veri saklama davranışlarını kontrol et. MSIX'in LocalAppData sanallaştırması nedeniyle EXE sürümündeki verilerle uyumluluğu ayrıca test et.
- Windows App Certification Kit ve Store sertifikasyonunu çalıştır. Eski EXE ile yan yana kurulum ve veri geçişi doğrulanana kadar üretime alma.
- GitHub EXE ve MSIX imzalarını ayrı doğrula. Store imzası GitHub EXE için SmartScreen itibarı sağlamaz.

## GitHub EXE için ayrı seçenek

SignPath Foundation ücretsiz imzalama için OSI onaylı açık kaynak lisansı ve diğer uygunluk şartlarını arar. Repo kökünde `LICENSE` bulunamadı; kamuya açık repo olmak tek başına yeterli değildir. Proje sahibinin lisans kararını değiştirmeden başvuru yapma. Uygunluk ve onay alınırsa release akışına entegre et; alternatif olarak güvenilir bir kod imzalama sertifikası gerekir. Yeni imzalı EXE'lerde bile SmartScreen itibarı zamanla oluşabilir. İmzalama anahtarları repoya eklenmemelidir.

Kaynaklar:
- https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options
- https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation
- https://signpath.org/terms

Bu prototip hesap açmaz, ücretli hizmet başlatmaz, sertifika oluşturmaz, paket yayımlamaz.
