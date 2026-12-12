# AISharp komut satırı kılavuzu

[AISharp ana sayfası](../README.tr.md)

AISharp, `.ais` modüllerini denetler, bildirilen etkileri çağrı zinciri boyunca izler, düzenlemeleri doğrular ve .NET 10 için C# kodu üretir. Bu önizleme sürümü her seferinde tek bir modül işler.

Komut satırı aracını kurmadan denemek için proje kökünde `aisharp` yerine `dotnet run --project src/AISharp --` kullanın. Örneğin `dotnet run --project src/AISharp -- demo` yerleşik örneği bellekte çalıştırır.

## Tam bir modül örneği

Aşağıdaki kodu `Mail.ais` adıyla kaydedin. Dış fonksiyon (`X`), uygulamanın sağlayacağı bir işlemi bildirir. Yerel fonksiyon (`F`), bu işlemi önek gösterimiyle çağırır. Modül yalnızca `allow` satırında belirtilen etkiye izin verir.

```text
M Mail
allow http.send:Mail
X Send bool int id int timeout ! http.send:Mail
F Deliver bool int id = (Send id 30)
F Welcome bool int id = (Deliver id)
```

```sh
aisharp check Mail.ais
aisharp context Mail.ais Welcome
aisharp preview Mail.ais Welcome http.send:Mail timeout 30 45
aisharp emit Mail.ais Mail.g.cs
```

`preview`, `Welcome → Deliver → Send` yolunda değişikliğin uygulanabileceği tek bir çağrı bulur. Önerilen değişikliği bellekte modülün tamamı üzerinde doğrular. `added_effects` ve `removed_effects`, seçilen giriş metodunun etkilerindeki değişiklikleri gösterir. `would_update` sıfırsa değişikliğe uygun bir çağrı yoktur. Değiştirilmesi engellenen değerler için `shared` alanına, etki sözleşmesi bulunmayan çağrılar için `uncertain` alanına bakın. AISharp yeni ifadenin tipini yalnızca değişikliğin uygulanabileceği bir hedef bulduğunda denetler.

Üretilen kodun ad alanı `AISharp.Generated.Mail` olur. C# tarafında `IHost.Send(int id, int timeout)` metodunu uygulayın ve `new Api(host)` ile bir örnek oluşturun. AISharp dış fonksiyonların etki bildirimlerine güvenir. Uygulamanın gerçekte hangi işlemleri yaptığını izlemez.

## Komutlar

| Komut | İşlevi |
| --- | --- |
| `demo` | Yerleşik bir modülü inceleyip geçerli bir düzenlemeyi ve bir tip hatasını denemenizi sağlar. |
| `check FILE` | Modülü doğrular ve bildirim sayılarını döndürür. |
| `effects FILE [EFFECT]` | Etkileri ve her etiket için en kısa yollardan birini döndürür. Etki sözleşmesi bulunmayan bir dış çağrının etkisi `unknown` olur. |
| `context FILE METHOD` | Parametreleri, sonucu, doğrudan çağrıları ve erişilebilen etkileri gösterir. |
| `preview FILE METHOD EFFECT PARAMETER CURRENT NEW` | Argüman değişikliğini dosyaya yazmadan doğrular. İki ifadenin her birini komut satırında tek bir argüman olarak verin. |
| `ast FILE FUNCTION [PATH]` | Tip bilgisiyle birlikte bir alt ağacı ve kaynak dosyanın baytlarından hesaplanan SHA-256 revizyonunu okur. |
| `edit FILE FUNCTION PATH REVISION EXPRESSION` | Alt ağacı yalnızca revizyon hâlâ eşleşiyorsa değiştirir. |
| `emit FILE [OUTPUT.cs]` | C# kodunu standart çıktıya yazar veya belirtilen C# dosyasının üzerine yazar. |
| `session FILE` | Standart girdiden her satırda bir JSON isteği okur. Yazma işlemleri doğrudan belirtilen dosyayı değiştirir. |

Boşluk içeren ifadeleri tırnak içine alın. Oturum dışındaki komutlar hata durumunda hatayı standart hata akışına (`stderr`) yazar ve sıfırdan farklı bir çıkış koduyla sonlanır.

## AST yolları

CLI’da `.`, seçilen fonksiyonun gövdesindeki soyut söz dizimi ağacının (AST) kökünü gösterir. Alt düğümlere ulaşmak için JSON Pointer yol parçalarını kullanın. Dizi indisleri sıfırdan başlar. `/args/0` ilk argümanı, `/args/1` ikinci argümanı seçer.

Örneğin `aisharp ast Mail.ais Deliver .` komutu `(Send id 30)` çağrısının tamamını gösterir. `aisharp ast Mail.ais Deliver /args/1` ise aynı çağrıda `timeout` parametresine verilen `30` ifadesini seçer.

[JSON Pointer standardı (RFC 6901, İngilizce)](https://www.rfc-editor.org/rfc/rfc6901)

## Oturum örneği

`Mail.ais` dosyasının bir kopyası üzerinde çalışın. `aisharp session Mail.ais` komutunu çalıştırın ve aşağıdaki satırları sırayla gönderin. Örnekteki `g1` yerine kendi oturumunuzun döndürdüğü grup kimliğini kullanın.

```jsonl
{"op":"schema","scope":"method"}
{"op":"slice_argument","method":"Welcome","effect":"http.send:Mail","parameter":"timeout"}
{"op":"apply","group":"g1","current_value":"30","new_value":"45"}
{"op":"done"}
```

Her isteğin yanıtını okuduktan sonra bir sonraki isteği gönderin. Oturum hataları `error` alanı içeren bir JSON nesnesi olarak döner. Çıkmak için standart girdiyi (`stdin`) kapatın. Entegrasyonlar her adımda aynı kapsamla `schema` sorgusu göndererek bir kılavuz ve eylem şeması alabilir. Kapsam, eylem seçimine rehberlik eder ve dosya erişimini kısıtlamaz.

- `slice_argument`, seçilen kök metottan ulaşılabilen tüm yerel çağrı dallarını inceler. Bir daldaki yardımcı fonksiyona o dalın dışından, seçilen kökten geçmeden de ulaşılabiliyorsa aynı eski değere sahip tüm eşleşmelerin değiştirilmesi engellenir. Kök metodu çağıranlar değişiklikten etkilenir. Analiz, yerel yardımcı fonksiyonlara modül dışından yapılan çağrıları göremez.
- `find_argument`, `effect` ve `parameter` ile birlikte kullanıldığında modülün tamamını arar. Önizleme yalnızca ilk sekiz konumu gösterse bile grup, seçilen ifadeyle eşleşen **tüm** konumları kapsar. `back` seçimi iptal eder.
- `method_effects`, `method` parametresini alır. Etki etiketlerini ve bu etkilere ulaşan örnek çağrı yollarını döndürür. Bir yol sorgusunu yanıtlamak için `done` ile birlikte tek bir eksiksiz `witness` dizisi gönderin. Modülün etki politikasının tamamını değiştirmek için önce etkileri inceleyin, ardından `allow_effects` ile bir `effects` dizisi gönderin. Bilinmeyen etkiler, etiketlerle tanımlanan bu politika değişikliğini engeller.
- Başarılı bir yazma işleminden sonra güncel referansları almak için sorguyu tekrarlayın. Eski bir revizyon, çakışan düzenlemeler, tip uyuşmazlığı veya politika ihlali yazmayı engeller. Düzenleme kilidi yalnızca aynı dosya yolunu kullanan ve kilide uyan CLI süreçleri arasında geçerlidir.

## Lisans

AISharp [Apache 2.0](LISANS.md) lisansıyla yayımlanır. AISharp ile geliştirdiğiniz bir [projeyi paylaşabilirsiniz](https://github.com/salihozkara/aisharplang/issues/new?template=proje-paylas.yml). Paylaşım herkese açık ve tamamen isteğe bağlıdır.
