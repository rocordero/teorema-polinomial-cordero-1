import hashlib
import hmac
import os
import re
import time
from flask import Flask, jsonify, send_from_directory, request
from calculadora_biprimos import ejecutar_calculo_biprimo

app = Flask(__name__, static_folder=".")

INTERVALO_SEGUNDOS = 180  # Cambia automáticamente cada 3 minutos
PATRON_CODIGO = re.compile(r"^BIPRIMO-1USD-\d{4}$")

# Clave secreta en variables de entorno de Render (con respaldo si usas BIPRIME_ACCESS_CODE)
ROTATION_SECRET = os.environ.get(
    "BIPRIME_ROTATION_SECRET",
    os.environ.get("BIPRIME_ACCESS_CODE", "BIPRIMO-1USD-2026-CLAVE-SEGURA"),
).encode("utf-8")

# Clave opcional para consultar el código vigente de forma privada si configuras ADMIN_CODE_KEY en Render
ADMIN_CODE_KEY = os.environ.get("ADMIN_CODE_KEY", "").strip()


def obtener_ventana_actual(ahora: float | None = None) -> int:
    ts = time.time() if ahora is None else ahora
    return int(ts) // INTERVALO_SEGUNDOS


def generar_codigo_ventana(ventana: int) -> str:
    digest = hmac.new(
        ROTATION_SECRET,
        str(ventana).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    uvxy = int(digest[:8], 16) % 10000
    return f"BIPRIMO-1USD-{uvxy:04d}"


def codigo_acceso_valido(codigo: str) -> bool:
    codigo_limpio = (codigo or "").strip().upper()
    if not PATRON_CODIGO.match(codigo_limpio):
        return False

    ventana_actual = obtener_ventana_actual()
    # Se acepta la ventana actual y la anterior para evitar rechazos justo en el cambio de minuto
    codigos_vigentes = {
        generar_codigo_ventana(ventana_actual),
        generar_codigo_ventana(ventana_actual - 1),
    }
    return codigo_limpio in codigos_vigentes


@app.route("/")
def inicio():
    return send_from_directory(".", "index.html")


@app.route("/<path:archivo>")
def archivos_estaticos(archivo):
    return send_from_directory(".", archivo)


@app.route("/api/codigo-vigente", methods=["GET"])
def api_codigo_vigente():
    if not ADMIN_CODE_KEY:
        return jsonify({"error": "Endpoint no habilitado."}), 404

    clave = (request.args.get("key") or request.headers.get("X-Admin-Key") or "").strip()
    if not hmac.compare_digest(clave, ADMIN_CODE_KEY):
        return jsonify({"error": "No autorizado."}), 403

    ahora = time.time()
    ventana = obtener_ventana_actual(ahora)
    segundos_restantes = INTERVALO_SEGUNDOS - (int(ahora) % INTERVALO_SEGUNDOS)

    return jsonify({
        "codigo_actual": generar_codigo_ventana(ventana),
        "codigo_anterior": generar_codigo_ventana(ventana - 1),
        "intervalo_segundos": INTERVALO_SEGUNDOS,
        "segundos_restantes": segundos_restantes,
    })


@app.route("/api/generar", methods=["POST"])
def api_generar():
    data = request.get_json(silent=True) or {}
    codigo = (data.get("codigo") or request.headers.get("X-Access-Code") or "").strip()

    if not codigo_acceso_valido(codigo):
        return jsonify({
            "error": "Pago requerido ($1.00 USD). Completa el pago en PayPal e ingresa tu código de acceso."
        }), 403

    inicio = time.perf_counter()
    F1, F2, NP, tiempo_calculo = ejecutar_calculo_biprimo()
    elapsed = tiempo_calculo if tiempo_calculo is not None else (time.perf_counter() - inicio)

    f1_str = str(F1).strip()
    f2_str = str(F2).strip()
    np_str = str(NP).strip()

    return jsonify({
        "F1": f1_str,
        "F2": f2_str,
        "NP": np_str,
        "digitos_F1": len(f1_str),
        "digitos_F2": len(f2_str),
        "digitos_NP": len(np_str),
        "tiempo": f"{elapsed:.3f} s",
    })


if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=puerto)
