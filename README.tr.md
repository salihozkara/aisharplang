# AISharp

[English](README.md) · [CLI kılavuzu](docs/CLI.tr.md) · [Ölçüm rehberi](benchmarks/README.tr.md) · [Katkıda bulunma](CONTRIBUTING.tr.md) · [Apache 2.0 özeti](docs/LISANS.md)

AISharp, ajanların .NET modülleri yazması, sorgulaması ve düzenlemesi için küçük bir dildir. `.ais` dosyası program ağacının kompakt metin gösterimidir. CLI aynı ağacı tip denetimi, etki analizi, düğüm düzenleme ve C# üretimi için kullanır. MSBuild üretilen C# kodunu tüketici projesinin assembly’sine derler.

## Örneği çalıştırma

[.NET 10 SDK’yı kurduktan](https://learn.microsoft.com/tr-tr/dotnet/core/install/) sonra proje kökünde aşağıdaki komutu çalıştırın. Demo gömülü örneği bellekte çalıştırır. Modele, API anahtarına veya veritabanına ihtiyaç duymaz.

```powershell
dotnet run --project src/AISharp -- demo
```

Ödeme çağrısında süreyi 30'dan 45'e değiştirmenin etkisini dosyaya yazmadan görmek için aşağıdaki komutu kullanın. `would_update` kaç çağrının değişeceğini, `sites` örnek yolları, `added_effects` ve `removed_effects` ise giriş metodunun etki kümesindeki farkı gösterir.

```powershell
dotnet run --project src/AISharp -- preview samples/Refunds/Refunds.ais Refund http.send:Payments timeout 30 45
```

C# tüketicisini çalıştırmak için proje kökünde şu komutları kullanın.

```powershell
dotnet build AISharp.slnx
dotnet run --no-build --project samples/Refunds
```

Örnekte C# tarafı `new Api(host).Refund(id)` çağırır. Bellek içi host, ödenmiş sipariş 7 için ödeme istemcisini 30 saniyelik süreyle çağırır. Sipariş 8 için çağrı yapılmaz.

## Bir ajanın kullanacağı akış

```powershell
$cli = 'src/AISharp/bin/Debug/net10.0/AISharp.dll'
$sample = 'samples/Refunds/Refunds.ais'
dotnet $cli effects $sample http.send:Payments
dotnet $cli context $sample Refund
```

`effects` belirtilen etkiyi taşıyan metotları ve her biri için bir çağrı yolunu verir. `uncertain`, etkisi çözülemeyen bir dış çağrı nedeniyle aranan etkiyi taşıyabilecek diğer metotları içerir. `context` tek bir metodun parametrelerini, dönüş tipini, doğrudan çağrılarını ve geçişli etkilerini döndürür. Örnekte HTTP çağrısının yolu `Refund → Submit → PostRefund` şeklindedir.

Aşağıdaki örnek geçici bir kopyada `Submit` metodunun süre argümanını 30’dan 45’e değiştirir.

```powershell
$copy = New-TemporaryFile
Copy-Item -LiteralPath $sample -Destination $copy.FullName -Force
$function = dotnet $cli ast $copy.FullName Submit | ConvertFrom-Json
dotnet $cli edit $copy.FullName Submit /args/1 $function.revision 45
dotnet $cli ast $copy.FullName Submit /args/1
```

`ast` tiplenmiş düğümü ve kaynak revizyonunu JSON olarak döndürür. [AST yolları](docs/CLI.tr.md#ast-yolları) fonksiyon gövdesinden başlar. `.` kök düğümü, `/args/1` ikinci argümanı seçer. `edit` bir tam ifadeyi değiştirir, modülün tamamını tekrar doğrular ve dosyayı atomik olarak yazar. Eski revizyon, geçersiz yol, tip hatası veya etki ihlalinde kaynak korunur. Aynı fiziksel yola normal dosya adıyla erişen CLI düzenlemeleri seri uygulanır.

### Ajan için kısa grup referansları

Ajan tek işlemde aynı eski değere sahip tüm çağrıları değiştirebilir. Aşağıdaki örnek yeni bir kopyayla başlar. Oturum her satır için bir JSON yanıtı verir.

```powershell
$copy = New-TemporaryFile
Copy-Item -LiteralPath $sample -Destination $copy.FullName -Force
@'
{"op":"schema"}
{"op":"find_argument","effect":"http.send:Payments","parameter":"timeout"}
{"op":"apply","group":"g1","current_value":"30","new_value":"45"}
{"op":"done"}
'@ | dotnet $cli session $copy.FullName
```

Bir entegrasyonda önce `schema` yanıtının `guide` alanını ve işlem şemasını alın. İlk kılavuzda modülün sınırlı kataloğu da bulunur. Her turda `schema` isteğini yenileyerek `schema.oneOf` içindeki geçerli işlemleri modele sunun. İlk sorgunun sonucunda `group` referansı, her farklı argüman ifadesi için eşleşme sayısı ve ilk sekiz çağıran/çağrılan çifti vardır. Etkisi belirsiz çağrılar `uncertain` alanında ayrı tutulur.

`apply` grubun **seçilen eski ifadeyle tam eşleşen tüm** çağrılarını değiştirir. Sekiz sınırı yalnızca önizlemeye uygulanır. Eski değer ve yeni ifade JSON dizgesi olmalıdır. Alt küme düzenlemek için aşağıdaki tekil referansları kullanın. Grup oturuma ve dosya revizyonuna bağlıdır. Yeni bir sorgu, `back`, dizi komutu veya başarılı yazma önceki seçimi kaldırır. `schema` seçimi korur.

Metot adına göre inceleme için `{"op":"method_effects","method":"Refund"}` gönderin. Dönen `witnesses` içinden tek bir tam çağrı yolunu `{"op":"done","witness":["Refund","Submit","PostRefund"]}` ile bildirebilirsiniz. Modül politikasını değiştirmek için `{"op":"allow_effects","effects":["db.read:Orders","http.send:Payments"]}` ardından `{"op":"done"}` gönderin. Bu arayüz incelenen metotta gözlenmemiş etkilere izin vermez. Metot `unknown` içeriyorsa politika yazma işlemini sunmaz. Derleyici yine modülün tümünü denetler.

### Bir giriş metoduyla sınırlı düzenleme

Aynı ödeme istemcisini farklı akışlar kullanıyorsa `slice_argument` ile başlangıç metodunu seçin. Aşağıdaki örnek, yeni bir `session` oturumunda özgün Refunds modülünün bir kopyası üzerinde çalışır.

```jsonl
{"op":"schema","scope":"method"}
{"op":"slice_argument","method":"Refund","effect":"http.send:Payments","parameter":"timeout"}
{"op":"apply","group":"g1","current_value":"30","new_value":"45"}
{"op":"done"}
```

Her turda şema isterken aynı `scope` değerini kullanın. Etkiyi bilmiyorsanız önce `method_effects` ile inceleyin. Sonraki şemada aynı metoda ait gözlenen etiketlerle düzenlemeye geçebilirsiniz. Şema, ajanın seçeneklerini belirler. Dosyayı değiştirebilen bir istemci için erişim denetimi sağlamaz.

- `values` her eski ifadeye karşılık gelen çağrı sayısını ve en fazla sekiz örnek yolu verir. Uzun yollarda `...` ara metotların kısaltıldığını gösterir. `method_effects` her etki için bir tam en kısa yol döndürür.
- `shared` bir yardımcı metoda modül içinden, seçilen giriş metoduna uğramadan da ulaşılabildiğini gösterir. Bu durumda aynı eski değere ait tüm eşleşmelerin düzenlemesi engellenir. `outside` dışarıdan gelen çağrının kaynağı, `withheld` engellenen toplam eşleşme sayısıdır. Giriş metodunun kendisini çağıranlar değişikliği görür. Derleyici modül dışındaki C# çağıranlarını göremez.
- Etki etiketi bilinmeyen adaylar `uncertain` içinde kalır. Düzenlenebilir aday yoksa `group` değeri `null` olur. Bir grubun referansını yalnızca alındığı oturumda ve aynı revizyonda kullanın.

Tekil referanslar için `["slice_argument","Refund","http.send:Payments","timeout"]` kullanılabilir. Seçim, aynı etiketin tek bir en kısa yoluyla sınırlanmaz. Erişilebilir tüm yerel dallardaki dış çağrılar değerlendirilir.

### Etkiye ve argüman adına göre tekil düzenleme

`dotnet $cli session $copy.FullName` ile geçici kopyada bir oturum açın. Aşağıdaki iki komutu aynı oturuma ayrı satırlar halinde verin. İlk yanıt, ödeme çağrısındaki `timeout` argümanının `Submit` içinde olduğunu, tipini, mevcut ifadesini ve düzenleme referansını döndürür. İkinci komutta sorgudan gelen referansı kullanın.

```jsonl
["find","http.send:Payments","timeout"]
["set","h1","45"]
```

Oturum, her istek için standart çıktıya bir JSON yanıtı yazar ve girdi kapatıldığında biter. `matches` doğrulanmış eşleşmeleri içerir. `uncertain`, aynı parametreye sahip ve etkisi bilinmeyen çağrıları gösterir. Arama varsayılan olarak dış metot çağrılarını bulur. Etkiyi taşıyan yerel sarmalayıcıların çağrılarını da aramak için dördüncü eleman olarak `"transitive"` verin. Aranan etkinin ve parametrenin adı tam eşleşmelidir.

`["set",["h1","h3"],"45"]` aynı ifadeyi seçili argümanların tamamına atomik olarak uygular. Örtüşen düğümler, tip veya etki ihlali ve eski revizyon dosyaya yazılmadan reddedilir. Başarılı düzenlemeden sonra yeniden sorgulayın. Kısa referans yalnızca onu üreten süreçte anlamlıdır. Dosya revizyonu araç tarafında tutulur.

### Bir metodun etkisini bulma ve modül iznini belirleme

Başlangıç metodunu biliyorsanız `method_effects` çağrısı gözlenen etki etiketlerini ve her etikete ulaşan bir çağrı yolunu döndürür. Örnek modülde `["method_effects","Refund"]` yanıtının `witnesses["http.send:Payments"]` alanı `["Refund","Submit","PostRefund"]` olur. Sözleşmesiz çağrıya ulaşan bir metotta `witnesses["unknown"]` aynı şekilde okunur. İsimleri keşfetmek için `["catalog"]` kullanabilirsiniz. Katalog sıralı ilk 24 metodu ve ilk 24 etki etiketini verir. Kesildiğinde `truncated` alanı `true` olur.

Bir değişiklik yalnızca belirli bir eski değeri kapsıyorsa bu değeri arama sırasında verin. `["find_argument","http.send:Payments","timeout","30"]` yalnızca güncel argüman ifadesi tam olarak `30` olan çağrılara referans üretir. Dördüncü elemanı atladığınızda tüm eşleşen değerleri görebilirsiniz.

`["tools"]` oturumda kullanılabilen işlemleri listeler. `set` ancak bir sorgu düzenlenebilir bir referans ürettiğinde görünür. Kaynak revizyonu değiştiğinde oturum bu referansları düşürür. Ajan entegrasyonu, modelin `set` isteğinde seçebileceği kimlikleri kendisine dönen referanslarla sınırlayabilir.

Modülün tamamına bir etki sınırı uygulamak için oturuma örneğin `["allow_effects",["db.read:Orders"]]` gönderin. Liste mevcut iznin yerini alır. Boş liste `allow pure` üretir. Derleyici tüm modülü denetler. Örnekte `Refund` ayrıca ödeme çağrısı yaptığı için yalnızca okumaya izin veren bu işlem hata döndürür ve kaynağı korur. Başarılı bir güncelleme eski düzenleme referanslarını geçersiz kılar. Kaynak önceki sorgudan sonra değişmişse yeniden okuyun.

## Dil

```text
M Refunds
allow db.read:Orders http.send:Payments
R Order int Id bool Paid
X ReadOrder Order int id ! db.read:Orders
X PostRefund bool int id int timeout ! http.send:Payments
F Eligible bool Order order ! pure = (.Paid order)
F Submit bool int id = (PostRefund id 30)
F Refund bool int id = (if (Eligible (ReadOrder id)) (Submit id) false)
```

| Bildirim | Anlam |
| --- | --- |
| `M name` | Dosyanın ilk bildirimi, modül adı |
| `R name [type field ...]` | C# tarafından da oluşturulabilen sealed record |
| `X name result [type param ...] [! effects]` | C# host’un uygulayacağı dış metot ve güvenilen etki sözleşmesi |
| `F name result [type param ...] [! effects] = expr` | Bir ifadeden oluşan metot ve isteğe bağlı etki üst sınırı |
| `allow effects` | Modüldeki tüm `F` gövdelerine uygulanan etki üst sınırı |

Her bildirim tek satırdır. String dışında `#` ile satır sonuna kadar yorum yazılır. Desteklenen tipler `bool`, `int`, `decimal`, `string` ve modülün record tipleridir. Decimal sabitler `12.5m` biçimindedir. String sabitler JSON kaçışlarını kullanır.

İfadeler önek gösterimi kullanır. Örnekler arasında `(+ a b)`, `(if condition yes no)`, `(Order id true)`, `(.Paid order)` ve `(Submit id)` bulunur. Aritmetik, karşılaştırma, eşitlik ve kısa devreli `&&` / `||` desteklenir. Sayısal işlemlerde her iki taraf aynı tipte olmalıdır. Taşma, tüketici projenin derleyici ayarından bağımsız olarak `OverflowException` üretir. Yerel çağrılar özyinelemeli olabilir.

### Etkilerin anlamı

Etki etiketi `işlem.kip:Kaynak` biçimindedir. Analiz, ulaşılabilir dış çağrıların olası etkilerini toplar. Koşullu dallar ve çağrı döngüleri bu hesaba girer. Her etki için en kısa çağrı yollarından biri döner. Etki sözleşmesi olmayan bir `X` bildirimi `unknown` üretir. `F` üzerindeki `!` ile `allow` yalnızca listelenen etkilere izin verir. Bu sınırlar verilmezse analiz yine çalışır. `pure`, izlenen dış etkiler kümesinin boş olduğunu ifade eder. Örneğin sıfıra bölme yine bir .NET exception üretebilir.

C# host’u veya onun kullandığı NuGet paketi bir güven sınırıdır. Derleyici, `X` üzerindeki etiketi host’un sözleşmesi olarak kabul eder. Gerçek HTTP hedefini veya SQL işlemini çalışma anında denetlemez. Bir güvenlik politikası olarak kullanılacaksa host uygulaması ve izin bildirimleri güvenilen tarafın kontrolünde olmalıdır. Bu prototipte dış metotlar senkrondur.

## Bir .NET projesine ekleme

Bu checkout içinde tüketici projesinin `AISharpSource` özelliğini bir `.ais` dosyasına ayarlayın ve `build/AISharp.targets` dosyasını import edin. Çalışan örnek [Refunds.csproj](samples/Refunds/Refunds.csproj) dosyasındadır. MVP, tüketici projesi başına bir modül derler. Dış metotlar varsa C# tarafı üretilen `IHost` arayüzünü uygular. Üretilen kod `obj/` altında yer alır. CLI üzerinden ayrı olarak `dotnet $cli emit $sample` ile incelenebilir.

## Doğrulama ve token ölçümü

```powershell
python.exe -m unittest discover -s tests -p "test_*.py" -v
python.exe benchmarks/tokens.py
```

Testler Python 3.10+ standart kütüphanesini ve .NET SDK’yı kullanır. Derleme, C# ile davranış eşdeğerliği, geçişli etkiler, bilinmeyen çağrılar, politika ihlalleri, eşzamanlı düzenlemeler ve AST yamasından sonra yeniden derlenen uygulamanın çıktısı doğrulanır. Token ölçümü için Python ortamında ayrıca `tiktoken` gerekir.

| Modül | cl100k_base (AISharp / C#) | o200k_base (AISharp / C#) |
| --- | ---: | ---: |
| Refunds | 99 / 101 | 93 / 97 |
| Pricing | 52 / 63 | 52 / 64 |

Sayaç, elle yazılmış iki modül çiftinin tüm kaynak metnini LF satır sonlarıyla ölçer. Refunds için dış çağrı arayüzü iki tarafta da sayılır. Etki sözleşmeleri AISharp kaynağına dahildir. C# karşılıkları yalın, deyimsel uygulamalardır. Tüketici ve derleyici kodu kapsam dışıdır. Bu ölçüm görev sırasında tüketilen bağlamı veya modelin görevi doğru tamamlama oranını ölçmez.

Etki sorguları ve düzenlemeler için iki yerel modelle ayrıca bir görev karşılaştırması yapıldı. Ölçüm koşulları, görev başına başarı, token toplamları ve ham model yanıtları [AISharp ve C# + Roslyn karşılaştırmasında](benchmarks/AGENT-BENCH.md) yer alır.

Yeni katalog, etki yolları ve düzenleme referanslarıyla tekrarlanan deneyin sonuçları [etki keşfi ölçümünde](benchmarks/ETKI-KESFI.md) yer alır.

Grup referansları ve oturuma göre değişen araç şeması, önceki görevlerde ve üç yeni doğrulama görevinde ölçüldü. [Başarı, token tüketimi ve toplu düzenleme sonuçları](benchmarks/GRUP-OLCUMU.md).

[1.000 ve 10.000 metotluk modüllerde seçim, model başarısı ve derleyici süresi](benchmarks/OLCEK.md) ayrı deneylerle ölçüldü.

## Lisans ve paylaşım

Proje [Apache 2.0](docs/LISANS.md) lisanslıdır. AISharp üzerine bir proje, deney veya araç geliştirirseniz [projenizi paylaşın](https://github.com/salihozkara/aisharplang/issues/new?template=proje-paylas.yml). Formdan gönderdiğiniz mesaj herkese açıktır. Paylaşım tamamen isteğe bağlıdır.
