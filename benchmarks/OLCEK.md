# Büyük modüllerde metot kapsamlı düzenleme

[Ölçüm rehberi](README.tr.md)

**10.000 yerel metot içindeki iki hedef çağrı, iki motorda da doğru değiştirildi.** AISharp’ta iki modelin altı denemesi için toplam token tüketimi 1.000 metotta 6.579, 10.000 metotta 6.867 oldu. Kaynak on kat büyürken tüketim %4,4 arttı. Bu deneyde ilgili dalın boyutu sabit kaldı.

## 1. Seçim neyi kapsıyor?

Başlangıç metodu `Checkout`. Ajanın, ulaşılabilir `http.send:Payments` çağrılarındaki `timeout` argümanını sadece mevcut ifade `30` ise `45` yapması gerekiyor. `Checkout → Charge → Pay → Send` ve `Checkout → Retry → Resend → Send` iki hedef yol. Aynı kaynağa giden 15 saniyelik çağrı, başka kaynağa giden 30 saniyelik çağrı ve ilgisiz tüm metotlar korunmalı. C# tarafında ikinci çağrının adlandırılmış argümanları ters sırada.

`method_effects` etki başına bir kısa yol verir. Bu modülde ödeme etkisi için dönen yol `Checkout → Fast → Send` olur. Bu yolun süresi 15 olduğu için yalnızca onu izlemek iki hedefi de kaçırır. `slice_argument` başlangıçtan erişilebilen tüm yerel metotların bağlı argümanlarını tarar. Tek bir çağrı yerine her kaynak düğümü bir kez sayılır. Kapsamın dışından gelen kenarlar da kontrol edilir. Başlangıcı atlayarak erişilebilen ortak bir yardımcıdaki değer, gruptaki diğer eşleşmeleriyle birlikte yazmaya kapatılır.

### Araç yanıtının boyutu

| Yerel metot | İlgisiz çağrıların süreleri | AISharp kaynak | C# kaynak | Modül sorgusu | Metot sorgusu |
|---:|---|---:|---:|---:|---:|
| 1.000 | Sabit | 13.036 | 16.057 | 88 | 65 |
| 1.000 | Çeşitli | 13.036 | 16.057 | 1.771 | 65 |
| 10.000 | Sabit | 139.030 | 169.051 | 89 | 65 |
| 10.000 | Çeşitli | 139.130 | 169.151 | 18.072 | 65 |

Tüm sayılar `o200k_base` tokenıdır. Son iki sütun iki dilde de aynıdır ve yalnızca tek bir JSON yanıtını sayar. Sabit durumda ilgisiz çağrılar 30 kullanır. Çeşitli durumda bu çağrıların her onuncusuna farklı bir süre verilir. Modül genelinde 10.000 metotta 1.001 farklı değer vardır. `find_argument` bu örnekte 30 değerine sahip 8.996 çağrıyı aynı gruba alır. `slice_argument` bunlardan yalnızca iki tanesini seçer. İki sorgunun kapsamı farklı olduğundan doğrudan aynı düzenlemeyi yapamazlar.

Yanıttaki düşüş sabit durumda yaklaşık %27, çeşitli durumda %99,6. Sonuç ilgili dal da büyürse değişebilir. Önizleme değer başına sekiz yol ve yol başına sekiz öğe ile sınırlı. Farklı değerlerin, belirsiz çağrıların veya paylaşılan değerlerin sayısı için sabit bir üst sınır yoktur. Sekiz koşuda da düzenlenen dosya beklenen dosyayla bayt bayt karşılaştırıldı. [Üreteç ve kontroller](slice_scale.py) · [Ham ölçüm](scale-tools.json)

## 2. Gerçek model denemeleri

Yalnızca çeşitli süreler içeren modüllerde aynı istemle iki yerel model, iki dil, iki boyut ve üç seed denendi. Ajan başlangıç metodunu, tam etki etiketini, parametreyi ve eski/yeni değerleri görevden alır. Model araçları seçer. Hem beklenen dosya içeriği hem de son `done` işlemi gerekir. Her koşuda ayrı dosya ve boş konuşma kullanılır.

| Model | Metot | AISharp başarı | AISharp token | Roslyn başarı | Roslyn token |
|---|---:|---:|---:|---:|---:|
| 3B | 1.000 | 3/3 | 3.399 | 3/3 | 4.848 |
| 3B | 10.000 | 3/3 | 3.543 | 3/3 | 3.552 |
| 4B | 1.000 | 3/3 | 3.180 | 3/3 | 3.189 |
| 4B | 10.000 | 3/3 | 3.324 | 3/3 | 3.333 |
| **Toplam** | | **12/12** | **13.446** | **12/12** | **14.922** |

Sunucunun her turda bildirdiği giriş ve çıkış tokenları, tekrar gönderilen geçmiş ve başlangıç kataloğu toplam maliyete dahil. JSON üretim şemasının iletim boyutu ayrı. AISharp’ta en uzun tek giriş 435 token, Roslyn’de 487 token. Bu sayılardan gerekli en küçük bağlam boyutu çıkarılamaz.

AISharp toplamda %9,9 daha az model tokenı kullandı. Farkın büyük kısmını 3B modelin 1.000 metotluk C# modülünde yaptığı ek `method_effects` çağrısı açıklıyor. Aynı araçlar ve güvenilen etki sözleşmeleri her iki tarafta da var. Bu, bir bakım görevinin farklı boyutlarda tekrarıdır. Sonuçlar C# karşısında genel bir dil üstünlüğü göstermez.

İlk denemede incelemeden düzenlemeye geçiş şemada eksikti. [3B pilotu](scale-scoped-qwen25.json) 0/12 sonuçlandı. [4B pilotu](scale-scoped-qwen3.json) sunucu hatasında dört kayıtta kaldı. Yeni şema, incelemeden sonra aynı metot ve gözlenen etiketlerle seçime geçişi de sunuyor. Başlangıç kataloğu ve yönergeler de güncellendi. Bu değişiklikler birlikte denendi. Pilotlar nihai 24 koşuya dahil edilmedi. Görev geliştirme sırasında görüldüğü için bağımsız doğrulama kümesi sayılmaz.

[3B son kayıt](scale-method-qwen25.json) · [4B son kayıt](scale-method-qwen3.json) · [Model sürümleri ve sunucu ayarları](AGENT-BENCH.md). Karşılaştırma önceki model dosyalarını, sunucu sürümünü, 8.192 bağlamı, 0,2 sıcaklığı, 17/29/43 seed değerlerini, altı turu ve tur başına 160 üretilen token sınırını korur.

## 3. Uzun zincirde etki analizi

Bu ayrı deneyde her metot bir sonrakini çağırır. Son metot `db.read:Orders` etkili içe aktarımdır. Modül yalnızca bu etkiye izin verir. Tablodaki boyut içe aktarımı da sayar.

| Metot | Önceki check | Yeni check | Hızlanma |
|---:|---:|---:|---:|
| 1.000 | 228,36 ms | 98,18 ms | 2,33× |
| 10.000 | 11.398,70 ms | 201,78 ms | 56,49× |

Her ölçüm yeni bir süreçte `dotnet AISharp.dll check` çağrısının başından çıkışına kadar sürer. İki Release derlemesinin çalıştırma sırası dönüşümlüdür. Üçer tekrarın ortancası raporlandı. İlk sürüm her metottan arama başlatıp tüm yolları tutuyordu. Yeni sürüm dış metotlardan ters yönde genişlik öncelikli arama yapar. Her metot ve erişilebilir etki için mesafeyi ve bir sonraki adımı tutar. Tam yol istendiğinde oluşturulur. Eşit uzunlukta yollar arasında metot adlarının ordinal sırası korunur.

Bu fark, tek etkili uzun zincirde `check` için geçerlidir. Tüm metotların tam yollarını isteyen `effects` komutunun çıktısı aynı zincirde hâlâ karesel büyüyebilir. [Zamanlama aracı](chain_scale.py) · [Ham süreler](scale-chain.json) · [Bağımsız ileri aramayla eşdeğerlik testleri](../tests/test_effect_index.py)

## Tekrarlama

Proje kökünde çalıştırın. Ölçek sayaçları için `tiktoken` gerekir. `--before` verilmezse zamanlama aracı yalnızca güncel derlemeyi ölçer. Eski sürümle kıyaslamak için önceki Release derlemesinin DLL yolunu bu seçenekle verin.

```powershell
dotnet build AISharp.slnx -c Release
dotnet build benchmarks/roslyn/RoslynBench.csproj -c Release
python.exe -m unittest discover -s tests -p "test_*.py"
python.exe benchmarks/slice_scale.py
python.exe benchmarks/chain_scale.py
python.exe benchmarks/slice_scale.py --agents
```

Son komut dizindeki iki nihai model kaydının koşu matrisini, kaynak ve görev metni özetlerini, token toplamlarını ve kabul koşullarını denetler. Yeniden model çalıştırmak için her sunucuya ayrı sonuç dosyası verin.

```powershell
python.exe benchmarks/agent_bench.py --suite scale --interface scoped --protocol named --url $serverUrl --result $newFile
```
