# Etki düzenleme ölçümleri

[AISharp ana sayfası](../README.tr.md)

Bir ajanın diğer çağrılara dokunmadan iki çağrıyı değiştirmek için ne kadar bilgiye ihtiyacı var? Bu deneylerde ajanın kullanabildiği araçları ve hedef çağrıların çevresindeki ilgisiz kod miktarını değiştirerek sonuçları karşılaştırdık.

Her karşılaştırmada ajana AISharp ve C# için aynı araçları sunduk. Her iki dilde de dış metotların bildirdiği etki sözleşmelerine güvendik. [Roslyn bağdaştırıcısı](roslyn/), derleyicinin çözümlediği bağları ve bu örneklerde kullanılan sınırlı sayıdaki C# yapısına özel bir etki analizini kullanıyor. Bu sonuçlardan genel C# geliştirme süreçleri hakkında çıkarım yapmak güç.

## Neler değişti?

[İlk görevler](tasks/) ve [ayrı tutulan görev çeşitleri](holdout/), argüman düzenlemeyi, modül izinlerini ve bir çağrının izini etki sözleşmesi olmayan bir dış metoda kadar sürmeyi kapsıyor. [İlk ölçüm](AGENT-BENCH.md) ve [etki keşfi deneyleri](ETKI-KESFI.md), yönergelerin, kullanılabilen işlemlerin ve yanıt şemalarının birlikte nasıl değiştiğini gösteriyor.

[Grup referanslarıyla](GRUP-OLCUMU.md) ajan, belirli bir argüman değerine sahip çağrıları seçip birlikte düzenleyebiliyor. Tablonun her satırı altı görevi, iki modeli (3B ve 4B) ve model başına üç seed değerini kapsıyor. Token toplamlarına başarısız denemeler de dahil.

| Arayüz | AISharp başarı | AISharp model tokenı | C# + Roslyn başarı | C# + Roslyn model tokenı |
| --- | ---: | ---: | ---: | ---: |
| Tekil referanslar | 28/36 | 54.346 | 27/36 | 50.745 |
| Grup referansları | 36/36 | 23.820 | 36/36 | 24.086 |

## Ölçek deneyinde neyi ölçtük?

[Ölçek deneyinde](OLCEK.md) aynı düzenlemeyi 1.000 ve 10.000 yerel metot içeren iki modülde tekrarladık. Ajanın yalnızca `Checkout` metodundan ulaşılabilen ve zaman aşımı süresi 30 olan ödeme çağrılarında bu süreyi 45 yapması gerekiyor. İlgili dalın boyutu sabit kalıyor. Her koşuda çıktı dosyası beklenen dosyayla birebir eşleşmeli ve ajan görevi `done` ile bitirmeli.

* **Kaynak kodun token sayısı** dosyanın tamamını kapsıyor. Farklı zaman aşımı süreleri içeren 10.000 metotluk örnekte [kaydedilen değerler](scale-tools.json) AISharp için 139.130, C# için 169.151 token.
* **Araç yanıtının token sayısı** tek bir kompakt JSON yanıtını kapsıyor. Aynı örnekte modül genelindeki aramanın yanıtı her iki dilde de 18.072 token, `Checkout` metodundan başlayan aramanın yanıtı ise 65 token. İki sorgu farklı çağrı kümelerini seçiyor. Hem kaynak kodun hem de araç yanıtının token sayısını `o200k_base` ile ölçtük.
* **Model tokenı** tüm turlarda sunucunun bildirdiği giriş ve çıkış tokenlarının toplamı. Tekrar gönderilen konuşma geçmişi de bu toplama dahil. Her iki dilde de 12 koşunun tamamı başarılı oldu. AISharp için 13.446, C# için 14.922 token kullanıldı. Araç trafiğini bu toplamlara eklemek, sonraki istemlerde yer alan araç yanıtlarını iki kez saymaya yol açar.

Son koşuları modele, metot sayısına ve seed değerine göre eşleştirdik. **12 çiftin dokuzunda hem modelin hem de araçların yanıtları birebir aynıydı.** 3B modelin 1.000 metotluk modülde çalıştığı üç çiftte C# tarafında fazladan birer `method_effects` çağrısı vardı. Toplam 1.476 tokenlık farkın 1.449’u (%98,2) bu üç çiftten kaynaklandı.

İlk 3B pilotunda 12 koşunun hiçbiri başarılı olmadı. 4B pilotu dört kayıttan sonra sunucu hatası nedeniyle durdu. Her iki pilotu da nihai sonuçların dışında tuttuk. Son koşularda yönergeleri, araç kataloğunu ve yanıt şemasını güncelledik. Görevi geliştirme sırasında görmüştük. Aynı görevi farklı seed değerleriyle tekrarlamak, modellerin yeni görevlerde nasıl performans göstereceği hakkında sınırlı bilgi veriyor.

## Ölçümleri tekrarlama

Aşağıdaki komutları proje kökünde Python 3.10 veya daha yeni bir sürümle çalıştırın. Bu kontroller model başlatmadan kayıtlı koşuları okur.

```sh
python -X utf8 benchmarks/compare_discovery.py
python -X utf8 benchmarks/compare_discovery.py --stage grouped
python benchmarks/slice_scale.py --agents
```

Ölçek deneyinin örnek dosyalarını yeniden üretmek için .NET 10 SDK kullanın ve Python ortamınıza `tiktoken` paketini kurun. Grup ölçümü, bir arama ve bir düzenleme sırasında gönderilen isteklerle alınan yanıtların toplam token sayısını verir. Metot kapsamlı ölçüm ise her arama yanıtının token sayısını ayrı ayrı gösterir.

```sh
dotnet build AISharp.slnx -c Release
dotnet build benchmarks/roslyn/RoslynBench.csproj -c Release
python benchmarks/agent_bench.py --self-test
python benchmarks/agent_bench.py --suite holdout --self-test
python benchmarks/group_scale.py
python benchmarks/slice_scale.py
```

Modelleri yeniden çalıştırmak için [sunucu kurulum adımlarını](AGENT-BENCH.md#tekrarlama) izleyin. Her model için `serverUrl` değişkenine sunucunun temel URL’sini, `newFile` değişkenine ise yeni ve ayrı bir çıktı dosyasının yolunu verin.

```sh
python benchmarks/agent_bench.py --suite scale --interface scoped --protocol named --url "$serverUrl" --result "$newFile"
```
