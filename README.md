# Canlı Kabul Çizelgeleme ve Rotalama Optimizasyonu

[![CI](https://github.com/Heisenberg1400/poultry-intake-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/Heisenberg1400/poultry-intake-optimizer/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![OR-Tools CP-SAT](https://img.shields.io/badge/çözücü-OR--Tools%20CP--SAT-0F9D58)](https://developers.google.com/optimization)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Docker](https://img.shields.io/badge/konteyner-Docker-2496ED?logo=docker&logoColor=white)](Dockerfile)
[![Lisans: MIT](https://img.shields.io/badge/lisans-MIT-blue.svg)](LICENSE)

Canlı kanatlı kabul operasyonlarında **saha yakalama ekiplerinin kümes rotalarını** ve **tesis kesim hatlarının araç çizelgelerini** tek bir matematiksel modelde eşzamanlı olarak optimize eden, **Google OR-Tools CP-SAT** tabanlı uçtan uca bir kombinatoryal optimizasyon motorudur.

Aynı doğrulanmış çekirdek motor üzerinde dört farklı kullanım arayüzü sunar:
- **FastAPI REST API** (`/api/v1/optimize`, `/api/v1/optimize/excel`, etkileşimli Swagger `/docs`)
- **Komut Satırı (CLI)** (`app.py`) ve otomatik **Gantt şeması** (`.png`) çıktısı
- **Çevrimdışı Masaüstü Arayüzü** (Tkinter + Windows sürükle-bırak desteği)
- **Genişletilebilir Python API** (`extra_constraints` ile park kapasitesi gibi özel kaynak kısıtları)

---

## Örnek Optimizasyon Çıktısı

`samples/sample_input.xlsx` sentetik veri seti (3 kümes, 7 sefer, 19.600 piliç, 2 kesim hattı, 2 saha ekibi) üzerinde çözücü **0,1 saniyenin altında** kanıtlanmış **OPTİMUM** planı bulur:

![Örnek Optimizasyon Gantt Şeması](docs/sample_schedule_gantt.png)

| Gösterge | Optimum Sonuç |
| --- | --- |
| Çözüm Durumu | `OPTIMAL` (Kanıtlanmış en iyi plan) |
| Amaç Değeri | `367.212 puan` |
| Son Kesim Bitişi (Makespan) | `112 dk` (`0 dk` fazla mesai) |
| Toplam Kapı Beklemesi | `48 araç-dk` |
| Yumuşak Kota Aşımı (`H02`) | `5.300 adet` |

---

## Sistem Mimarisi

```mermaid
flowchart LR
    A["Excel (.xlsx) / JSON / Masaüstü GUI"] --> B["Alan Doğrulaması\n(domain.py)"]
    B --> C["CP-SAT Optimizasyon Motoru\n(solver.py)\n• Çoklu Ekip Rotalama\n• Çakışmasız Hat Çizelgeleme\n• Parçalı Doğrusal Termal Stres"]
    C --> D["Bağımsız Plan Denetçisi\n(verify.py)"]
    D --> E["Excel Raporu\n(excel.py)"]
    D --> F["Gantt Şeması PNG\n(visualize.py)"]
    D --> G["FastAPI JSON / Dosya Yanıtı\n(api.py)"]
```

### Öne Çıkan Mühendislik Özellikleri
- **Eşzamanlı Rotalama + Çizelgeleme:** Saha ekipleri için yapay depo merkezli ve zaman penceresiyle budanmış yönlü geçişlere sahip `add_multiple_circuit` modeli; kesim hatları içinse karesel Big-M değişkeni gerektirmeyen `new_optional_interval_var` + `add_no_overlap` kısıtları kullanılır.
- **Kesin Parçalı Doğrusal Termal Stres:** Saatlere göre değişen ortam ısı stresi, bekleme aralıkları boyunca kümülatif kırılım noktalarıyla kayan nokta yuvarlama hatası olmadan tam sayı olarak hesaplanır.
- **Çok Amaçlı Optimizasyon:** Ağırlıklı termal stres ($\lambda_1$), bekleme eşiği aşımı ($\lambda_2$), fazla mesai ($\lambda_3$), yumuşak hat kotası aşımı ($\lambda_4$) ve son kesim bitişi ($\varepsilon$) tek bir amaç fonksiyonunda en aza indirilir; `hard`, `soft` ve `off` kota modları desteklenir.
- **Çözücüden Bağımsız Doğrulama Kapısı:** `verify.py`, çözücünün ürettiği her uygun/optimum planı rapor veya API yanıtı dönmeden önce sıfırdan yeniden hesaplayarak rotaları, geçiş sürelerini, zaman pencerelerini, hat çakışmalarını ve amaç puanını denetler.
- **Eklenti Kısıt Mimarisi:** Çekirdek çözücüye dokunmadan `solve(problem, extra_constraints=(...,))` ile özel CP-SAT kısıtları (ör. tesis içi kümülatif park yeri sınırı) eklenebilir.

---

## Hızlı Başlangıç

### 1. Kurulum

```bash
git clone https://github.com/Heisenberg1400/poultry-intake-optimizer.git
cd poultry-intake-optimizer
pip install -e ".[api,viz,dev]"
```

### 2. Komut Satırından Çalıştırma (Excel + Gantt Şeması)

```bash
python app.py samples/sample_input.xlsx -o plan.xlsx --chart cizelge.png
```

### 3. FastAPI Servisini Başlatma

```bash
uvicorn intake_optimizer.api:app --reload
```

Etkileşimli API dokümantasyonu (Swagger UI): `http://127.0.0.1:8000/docs`

`curl` ile örnek Excel yükleme isteği:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/optimize/excel?output_format=json" \
  -F "file=@samples/sample_input.xlsx"
```

### 4. Docker ile Çalıştırma

```bash
docker build -t poultry-intake-optimizer .
docker run -p 8000:8000 poultry-intake-optimizer
```

### 5. Masaüstü Arayüzü (Windows / Yerel Tk)

```bash
python app.py
```

---

## Python ile Özel Kısıt Ekleme Örneği

```python
from intake_optimizer import ConstraintContext, solve
from intake_optimizer.excel import read_problem

def park_kapasitesi_kisiti(model, ctx: ConstraintContext, kapasite: int = 3):
    beklemeler = []
    for sefer in ctx.problem.trips:
        sure = model.new_int_var(0, ctx.horizon, f"park_suresi_{sefer.id}")
        aralik = model.new_interval_var(
            ctx.arrivals[sefer.id], sure, ctx.entries[sefer.id], f"park_{sefer.id}"
        )
        beklemeler.append(aralik)
    model.add_cumulative(beklemeler, [1] * len(beklemeler), kapasite)

problem = read_problem("samples/sample_input.xlsx")
sonuc = solve(problem, extra_constraints=[park_kapasitesi_kisiti])
print(sonuc["status"], sonuc["objective"])
```

---

## Proje Yapısı

```text
poultry-intake-optimizer/
├── intake_optimizer/
│   ├── domain.py        # Veri sözleşmesi, zaman ufku sınırları ve ön doğrulama
│   ├── solver.py        # OR-Tools CP-SAT rotalama ve çizelgeleme motoru
│   ├── verify.py        # Çözücüden bağımsız çizelge ve amaç denetçisi
│   ├── excel.py         # Excel girdi okuyucu ve atomik çıktı raporlayıcı
│   ├── workflow.py      # Uçtan uca planlama iş akışı
│   ├── api.py           # FastAPI REST servisi (JSON ve Excel uç noktaları)
│   ├── visualize.py     # İki panelli Matplotlib Gantt şeması üretici
│   ├── gui.py           # Çevrimdışı Tkinter masaüstü arayüzü
│   └── win_drop.py      # Windows WM_DROPFILES sürükle-bırak desteği
├── samples/
│   ├── sample_input.xlsx
│   └── sample_plan.xlsx
├── docs/
│   └── sample_schedule_gantt.png
├── tests/
│   ├── test_scheduling.py   # Tam tarama (brute-force) ile global optimum doğrulaması
│   ├── test_extension.py    # Özel kümülatif kısıt eklentisi testleri
│   ├── test_workflow.py     # Excel uçtan uca ve atomik yazma koruma testleri
│   └── test_api_and_viz.py  # FastAPI uç nokta ve Gantt görselleştirme testleri
├── app.py
├── Dockerfile
├── pyproject.toml
└── .github/workflows/ci.yml
```

---

## Testler ve Kod Kalitesi

```bash
pytest
ruff check intake_optimizer tests app.py
```

Regresyon test paketi; CP-SAT çözümünün kanıtlanabilir global optimumla birebir eşleştiğini doğrulayan **tam tarama (brute-force enumeration)** testi, `verify.py` bozulma testleri, atomik Excel yazma koruması, özel kısıt enjeksiyonu ve FastAPI uç nokta testlerini içerir.

---

## Lisans

[MIT Lisansı](LICENSE) kapsamında yayımlanmıştır. `samples/` klasöründeki tüm veriler tamamen sentetiktir.
