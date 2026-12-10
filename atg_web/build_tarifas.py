#!/usr/bin/env python3
"""
All Travel - actualizador de tarifas.

Lee los CSV de tarifas y reescribe la constante `const D={...}` dentro del HTML
del cotizador. NO modifica ninguna otra parte del HTML.

Uso:
    python build_tarifas.py [carpeta_con_csv] [archivo.html] [salida.html]

Por defecto: carpeta actual, el primer .html de la carpeta, y escribe
"<nombre> (actualizado).html" (no pisa el original).

Archivos que lee (los nombres se buscan por patrón, el número de versión puede cambiar):
    *CSV HTL*.csv        -> tarifas de hotel        (separador |)
    *CSV TRP*.csv        -> transporte              (separador |)
    *CSV EQP*.csv        -> equipos                 (separador |)
    *CSV MEC*.csv        -> pases                   (separador |)
    *Tablas Serv.Adic*   -> clases (no tienen CSV propio) (separador ,)
    *Tablas Ex*          -> programas, hoteles, habitaciones, ocupaciones (separador ,)
"""
import csv, glob, json, os, sys
from datetime import date

csv.field_size_limit(10**9)


def find(folder, pat):
    r = sorted(glob.glob(os.path.join(folder, pat)))
    if not r:
        sys.exit(f"ERROR: no encuentro un archivo que coincida con '{pat}' en {folder}")
    return r[-1]


def pipe(path):
    """CSV con | y un | final por línea -> lista de dicts."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.reader(f, delimiter="|")
        head = [h.strip() for h in next(rd)]
        out = []
        for r in rd:
            if not any(c.strip() for c in r):
                continue
            out.append({h: (r[i].strip() if i < len(r) else "") for i, h in enumerate(head) if h})
        return out


def num(s):
    """'3784320' / '3.784.320' / '3784320,5' -> int (pesos enteros)."""
    s = (s or "").strip().replace("$", "").replace(" ", "")
    if not s:
        return 0
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    return int(round(float(s)))


def ival(s, default=0):
    s = (s or "").strip()
    return int(float(s.replace(",", "."))) if s else default


MESES = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
         "jul": 7, "ago": 8, "sep": 9, "set": 9, "oct": 10, "nov": 11, "dic": 12}


def serial(label, year):
    """'13 jun' -> serial de Excel (46186 = 13/06/2026)."""
    d, m = label.strip().split()[:2]
    dd = date(year, MESES[m[:3].lower()], int(d))
    return (dd - date(1899, 12, 30)).days


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else "."
    html = sys.argv[2] if len(sys.argv) > 2 else None
    if not html:
        cands = [p for p in glob.glob(os.path.join(folder, "*.html")) if "(actualizado)" not in p]
        if not cands:
            sys.exit("ERROR: no encuentro el .html del cotizador")
        html = cands[0]
    out = sys.argv[3] if len(sys.argv) > 3 else html[:-5] + " (actualizado).html"

    htl = pipe(find(folder, "*CSV HTL*.csv"))
    trp = pipe(find(folder, "*CSV TRP*.csv"))
    eqp = pipe(find(folder, "*CSV EQP*.csv"))
    mec = pipe(find(folder, "*CSV MEC*.csv"))

    # ---------- HTML actual: año base y datos que no vienen en los CSV ----------
    src = open(html, encoding="utf-8").read()
    i = src.index("const D=")
    old, end = json.JSONDecoder().raw_decode(src, i + len("const D="))  # end ya es absoluto
    year = date(1899, 12, 30).toordinal()
    first_serial = old["I"][next(iter(old["I"]))][0][2]
    year = date.fromordinal(date(1899, 12, 30).toordinal() + first_serial).year

    # ---------- Tablas Ex: programas, ingresos, hoteles, habitaciones, ocupaciones ----------
    with open(find(folder, "*Tablas Ex*.csv"), encoding="utf-8-sig", newline="") as f:
        tx = list(csv.reader(f))
    # fila 0 = títulos de bloque, fila 1 = encabezados, datos desde fila 2
    hdr = [h.strip() for h in tx[1]]

    def block(start_col, ncols):
        rows = []
        for r in tx[2:]:
            seg = [(r[c].strip() if c < len(r) else "") for c in range(start_col, start_col + ncols)]
            if seg[0]:
                rows.append(seg)
        return rows

    def col(name, nth=0):
        idx = [i for i, h in enumerate(hdr) if h == name]
        return idx[nth]

    P = {}
    for r in block(col("Id_Programa", 1), 5):          # Id, Nombre, Desc, DiasSki, Noches
        P[r[0]] = [r[1], ival(r[4])]
    ing_rows = block(col("Id_FechaIn", 1), 4)          # IN, nombre, PR, desc
    hot_all = {r[0]: [r[1], r[2]] for r in block(col("Id_Hotel", 1), 3)}
    rm_all = {r[0]: r[2] for r in block(col("Id_RoomType", 1), 3)}   # Id, Hab_Nombre, Hab_Descripcion
    oc_all = {r[0]: r[1] for r in block(col("Id_OcupationType", 1), 2)}

    # ---------- D.T: hoteles ----------
    T, used_h, used_r = {}, set(), set()
    malas = 0
    for r in htl:
        if not (r["Id_Hotel"] and r["Id_RoomType"] and r["Id_Programa"] and r["Id_FechaIn"]):
            malas += 1
            continue
        pr, ing, ht = r["Id_Programa"], r["Id_FechaIn"], r["Id_Hotel"]
        T.setdefault(pr, {}).setdefault(ing, {}).setdefault(ht, []).append(
            [r["Id_RoomType"], r["Id_OcupationType"], num(r["Ars_TarifaRack"]), num(r["Ars_TarifaFinal"])])
        used_h.add(ht); used_r.add(r["Id_RoomType"])

    if malas:
        print(f"AVISO: {malas} filas de hotel con #REF!/vacíos se omitieron")

    # ---------- D.S: servicios por ingreso|programa ----------
    S = {}

    def add(pr, ing, item):
        S.setdefault(ing + "|" + pr, []).append(item)

    ing_serial = {}  # IN -> serial (sale del CSV de transporte, que trae la fecha como número)
    for r in trp:
        try:
            ing_serial[r["Id_FechaIn"]] = int(float(r["Ingreso_Nombre"]))
        except ValueError:
            pass

    for r in mec:
        add(r["Id_Programa"], r["Id_FechaIn"],
            ["pase", r["ServicioAdic_Nombre"], ival(r["Edad_Desde"]), ival(r["Edad_Hasta"]), num(r["Ars_TarifaFinal"]), "P", 0, 0])
    for r in eqp:
        add(r["Id_Programa"], r["Id_FechaIn"],
            ["equipo", r["ServicioAdic_Nombre"], ival(r["Edad_Desde"]), ival(r["Edad_Hasta"]), num(r["Ars_TarifaFinal"]), "P", 0, 0])

    # clases: no hay CSV propio, salen del bloque "Tabla Clases" de Tablas Serv.Adic
    with open(find(folder, "*Tablas Serv.Adic*.csv"), encoding="utf-8-sig", newline="") as f:
        ts = list(csv.reader(f))
    start = [i for i, c in enumerate(ts[0]) if c.strip() == "Tabla Clases"][0]
    for r in ts[2:]:
        seg = [(r[c].strip() if c < len(r) else "") for c in range(start, start + 10)]
        if not seg[0]:
            continue
        if not seg[3].replace(".", "").replace(",", "").isdigit():
            print(f"AVISO: clase {seg[0]} ({seg[1]}) sin tarifa ('{seg[3]}'), se omite")
            continue
        add(seg[6], seg[4], ["clase", seg[1], ival(seg[8]), ival(seg[9]), num(seg[3]), "P", 0, 0])

    fix = 0
    for r in trp:
        if "MOUTibus" in r["ServicioAdic_Nombre"]:   # error de Excel (buscar/reemplazar IN->OUT) en el origen
            r["ServicioAdic_Nombre"] = r["ServicioAdic_Nombre"].replace("MOUTibus", "Minibus"); fix += 1
    if fix:
        print(f"AVISO: {fix} nombres de transporte tenían 'MOUTibus'; se corrigieron a 'Minibus' (corregilo también en tu Excel)")
    for r in trp:
        tipo = (r["Tipo_Tarifa"] or "P").strip().upper()[:1]
        add(r["Id_Programa"], r["Id_FechaIn"],
            ["trans", r["ServicioAdic_Nombre"], 0, 99, num(r["Ars_TarifaFinal"]), tipo,
             ival(r["Cantidad_Min"]), ival(r["Cantidad_Max"])])

    # orden de tipos dentro de cada ingreso: pase, equipo, clase, trans (estable)
    orden = {"pase": 0, "equipo": 1, "clase": 2, "trans": 3}
    for k in S:
        S[k].sort(key=lambda x: orden[x[0]])

    # ---------- D.I: fechas de ingreso por programa ----------
    I = {}
    for ing, nombre, pr, _ in ing_rows:
        if pr not in T or ing not in T[pr]:
            continue  # sólo ingresos que tienen tarifa de hotel
        ser = ing_serial.get(ing) or serial(nombre, year)
        I.setdefault(pr, []).append([ing, nombre[:1].upper() + nombre[1:].replace("jun", "Jun"), ser])
    # nombres tal como estaban ("13 Jun"): capitalizar el mes
    for pr in I:
        for it in I[pr]:
            d, m = it[1].split()[:2]
            it[1] = f"{d} {m.capitalize()}"

    new = {
        "P": {k: v for k, v in P.items() if k in T},
        "I": I,
        "H": {k: hot_all[k] for k in sorted(used_h) if k in hot_all},
        "R": {k: rm_all[k] for k in sorted(used_r) if k in rm_all},
        "O": dict(sorted(oc_all.items())),
        "T": T,
        "S": S,
    }

    # ---------- reporte ----------
    print("=== Resumen de la carga ===")
    print(f"Programas: {len(new['P'])} | Ingresos: {sum(len(v) for v in I.values())} | "
          f"Hoteles: {len(new['H'])} | Habitaciones: {len(new['R'])} | Ocupaciones: {len(new['O'])}")
    print(f"Filas de hotel: {len(htl)} | Servicios: {sum(len(v) for v in S.values())} "
          f"(pases {len(mec)}, equipos {len(eqp)}, transporte {len(trp)}, clases {sum(1 for v in S.values() for x in v if x[0]=='clase')})")
    warn = 0
    for ht in used_h - set(hot_all):
        print(f"AVISO: hotel {ht} está en HTL pero no en Tablas Ex"); warn += 1
    for rt in used_r - set(rm_all):
        print(f"AVISO: habitación {rt} está en HTL pero no en Tablas Ex"); warn += 1
    for pr in T:
        for ing in T[pr]:
            if ing + "|" + pr not in S:
                print(f"AVISO: {ing}|{pr} tiene hotel pero NO tiene servicios"); warn += 1
    for k in S:
        ing, pr = k.split("|")
        if pr not in T or ing not in T[pr]:
            print(f"AVISO: servicios para {k} sin tarifa de hotel (no se podrá cotizar)"); warn += 1
    for ing_pr in S:
        for x in S[ing_pr]:
            if x[4] <= 0:
                print(f"AVISO: tarifa 0 en {ing_pr}: {x[1]}"); warn += 1
    if old:
        cambios = sum(1 for pr in T for ing in T[pr] for ht in T[pr][ing] for row in T[pr][ing][ht]
                      if not any(row == o for o in old.get("T", {}).get(pr, {}).get(ing, {}).get(ht, [])))
        print(f"Filas de hotel distintas al HTML anterior: {cambios}")
    print(f"Avisos: {warn}")

    js = json.dumps(new, ensure_ascii=False, separators=(",", ":"))
    open(out, "w", encoding="utf-8").write(src[:i] + "const D=" + js + src[end:])
    print("Listo ->", out)


if __name__ == "__main__":
    main()
