# biwenger-scraper

Scraper en Python + Selenium para [Biwenger](https://biwenger.as.com) (fantasy de LaLiga).
Extrae los datos de **tu plantilla** y del **mercado** y te sugiere **fichajes y ventas** que de verdad puedes pagar con tu saldo.

> Proyecto de práctica de web scraping. Úsalo solo con **tu propia cuenta**, con moderación, y respetando las condiciones de uso de Biwenger. No está afiliado a Biwenger ni a AS.

---

## Qué hace

**`datos.py`** (captura):
1. Abre Chrome, acepta las cookies y hace login con tu cuenta.
2. Recorre tu plantilla (`/team`) y el mercado (`/market`).
3. Abre la ficha de cada jugador → pestaña *Puntos* → menú *Temporada* y lee partidos, puntos y media.
4. Del listado saca valor de mercado, variación diaria, precio de fichaje, estado (lesionado, sancionado, duda…), equipo y posición. Del mercado, también el vendedor y el precio de venta.
5. Lee tu saldo y tu puja máxima.
6. Guarda todo en `biwenger_AAAAMMDD_HHMM.csv` y `biwenger_AAAAMMDD_HHMM_saldo.json`.

**`analizar.py`** (análisis, sin conexión):
- Tu plantilla agrupada por posición, con la ganancia o pérdida respecto a lo que pagaste.
- Candidatos a vender: lesionados, sancionados, los que casi no juegan y los que están por debajo de la media de su posición.
- **Fichajes que puedes pagar**: cada uno con el jugador al que sustituye, la mejora de media y un **plan de ventas** para financiarlo sin quedarte en negativo.
- Ventas para hacer caja sin bajar del mínimo de jugadores por posición.

Ejemplo de salida:

```
 ✔ Fichar Boyé (Delantero, media 6.5, 4.800.000 €, vende: Libre)
     sustituye a Rodrygo (media —, Lesionado)  →  mejora +6.5 pts/partido
     ventas necesarias: Rodrygo (560.000 €, media —), Pubill (4.270.000 €, media 4.7)
     saldo después: 145.110 €
```

---

## Requisitos

| Requisito | Versión | Notas |
|---|---|---|
| Python | 3.10 o superior | Probado con 3.14 en Linux |
| Google Chrome | Reciente | Chromium también debería valer |
| Selenium | 4.11 o superior | Descarga ChromeDriver automáticamente (Selenium Manager) |
| Cuenta de Biwenger | — | Con email y contraseña (el login con Google/Apple no está soportado) |

No hace falta instalar ChromeDriver a mano: Selenium Manager descarga el que corresponde a tu versión de Chrome la primera vez que ejecutas el script.

---

## Instalación

### Linux / macOS

```bash
git clone https://github.com/Fiteam10/biwenger-scraper.git
cd biwenger-scraper
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Si no tienes Chrome en Debian/Ubuntu:

```bash
wget https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
sudo apt install ./google-chrome-stable_current_amd64.deb
```

### Windows (PowerShell)

```powershell
git clone https://github.com/Fiteam10/biwenger-scraper.git
cd biwenger-scraper
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## Uso

```bash
# 1. (Opcional) Define tu email para que no te lo pida cada vez
export BIWENGER_USER="tu_email@ejemplo.com"        # Linux/macOS
# $env:BIWENGER_USER="tu_email@ejemplo.com"        # Windows PowerShell

# 2. Captura los datos (se abre Chrome; te pedirá la contraseña)
python datos.py

# 3. Analiza el CSV más reciente
python analizar.py
# o uno concreto:
python analizar.py biwenger_20261209_0835.csv
```

- La contraseña se pide con `getpass`: no se ve al escribirla y **no se guarda en ningún sitio**.
- Al terminar, el navegador queda abierto hasta que pulses Enter. Si algo falla, también se queda abierto para que puedas inspeccionarlo con F12.
- Con unos 50 jugadores en total, la captura tarda 2 o 3 minutos.

---

## Qué tienes que modificar

### Obligatorio
Nada en el código. Solo necesitas tu email (variable `BIWENGER_USER` o lo escribes cuando te lo pida) y tu contraseña.

### Si tienes varias ligas
El script usa la liga que Biwenger tenga **activa** en ese momento. Si tienes varias, entra antes en la web y deja seleccionada la que quieres analizar.

### Ajustes del análisis (`analizar.py`, al principio del fichero)

| Parámetro | Por defecto | Para qué sirve |
|---|---|---|
| `MIN_PARTIDOS` | `3` | Por debajo de este número de partidos, la media se considera poco fiable |
| `MARGEN_MEJORA` | `0.5` | Mejora mínima de media (pts/partido) para sugerir un fichaje |
| `MAX_VENTAS_PLAN` | `3` | Número máximo de ventas para financiar un fichaje |
| `DIFERENCIA_VENTA` | `1.0` | Puntos por debajo de la media de su posición para marcar a un jugador como "vender" |
| `MINIMO_POSICION` | POR 1, DEF 3, MC 3, DL 1 | Mínimo de jugadores que no se vende nunca en cada posición |

### Idioma
Los selectores buscan textos en **español** ("Iniciar sesión", "Puntos", "Temporada"). Si usas Biwenger en otro idioma, cambia esos textos en `datos.py`.

---

## Si deja de funcionar

Biwenger es una SPA en Angular y puede cambiar su HTML en cualquier actualización. Estos son los puntos de `datos.py` que más pueden romperse:

| Qué | Selector actual |
|---|---|
| Banner de cookies | `#didomi-notice-agree-button` o un botón que contenga "acept" |
| Campos de login | `input[name=email]`, `input[name=password]` |
| Nombre del jugador | `h3[itemprop='name'] a` (su `aria-label` lleva valor, estado, equipo y posición) |
| Modal del jugador | `.cdk-overlay-container` |
| Pestaña de puntos | `[role='tab']` con el texto "Puntos" |
| Menú de temporada | `button[aria-haspopup='menu']` cuyo texto empieza por "TEMPORADA 20" |
| Estadísticas | `div.season-stats` → `13 · 65 puntos · 5,0 Med.` |
| Datos del mercado | `player-card` → `div.header` (vendedor) y `market-tools button` (precio) |
| Saldo | `div[title^='Dinero que tienes'] balance` |

Cuando un jugador falla, el script indica **en qué paso** (`pestaña Puntos`, `botón Temporada`, `leer season-stats`) y sigue con el siguiente. Si no encuentra jugadores, guarda la página en `debug_<origen>.html` para que puedas revisar los selectores.

---

## Limitaciones

- Las recomendaciones se basan en reglas sencillas (media, estado y precio). **No predicen** el rendimiento futuro ni tienen en cuenta el calendario.
- A un lesionado se le cuenta media 0, aunque vuelva pronto.
- En los jugadores libres que ya tienen una puja tuya, el botón muestra tu puja. Por eso, para los libres se usa el valor de mercado como precio.

---

## Lo que se practica

- Esperas explícitas (`WebDriverWait`) y condiciones de espera propias.
- Cómo manejar `StaleElementReferenceException` en SPAs que repintan el DOM.
- Modales y menús de Angular Material (`cdk-overlay`).
- Selectores robustos: por texto, `aria-label`, `role` y XPath con `ancestor::`.
- Expresiones regulares para convertir texto en datos.
- Separar la captura (`datos.py`) del análisis (`analizar.py`).

## Licencia

[MIT](LICENSE)
