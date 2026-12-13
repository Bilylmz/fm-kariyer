# Windows dağıtımı

FM Kariyer'in GitHub EXE yükleyicisi dijital imzasızdır. SmartScreen indirilen dosyanın ve yayıncının itibarını değerlendirir. Yönetici izni istemeyen kurulum bu değerlendirmeyi değiştirmez.

## Ücretsiz MSIX yolu

Microsoft Store sertifikasyondan geçen MSIX paketini imzalar. Bu imza Store üzerinden kurulan uygulamayı kapsar. GitHub EXE'sinin SmartScreen durumu ayrı kalır. Microsoft'un yeni bireysel geliştirici kayıt akışı ücretsizdir ve kimlik doğrulaması gerektirir.

1. Store gönderimi için kimlik, yayıncı ve yayıncı görünen adını Partner Center'dan aynen al. Yerel test için ayrı bir paket kimliği ve test sertifikasına karşılık gelen yayıncı adı kullan.
2. Windows x64 üzerinde Tcl/Tk bileşenini içeren 64 bit Python 3.14 ve Windows SDK MakeAppx kullan. Varsayılan çıktı `kurulum/FM-Kariyer.msix` dosyasıdır. Mevcut bir dosyanın üzerine yazılmaz.
3. Repo kökünden paketi üret.

```powershell
.\kurulum\msix.ps1 -Identity '<Identity Name>' -Publisher '<Publisher>' -PublisherDisplayName '<PublisherDisplayName>' -Version 1.0.0.0
```

Çıktı imzasız Store gönderim adayıdır. Paket mevcut Python ve WebView2 uygulamasını kullanır ve özel EXE kurulum ve kaldırma programlarını içermez. Masaüstü uygulaması için gereken `runFullTrust` Store incelemesine tabidir. Windows 10 testinde WebView2 Runtime'ın mevcut olduğunu doğrula.

## Windows doğrulaması

Windows 11 x64 (26300), Python 3.14.7 ve Windows SDK 10.0.26100 ile 65 test geçti. MakeAppx ile MSIX üretildi ve yeniden açıldı. Paketten çıkarılan Python ile yerel uygulama çalıştı, gerçek bir FM26 kaydı okundu, kariyer verileri yüklendi ve ayarlar paket dizininin dışına yazıldı. FM dosyasının SHA-256 özeti aynı kaldı. Mevcut EXE yükleyicisi yeniden derlendi ve Authenticode durumu `NotSigned` olarak doğrulandı. Ayrı bir yerel test kopyası imzalandı ve güvenilmeyen sertifika zinciri SignTool tarafından reddedildi.

Windows test oturumu AppX kurulumuna ve Windows App Certification Kit'e erişim vermedi. Temiz Windows 10 ve 11 test makinelerinde aşağıdakiler doğrulanana kadar Store hazırlığını tamamlanmış sayma:

- Test kopyasını yalnızca yalıtılmış test makinesinde güvenilen test sertifikasıyla imzala ve standart kullanıcıyla kur. Kurulum, Başlat menüsünden açılış, WebView2, ikinci açılış, kayıt seçici ve CSV/JSON dışa aktarmayı doğrula.
- Ayarların ve listelerin güncelleme sonrasında korunduğunu dene. Mevcut EXE'den geçişi, yan yana kurulumu ve MSIX kaldırıldığında hangi verilerin kaldığını ayrı ayrı kontrol et. AppData sanallaştırması sonuca etki edebilir. Geçiş denemesinde kullanıcı verisinin bir yedeğini kullan.
- Windows App Certification Kit'i çalıştır, sonra Partner Center ile gerçek paket kimliğini ve sertifikasyonu doğrula.

## GitHub EXE imzalama

SignPath Foundation, tüm proje bileşenleri için OSI onaylı bir açık kaynak lisansı ister. FM Kariyer için proje geneline uygulanmış böyle bir lisans bulunamadı. Gömülü `vendor/fmsave` MIT lisansı kendi bileşenini kapsar. Foundation ayrıca imzalanacak biçimin daha önce yayımlanmış olmasını, imzalama politikasını ve MFA'yı şart koşar. Mevcut lisans durumunda başvuru uygunluğu doğrulanamadı.

Gelecekte güvenilir bir imzalama sağlayıcısı kullanılırsa önce EXE'yi derle, dağıtılacak son dosyayı sağlayıcı üzerinden imzala ve zaman damgası ekle. Yüklemeden önce aşağıdaki isteğe bağlı kontrolü çalıştır. Başarıda SHA-256 özeti yazdırılır. İmzasız, güven zinciri doğrulanmayan, zaman damgası eksik veya beklenen yayıncıyla uyuşmayan dosyalar reddedilir.

```powershell
.\kurulum\imza-dogrula.ps1 -Path '.\kurulum\FM Kariyer Kur.exe' -SignTool '<SDK signtool.exe tam yolu>' -Publisher '<beklenen sertifika Subject değeri>'
```

Geçerli bir Authenticode imzası SmartScreen'in ilk indirmede uyarı göstermeyeceğini garanti etmez. Yerel test sertifikaları genel dağıtım için güven sağlamaz.

- [Microsoft SmartScreen itibarı](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)
- [Microsoft MSIX imzalama ve sertifika seçenekleri](https://learn.microsoft.com/en-us/windows/msix/package/signing-package-overview)
- [Ücretsiz bireysel Store kaydı](https://learn.microsoft.com/en-us/windows/apps/publish/whats-new-individual-developer)
- [Paketli masaüstü uygulamalarında AppData](https://learn.microsoft.com/en-us/windows/uwp/porting/desktop-to-uwp-behind-the-scenes)
- [SignPath Foundation koşulları](https://signpath.org/terms)
