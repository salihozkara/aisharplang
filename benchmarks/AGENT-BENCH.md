# Etki düzenleme karşılaştırması

[Ölçüm rehberi](README.tr.md)

Etki keşfi araçları eklendikten sonra aynı görevler ve modeller yeniden çalıştırıldı. [Önce/sonra karşılaştırması](ETKI-KESFI.md)

## Sonuç

Qwen3-4B-Instruct-2507 ile kısa referans üzerinden ödeme süresi düzenleme her iki dilde de 3/3 geçti. Üç başarılı koşunun toplam araç trafiği iki tarafta da 417 tokendı. Aşağıdaki token sayıları görev başına üç koşunun toplam giriş ve çıkışıdır.

| Görev | AISharp başarı | C# + Roslyn başarı | AISharp model tokenı | C# + Roslyn model tokenı | AISharp / Roslyn araç tokenı |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ödeme süresi | 3/3 | 3/3 | 2.712 | 2.721 | 417 / 417 |
| Salt okunur modül | 0/3 | 0/3 | 2.979 | 2.991 | 246 / 246 |
| Bilinmeyen çağrı | 0/3 | 0/3 | 3.672 | 4.914 | 299 / 414 |
| Toplam | 3/9 | 3/9 | 9.363 | 10.626 | 962 / 1.077 |

Salt okunur görevde model `Lookup` metot adını etki olarak kullanmaya çalıştı. Kabul testi sonradan eklenen yazmanın hâlâ geçerli olduğunu gösterdi. Bilinmeyen çağrı görevinde model `context` ile giriş metodunun etki yolunu okumak yerine `find` ile var olmayan etki ve parametre adlarını aradı. AISharp’ın düşük toplam maliyetinin büyük kısmı bu başarısız görevde bir koşunun erken bitmesinden geldi. Başarı oranları eşit kaldı. [Qwen3 ham çağrıları ve kabul sonuçları](effects-qwen3.json)

| Model ve arayüz | AISharp / Roslyn başarı | AISharp giriş + çıkış | Roslyn giriş + çıkış | AISharp / Roslyn araç tokenı |
| --- | ---: | ---: | ---: | ---: |
| Qwen2.5-Coder-3B, dizi pilotu | 0/9 · 0/9 | 11.058 + 534 | 11.997 + 818 | 854 / 1.104 |
| Qwen2.5-Coder-3B, adlandırılmış alanlar | 0/9 · 0/9 | 11.868 + 973 | 13.901 + 1.162 | 1.169 / 1.463 |
| Qwen3-4B-Instruct-2507, adlandırılmış alanlar | 3/9 · 3/9 | 8.647 + 716 | 9.840 + 786 | 962 / 1.077 |

Qwen2.5 adlandırılmış komutlarla da ödeme etkisinin kaynak adını düşürerek `http.send` sorguladı veya dönen sonuçlara dayanmayan referanslar kullandı. Üç görevin her birinde iki tarafta da 0/3 aldı. İki modelin adlandırılmış arayüz koşulları 36 koşu, özgün dizi pilotu 18 koşudur. Kaynak uzunluğu veya başarıyı sabit tutan asgari bağlam bütçesi bu deneyde ölçülmedi. [Qwen2.5 dizi pilotu](effects-pilot.json) · [Qwen2.5 adlandırılmış komutlar](effects-qwen25.json)

## Deney

Her görev AISharp ve C# için aynı talimat, araçlar, model, örnekleme parametreleri ve tur sınırıyla çalıştırılır. Her deneme yeni bir konuşma ve geçici bir modül kopyasıyla başlar. Dil sırası görev ve seed’e göre dönüşümlüdür. Modelin kabul testlerine erişimi yoktur.

| Görev | Kabul koşulu |
| --- | --- |
| Ödeme süresi | Çalıştırılan .NET programında iki ödeme çağrısı 45’i, hızlı ödeme çağrısı 15’i ve denetim çağrısı 30’u almalı. C# örneğinde bir çağrının adlandırılmış argümanları ters sıradadır. |
| Salt okunur modül | Modül yalnızca mevcut sipariş okumasına izin vermeli. Sonradan eklenen geçişli okuma kabul edilmeli. `Future → Inner → Persist` yoluyla eklenen yazma, doğru etki ihlaliyle reddedilmeli. |
| Bilinmeyen dış çağrı | Model, `Checkout` giriş noktasından sözleşmesiz dış metoda giden doğru ve tam yolu bildirmeli. Ayrı bir giriş noktasından ulaşılan ikinci sözleşmesiz çağrı kapsam dışıdır. |

AISharp, MVP’nin gerçek `session`, `context`, `check` ve `emit` komutlarını kullanır. C# aracı, .NET SDK ile gelen Roslyn üzerinden çağrılan metodu ve argümanın bağlı olduğu parametreyi çözer. `Effect` ve `Allow` özniteliklerini yorumlayan, örneklerin kullandığı dil alt kümesine özel bir analiz uygular. C# etki sonuçları bu ek analizden gelir. Her iki tarafta da dış metot sözleşmelerine güvenilir. Testlerde harici ödeme servisi veya veritabanı kullanılmaz.

## Tokenlar ve başarı

- **Model tokenı** her çıkarımda yerel sunucunun bildirdiği giriş ve çıkış tokenlarının toplamıdır. Geçmişin sonraki turda yeniden gönderilmesi girişe tekrar dahildir.
- **Araç trafiği** modelin araç istekleri ile araç yanıtlarının aynı modelin tokenizer’ındaki toplamıdır. Son görev yanıtı ve sohbet şablonu hariçtir. Bu ölçü model toplamına eklenmez.
- **Başarı** modelin beyanından bağımsız kabul koşuluyla ölçülür. Araçların önceden belirlenmiş doğru komutlarla geçtiği `--self-test` doğrulaması model başarısına dahil edilmez.
- Her model ve protokolde dil başına üç görev, görev başına üç seed kullanılır (17, 29, 43). Sıcaklık 0,2, üst sınır altı tur ve tur başına 160 üretilen tokendır. Sonuçlar yerel, dört bit nicemlenmiş modellere ve bu üç küçük göreve aittir.

## Tekrarlama

Python 3.10+, .NET 10 hedefleme paketi ve uyumlu bir SDK gerekir. Model çalıştırmaları için llama.cpp sunucusunu boş bir loopback portunda tek slot, 8192 bağlam ve `bench-qwen` model takma adıyla başlatın. Komutları proje kökünde çalıştırın.

```powershell
python.exe benchmarks/agent_bench.py --self-test
python.exe benchmarks/agent_bench.py --url $serverUrl --protocol named --interface baseline --result $resultFile
```

Sunucu sürümü `b13171-88405c1af` kullanıldı. Deneyde kullanılan model dosyalarına Hugging Face’in İngilizce sayfalarından ulaşabilirsiniz.

- [Qwen2.5-Coder-3B-Instruct Q4_K_M](https://huggingface.co/bartowski/Qwen2.5-Coder-3B-Instruct-GGUF/tree/7c137640ef0332dfedb229f2504c58d83ed4307a)
- [Qwen3-4B-Instruct-2507 Q4_K_M](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/tree/a06e946bb6b655725eafa393f4a9745d460374c9)

İlk pilotta `--protocol array` kullanıldı. Bu şema iç içe dizilere izin verdiği için model geçerli JSON üretse de geçersiz araç çağrıları yapabildi. İkinci protokol `--protocol named`, işlem adını ve alanlarını yapılandırılmış çıktı şemasıyla sınırlar. Her dil aynı şemayı alır. Protokol değişikliği sonrası sonuçlar ayrı değerlendirilir.
