"""
analizar.py — Recomendaciones de fichajes y ventas en Biwenger.

Lee el último biwenger_*.csv (o el que pases como argumento) generado por datos.py
y su biwenger_*_saldo.json, y compara tu plantilla con el mercado POSICIÓN A POSICIÓN.

Uso:
    python analizar.py                      # usa el CSV más reciente
    python analizar.py biwenger_XXXX.csv    # usa uno concreto
"""
import csv
import glob
import json
import os
import sys

# --- Parámetros ajustables ---
MIN_PARTIDOS = 3          # menos partidos = media poco fiable
MARGEN_MEJORA = 0.5       # mejora mínima de media para sugerir un cambio
MAX_VENTAS_PLAN = 3       # ventas máximas para financiar un fichaje
DIFERENCIA_VENTA = 1.0    # puntos por debajo de la media de tu posición para marcar "vender"
MINIMO_POSICION = {"Portero": 1, "Defensa": 3, "Centrocampista": 3, "Delantero": 1}
NO_DISPONIBLE = ("Lesionado", "Sancionado")
ORDEN_POS = ["Portero", "Defensa", "Centrocampista", "Delantero"]


# --- Carga de datos ---
def num(valor, decimal=False):
    if valor in (None, "", "None"):
        return None
    try:
        return float(valor) if decimal else int(float(valor))
    except ValueError:
        return None

def cargar():
    fichero = sys.argv[1] if len(sys.argv) > 1 else max(
        (f for f in glob.glob("biwenger_*.csv")), key=os.path.getmtime, default=None)
    if not fichero:
        sys.exit("No hay ningún biwenger_*.csv. Ejecuta antes datos.py")

    with open(fichero, encoding="utf-8-sig") as f:
        filas = list(csv.DictReader(f, delimiter=";"))
    for r in filas:
        r["media"] = num(r.get("media"), decimal=True)
        for c in ("partidos", "puntos", "valor", "variacion_dia", "precio_fichaje", "precio_venta"):
            r[c] = num(r.get(c))
        r["disponible"] = not any(r.get("estado", "").startswith(e) for e in NO_DISPONIBLE)
        r["fiable"] = r["media"] is not None and (r["partidos"] or 0) >= MIN_PARTIDOS

    saldo = {"saldo": None, "puja_maxima": None}
    fichero_saldo = fichero.replace(".csv", "_saldo.json")
    if os.path.exists(fichero_saldo):
        with open(fichero_saldo, encoding="utf-8") as f:
            saldo.update(json.load(f))
    return fichero, filas, saldo

def precio_compra(j):
    """Lo que costaría ficharlo: precio del vendedor si es de otro manager; si es libre, su valor."""
    if j.get("vendedor") and j["vendedor"] != "Libre" and j["precio_venta"]:
        return j["precio_venta"]
    return j["valor"]

def eur(x):
    return "—" if x is None else f"{x:,.0f} €".replace(",", ".")

def med(x):
    return "—" if x is None else f"{x:.1f}"


# --- Análisis ---
fichero, filas, saldo = cargar()
mios = [r for r in filas if r["origen"] == "plantilla"]
mercado = [r for r in filas if r["origen"] == "mercado"]
caja = saldo["saldo"] or 0

print(f"Datos: {fichero}")
print(f"Saldo: {eur(saldo['saldo'])}  |  Puja máxima: {eur(saldo['puja_maxima'])}")
print(f"Plantilla: {len(mios)} jugadores  |  Mercado: {len(mercado)} jugadores")

# 1) Mi plantilla por posición
media_pos = {}
print("\n" + "=" * 78 + "\n MI PLANTILLA POR POSICIÓN\n" + "=" * 78)
for pos in ORDEN_POS:
    grupo = sorted([r for r in mios if r["posicion"] == pos],
                   key=lambda r: r["media"] if r["media"] is not None else -99, reverse=True)
    validas = [r["media"] for r in grupo if r["fiable"]]
    media_pos[pos] = sum(validas) / len(validas) if validas else None
    print(f"\n{pos} ({len(grupo)})  — media del grupo: {med(media_pos[pos])}")
    for r in grupo:
        balance = (r["valor"] - r["precio_fichaje"]) if r["valor"] and r["precio_fichaje"] else None
        aviso = "" if r["estado"] == "OK" else f"  [{r['estado']}]"
        print(f"  {r['jugador']:<20} media {med(r['media']):>5}  partidos {str(r['partidos']):>3}  "
              f"valor {eur(r['valor']):>14}  vs fichaje {eur(balance):>12}{aviso}")

# 2) Candidatos a vender
print("\n" + "=" * 78 + "\n CANDIDATOS A VENDER\n" + "=" * 78)
ventas = []
for r in mios:
    motivos = []
    if not r["disponible"]:
        motivos.append(r["estado"])
    if r["fiable"] and media_pos.get(r["posicion"]) is not None \
            and r["media"] <= media_pos[r["posicion"]] - DIFERENCIA_VENTA:
        motivos.append(f"media {med(r['media'])} muy por debajo de su posición ({med(media_pos[r['posicion']])})")
    if r["media"] is None or (r["partidos"] or 0) < MIN_PARTIDOS:
        motivos.append("casi no juega")
    if (r["variacion_dia"] or 0) < 0:
        motivos.append(f"valor bajando ({eur(r['variacion_dia'])}/día)")
    if motivos and (len(motivos) > 1 or "valor bajando" not in motivos[0]):
        ventas.append((r, motivos))

for r, motivos in sorted(ventas, key=lambda x: len(x[1]), reverse=True):
    print(f"  {r['jugador']:<20} {r['posicion']:<15} valor {eur(r['valor']):>14}  → {'; '.join(motivos)}")
if not ventas:
    print("  Ninguno destacable.")

# 3) Cambios sugeridos con plan de financiación
print("\n" + "=" * 78 + "\n FICHAJES QUE PUEDES PAGAR (con plan de ventas)\n" + "=" * 78)

def referencia(r):
    """Media con la que comparo a mi jugador: lesionados o sin media cuentan como 0."""
    if r["media"] is None or r.get("estado", "").startswith("Lesionado"):
        return 0.0
    return r["media"]

def plan_financiacion(fichaje, sustituido):
    """Ventas necesarias para pagar el fichaje sin quedar en negativo.
    Empieza por el sustituido y añade candidatos a venta (de más a menos valor)
    respetando el mínimo por posición. Devuelve (ventas, caja_final) o None."""
    ventas_plan = [sustituido]
    caja_plan = caja + (sustituido["valor"] or 0)
    conteo = {p: sum(1 for r in mios if r["posicion"] == p) for p in ORDEN_POS}
    conteo[sustituido["posicion"]] -= 1
    conteo[fichaje["posicion"]] += 1

    precio = precio_compra(fichaje)
    while caja_plan < precio and len(ventas_plan) < MAX_VENTAS_PLAN:
        elegibles = [r for r, _ in ventas if r not in ventas_plan
                     and conteo[r["posicion"]] - 1 >= MINIMO_POSICION[r["posicion"]]]
        if not elegibles:
            break
        falta = precio - caja_plan
        cubren = [r for r in elegibles if (r["valor"] or 0) >= falta]
        if cubren:   # una sola venta basta: la del jugador menos útil
            r = min(cubren, key=lambda r: (referencia(r), r["valor"] or 0))
        else:        # ninguna basta: la de más valor y seguir
            r = max(elegibles, key=lambda r: r["valor"] or 0)
        ventas_plan.append(r)
        conteo[r["posicion"]] -= 1
        caja_plan += r["valor"] or 0
    if caja_plan < precio:
        return None
    return ventas_plan, caja_plan - precio

cambios, fuera_alcance = [], []
for m in mercado:
    if not (m["disponible"] and m["fiable"]):
        continue
    mismos = [r for r in mios if r["posicion"] == m["posicion"]]
    if not mismos:
        continue
    # El fichaje debe estar al menos al nivel medio de mi posición
    if media_pos.get(m["posicion"]) is not None and m["media"] < media_pos[m["posicion"]]:
        continue
    peor = min(mismos, key=referencia)
    mejora = m["media"] - referencia(peor)
    if mejora < MARGEN_MEJORA:
        continue
    plan = plan_financiacion(m, peor)
    if plan is None:
        fuera_alcance.append(m)
        continue
    ventas_plan, caja_final = plan
    cambios.append({"fichar": m, "sustituido": peor, "mejora": mejora,
                    "ventas": ventas_plan, "caja_final": caja_final})

# Primero los que requieren menos ventas; a igualdad, más mejora
cambios.sort(key=lambda c: (len(c["ventas"]), -c["mejora"]))
for c in cambios:
    m, v = c["fichar"], c["sustituido"]
    print(f" ✔ Fichar {m['jugador']} ({m['posicion']}, media {med(m['media'])}, "
          f"{eur(precio_compra(m))}, vende: {m.get('vendedor') or '?'})")
    print(f"     sustituye a {v['jugador']} (media {med(v['media'])}"
          f"{', ' + v['estado'] if v['estado'] != 'OK' else ''})  →  mejora +{c['mejora']:.1f} pts/partido")
    print("     ventas necesarias: " + ", ".join(
        f"{r['jugador']} ({eur(r['valor'])}, media {med(r['media'])})" for r in c["ventas"]))
    print(f"     saldo después: {eur(c['caja_final'])}\n")
if not cambios:
    print("  Con tu saldo y vendiendo como mucho "
          f"{MAX_VENTAS_PLAN} candidatos no llegas a ningún fichaje que mejore tu equipo.")
if fuera_alcance:
    print("  Fuera de alcance (mejorarían el equipo pero no se pueden pagar): "
          + ", ".join(f"{m['jugador']} ({eur(precio_compra(m))})" for m in fuera_alcance))

# 4) Ventas sin reponer (solo si sobran jugadores en la posición)
print("\n" + "=" * 78 + "\n VENTAS PARA HACER CAJA (sin reponer, cada una por separado)\n" + "=" * 78)
hay = False
for pos in ORDEN_POS:
    grupo = [r for r in mios if r["posicion"] == pos]
    sobran = len(grupo) - MINIMO_POSICION[pos]
    candidatos = [r for r, _ in ventas if r["posicion"] == pos]
    for r in candidatos[:max(sobran, 0)]:
        hay = True
        print(f"  {r['jugador']:<20} {pos:<15} +{eur(r['valor'])} a caja "
              f"(te quedarías con {len(grupo) - 1} {pos.lower()}s)")
if not hay:
    print("  Ninguna: o no hay candidatos o te quedarías corto en alguna posición.")

print("\nNota: son sugerencias según media y estado actuales; no predicen el rendimiento futuro.")
