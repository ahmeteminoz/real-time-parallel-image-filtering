# Gercek Zamanli Filtre Web Uygulamasi

Flask, OpenCV ve psutil kullanarak kameradan alinan goruntuyu gercek zamanli filtreleyen web uygulamasi. Uygulama seri ve paralel isleme modlarini karsilastirir; FPS, kare basina islem suresi, CPU kullanimi ve paralel modda speedup metriklerini web arayuzunde gosterir.

## Ozellikler

- Gercek zamanli kamera goruntusu
- Seri ve paralel filtreleme modlari
- Bilateral filtre + median blur uygulamasi
- FPS, islem suresi ve CPU metrikleri
- Paralel mod icin worker sayisi ve speedup karsilastirmasi
- Koyu/acik tema destekli web arayuzu

## Proje Yapisi

```text
.
├── app.py
├── requirements.txt
├── templates/
│   └── index.html
├── .gitignore
├── .gitattributes
└── README.md
```

## Kurulum

Python 3.10 veya daha yeni bir surum onerilir.

```bash
python -m venv .venv
```

Windows:

```bash
.venv\Scripts\activate
```

macOS/Linux:

```bash
source .venv/bin/activate
```

Bagimliliklari yukleyin:

```bash
pip install -r requirements.txt
```

## Calistirma

```bash
python app.py
```

Tarayicida su adresi acilir:

```text
http://localhost:5000
```

Uygulamanin calismasi icin bilgisayara bagli ve erisilebilir bir kamera gerekir.

## GitHub'a Yukleme

Bu klasorde ilk kez git deposu olusturacaksaniz:

```bash
git init
git add .
git commit -m "Initial commit"
```

GitHub'da bos bir repository olusturduktan sonra:

```bash
git branch -M main
git remote add origin https://github.com/kullanici-adi/repo-adi.git
git push -u origin main
```

## Notlar

- `.venv`, `__pycache__`, editor ayarlari ve gecici dosyalar `.gitignore` ile GitHub disinda tutulur.
- Kamera kullanan uygulamalarda tarayici veya isletim sistemi kamera izni isteyebilir.
- Paralel mod, sistemdeki mantiksal cekirdek sayisina gore worker process olusturur.
