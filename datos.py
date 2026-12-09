"""
datos.py — Extrae los datos de tu plantilla y del mercado de Biwenger con Selenium.

Hace login, recorre tu equipo y el mercado, abre la ficha de cada jugador y guarda:
  - biwenger_AAAAMMDD_HHMM.csv        (un jugador por fila)
  - biwenger_AAAAMMDD_HHMM_saldo.json (saldo y puja máxima)

Uso:
    export BIWENGER_USER="tu_email@ejemplo.com"   # opcional; si no, lo pide
    python datos.py
"""
import os
import sys
import re
import csv
import json
import getpass
import time
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import StaleElementReferenceException

# --- Apartado 1: configuración y credenciales ---
# El email se lee de la variable de entorno BIWENGER_USER; si no existe, se pide.
# La contraseña SIEMPRE se pide por teclado (no se guarda en ningún sitio).
USUARIO = os.environ.get("BIWENGER_USER") or input("Email de Biwenger: ").strip()
URL_BASE = "https://biwenger.as.com"
URL_LOGIN = URL_BASE + "/login"
SELECTOR_JUGADOR = "h3[itemprop='name'] a"
contrasena = getpass.getpass("Introduce tu contraseña: ")

# Si algo falla, no cerrar el navegador hasta pulsar Enter
def no_cerrar(tipo, valor, tb):
    sys.__excepthook__(tipo, valor, tb)
    input("\n[ERROR] Navegador abierto para inspeccionar. Enter para salir...")
sys.excepthook = no_cerrar

# --- Apartado 2: abrir el navegador ---
opciones = webdriver.ChromeOptions()
opciones.add_argument("--start-maximized")
driver = webdriver.Chrome(options=opciones)
driver.get(URL_LOGIN)

espera = WebDriverWait(driver, 20, ignored_exceptions=(StaleElementReferenceException,))

def por_texto(tag, texto):
    """Condición de espera: primer <tag> visible y habilitado con ese texto."""
    def condicion(d):
        for e in d.find_elements(By.TAG_NAME, tag):
            if e.text.strip().upper() == texto.upper() and e.is_displayed() and e.is_enabled():
                return e
        return False
    return condicion

def escape():
    ActionChains(driver).send_keys(Keys.ESCAPE).perform()
    time.sleep(0.5)

# --- Apartado 3: cookies + autenticación ---
espera.until(lambda d: d.execute_script("return document.readyState") == "complete")
time.sleep(3)

try:
    WebDriverWait(driver, 8).until(EC.element_to_be_clickable(
        (By.XPATH, "//button[@id='didomi-notice-agree-button' or contains(translate(., 'ACEPTO', 'acepto'), 'acept')]")
    )).click()
    print("[OK] Cookies aceptadas")
except Exception:
    print("[!] Sin banner de cookies")

espera.until(por_texto("button", "Iniciar sesión")).click()
print("[OK] Formulario abierto")

espera.until(EC.element_to_be_clickable((By.NAME, "email"))).send_keys(USUARIO)
espera.until(EC.element_to_be_clickable((By.NAME, "password"))).send_keys(contrasena)

espera.until(por_texto("button", "Iniciar sesión")).click()
print("[OK] Pulsado submit")

espera.until(EC.invisibility_of_element_located((By.NAME, "password")))
print("[OK] Login correcto. URL actual:", driver.current_url)

# --- Apartado 4: funciones de navegación y extracción ---
def ir_a(ruta):
    """Pulsa el enlace del menú con href=ruta; si no hay uno visible, carga la URL directamente."""
    visibles = [a for a in driver.find_elements(By.CSS_SELECTOR, f"a[href='{ruta}']") if a.is_displayed()]
    if visibles:
        visibles[0].click()
    else:
        driver.get(URL_BASE + ruta)
    espera.until(EC.url_contains(ruta))
    time.sleep(3)
    print(f"\n[OK] En {driver.current_url}")

def leer_stats(modal):
    """Devuelve el texto del primer div.season-stats visible dentro del modal."""
    return espera.until(lambda d: next(
        (s.text for s in modal.find_elements(By.CSS_SELECTOR, "div.season-stats")
         if s.is_displayed() and s.text.strip()), False
    ))

def a_numero(patron, texto, decimal=False):
    m = re.search(patron, texto)
    if not m:
        return None
    return float(m.group(1).replace(",", ".")) if decimal else int(m.group(1))

def euros(patron, texto):
    """Extrae una cantidad tipo '4.150.000' y la devuelve como entero."""
    m = re.search(patron, texto)
    return int(m.group(1).replace(".", "")) if m else None

def parsear_label(label):
    """Saca valor, variación, precio de fichaje, estado, equipo y posición del aria-label."""
    label = " ".join((label or "").split())  # normaliza espacios (incluido &nbsp;)
    trozos = [t.strip() for t in label.split(". ")]
    estado = "OK"
    if len(trozos) > 1 and not re.match(r"-?\d+ puntos", trozos[1]):
        estado = trozos[1]  # Lesionado / Sancionado / Duda esta jornada...
    return {
        "valor": euros(r"Valor de Mercado: ([\d.]+)", label),
        "variacion_dia": euros(r"entre ayer y hoy: (-?[\d.]+)", label),
        "precio_fichaje": euros(r"Fichado el [\d/]+ por ([\d.]+)", label),
        "estado": estado,
        "equipo": trozos[-2] if len(trozos) >= 2 else None,
        "posicion": trozos[-1] if trozos else None,
        "aria_label": label,
    }

def datos_mercado(enlace):
    """En el mercado: vendedor e importe del botón de la tarjeta del jugador."""
    try:
        tarjeta = enlace.find_element(By.XPATH, "./ancestor::player-card")
        cabecera = tarjeta.find_element(By.CSS_SELECTOR, "div.header").text
        boton = tarjeta.find_element(By.CSS_SELECTOR, "market-tools button").text
    except Exception:
        return {"vendedor": None, "precio_venta": None}
    return {
        "vendedor": cabecera.split(",")[0].strip() or None,
        "precio_venta": euros(r"([\d.]+)", boton.replace("\xa0", " ")) if "€" in boton else None,
    }

def leer_saldo():
    """Saldo y puja máxima (aparecen en la página de mercado)."""
    resultado = {}
    for clave, titulo in (("saldo", "Dinero que tienes"), ("puja_maxima", "La suma de tus ofertas")):
        try:
            texto = driver.find_element(By.CSS_SELECTOR, f"div[title^='{titulo}'] balance").text
            resultado[clave] = int(re.sub(r"[^\d-]", "", texto))
        except Exception:
            resultado[clave] = None
    return resultado

def recorrer_jugadores(origen):
    """Abre el modal de cada jugador de la página actual y extrae partidos, puntos y media."""
    enlaces = driver.find_elements(By.CSS_SELECTOR, SELECTOR_JUGADOR)
    total = len(enlaces)
    print(f"[OK] {total} jugadores en {origen}")

    # Copia de la página para localizar el precio de venta en el mercado
    if origen == "mercado":
        with open("debug_mercado.html", "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        print("[OK] Guardado debug_mercado.html")

    if total == 0:
        fichero = f"debug_{origen}.html"
        with open(fichero, "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        print(f"[!] No se encontraron jugadores. Guardado {fichero} para revisar")
        return []

    resultados = []
    for i in range(total):
        # Volver a buscar los enlaces en cada vuelta: Angular repinta la página
        enlaces = espera.until(lambda d: d.find_elements(By.CSS_SELECTOR, SELECTOR_JUGADOR))
        if i >= len(enlaces):
            print(f"[!] La lista ha cambiado de tamaño ({len(enlaces)}), paro aquí")
            break
        enlace = enlaces[i]
        nombre = enlace.text.strip()
        extra = parsear_label(enlace.get_attribute("aria-label"))
        extra.update(datos_mercado(enlace) if origen == "mercado" else {"vendedor": None, "precio_venta": None})

        paso = "abrir jugador"
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", enlace)
            enlace.click()
            modal = driver.find_element(By.CSS_SELECTOR, ".cdk-overlay-container")

            paso = "pestaña Puntos"
            espera.until(lambda d: next(
                (t for t in modal.find_elements(By.CSS_SELECTOR, "[role='tab']")
                 if t.text.strip().upper() == "PUNTOS" and t.is_displayed()), False
            )).click()
            time.sleep(1)

            paso = "botón Temporada"
            espera.until(lambda d: next(
                (b for b in modal.find_elements(By.CSS_SELECTOR, "button[aria-haspopup='menu']")
                 if b.text.strip().upper().startswith("TEMPORADA 20") and b.is_displayed()), False
            )).click()
            time.sleep(1)

            paso = "leer season-stats"
            texto = leer_stats(modal)
            escape()  # cerrar el menú de temporada

            fila = {
                "origen": origen,
                "jugador": nombre,
                "partidos": a_numero(r"(\d+)\s*·", texto),
                "puntos": a_numero(r"(-?\d+)\s*puntos", texto),
                "media": a_numero(r"(-?\d+,\d+)\s*Med", texto, decimal=True),
                "texto_original": " ".join(texto.split()),
                **extra,
            }
            print(f"[{i+1:02}/{total}] {nombre:<20} {str(extra['posicion']):<14} "
                  f"media={fila['media']}  valor={extra['valor']}  estado={extra['estado']}")
        except Exception as e:
            print(f"[{i+1:02}/{total}] {nombre:<25} [ERROR] {type(e).__name__} en paso: {paso}")
            fila = {"origen": origen, "jugador": nombre, "partidos": None, "puntos": None,
                    "media": None, "texto_original": "ERROR", **extra}
            escape()  # por si quedó abierto el menú de temporada

        resultados.append(fila)

        # Cerrar el modal y esperar a que desaparezca
        escape()
        try:
            WebDriverWait(driver, 10).until(
                EC.invisibility_of_element_located((By.CSS_SELECTOR, ".cdk-overlay-container div.season-stats"))
            )
        except Exception:
            pass
        time.sleep(1)

    return resultados

def ranking(titulo, filas):
    print(f"\n--- Ranking por media: {titulo} ---")
    for r in sorted(filas, key=lambda r: r["media"] if r["media"] is not None else -99, reverse=True):
        print(f"{r['jugador']:<25} {r['media']}")

# --- Apartado 5: mi plantilla ---
ir_a("/team")
plantilla = recorrer_jugadores("plantilla")

# --- Apartado 6: mercado ---
ir_a("/market")
saldo = leer_saldo()
print(f"[OK] Saldo: {saldo['saldo']} €  |  Puja máxima: {saldo['puja_maxima']} €")
mercado = recorrer_jugadores("mercado")

# --- Apartado 7: guardar CSV + saldo y mostrar rankings ---
todos = plantilla + mercado
base = f"biwenger_{datetime.now():%Y%m%d_%H%M}"
with open(base + ".csv", "w", newline="", encoding="utf-8-sig") as f:
    escritor = csv.DictWriter(
        f, fieldnames=["origen", "jugador", "posicion", "equipo", "estado", "partidos", "puntos", "media",
                       "valor", "variacion_dia", "precio_fichaje", "vendedor", "precio_venta",
                       "texto_original", "aria_label"],
        delimiter=";"
    )
    escritor.writeheader()
    escritor.writerows(todos)
with open(base + "_saldo.json", "w", encoding="utf-8") as f:
    json.dump(saldo, f)
print(f"\n[OK] Guardado {base}.csv ({len(todos)} filas) y {base}_saldo.json")

ranking("plantilla", plantilla)
ranking("mercado", mercado)

input("\nEnter para cerrar el navegador...")
driver.quit()
