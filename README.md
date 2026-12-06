# ROCCAT Kone Pure Military Beállító (`roccat-kpm-config`)

> [!WARNING]
> **Tesztelés / hibakeresés alatt (Beta)** — A szoftver jelenleg aktív tesztelés alatt áll. Visszajelzéseket és hibajelentéseket szívesen fogadok az *Issues* fülön!

Modern, magyar nyelvű, natív Linux (GTK3 + Python) beállító alkalmazás és parancssori eszköz a **ROCCAT Kone Pure Military** (`1e7d:2dbf`) és **ROCCAT Kone Pure Optical Black** (`1e7d:2dc2`) gamer egerekhez — `roccat-tools` és `piper` nélkül, közvetlen USB `hidraw` kommunikációval.

## Támogatott funkciók
- **5 hardveres profil** váltása és mentése az egér belső memóriájába
- **USB Polling Rate:** 125 / 250 / 500 / 1000 Hz (akár 1 parancsban is váltható, pl. Cloud Gaminghez)
- **5 DPI fokozat:** 100–5000 DPI (100-as lépésekben), egyenként ki/be kapcsolható, összekapcsolt vagy független X/Y értékekkel
- **Hardveres érzékenység:** −5 .. +5 (szinkronizált vagy független X/Y)
- **RGB logó világítás:** egyéni RGB színválasztó, effektek (Folyamatos, Villogás, Lélegzés, Szívverés, Ki), sebesség (1–3), Color Flow
- **Szenzor beállítások:** Angle Snapping (ki/be + 1–6 erősség), Sensor Alignment (−30° .. +30°), Distance Control Unit / emelési távolság (LOD)
- **Mind a 9 gomb + mind a 9 Easy-Shift[+] gomb** átkiosztása
- **Profil export / import** JSON fájlba
- **Firmware verzió** kiolvasása

## Telepítés `.deb` csomagból (Debian / Ubuntu / Linux Mint)

```bash
sudo apt install ./dist/roccat-kpm-config_1.0.3_all.deb
```

A csomag automatikusan telepíti a `/etc/udev/rules.d/70-roccat-kpm.rules` szabályt is, így **`sudo` nélkül** eléri az egeret.

## Használat

- **Grafikus felület:** Start menü → *ROCCAT Kone Pure Military Beállító*, vagy terminálból paraméterek nélkül:
  ```bash
  roccat-kpm-config
  ```

## Parancssori lehetőségek (CLI)

A program terminálból, grafikus felület nélkül is használható — például gyors ellenőrzéshez vagy scriptekbe (pl. Cloud Gaming profilhoz) építve:

| Kapcsoló | Leírás |
| :--- | :--- |
| `--status` | Kiírja az egér aktuális hardveres beállításait (firmware, aktív profil, polling rate, DPI fokozatok, LED, szenzor, LOD) |
| `--profile {1,2,3,4,5}` | Azonnal átváltja az egér aktív hardveres profilját (1–5) |
| `--polling-rate {125,250,500,1000}` | Azonnal átállítja az aktív profil USB polling rate értékét (Hz) |
| `--version` | Kiírja a program verziószámát |
| `-h`, `--help` | Megjeleníti a teljes parancssori súgót |

### Példák

```bash
# Aktuális beállítások lekérdezése az egérből:
roccat-kpm-config --status

# Profilváltás (pl. 2-es profilra):
roccat-kpm-config --profile 2

# Profilváltás és azonnali polling rate beállítás egy parancsban:
roccat-kpm-config --profile 2 --polling-rate 125

# Gyors polling rate váltás az aktív profilon (pl. GeForce NOW-hoz 125 Hz, normál játékhoz 1000 Hz):
roccat-kpm-config --polling-rate 125
roccat-kpm-config --polling-rate 1000
```

## `.deb` csomag fordítása forrásból

```bash
./build_deb.sh
```

---

*Megjegyzés: A projekt a nyílt forráskódú `roccat-tools` dokumentált USB HID protokollján alapul, AI-asszisztens segítségével, valós Linux/Xfce környezetben tesztelve készült (GPL-3.0). Nem hivatalos, független közösségi projekt; nem áll kapcsolatban a ROCCAT / Turtle Beach céggel, a ROCCAT a megfelelő tulajdonos bejegyzett védjegye.*
