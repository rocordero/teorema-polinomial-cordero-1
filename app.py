import base64
import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from flask import Flask, jsonify, request, send_from_directory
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

# Credenciales de PayPal en variables de entorno de Render
PAYPAL_CLIENT_ID = os.environ.get("PAYPAL_CLIENT_ID", "").strip()
PAYPAL_CLIENT_SECRET = os.environ.get("PAYPAL_CLIENT_SECRET", "").strip()
PAYPAL_API_BASE = os.environ.get("PAYPAL_API_BASE", "https://api-m.paypal.com").strip().rstrip("/")

# Registro simple en memoria de órdenes ya canjeadas para evitar doble uso
ORDENES_CANJEADAS: set[str] = set()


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


def _solicitud_paypal(metodo: str, ruta: str, token: str | None = None, datos_form: dict | None = None) -> tuple[int, dict]:
    url = f"{PAYPAL_API_BASE}{ruta}"
    cuerpo = None
    headers = {}

    if datos_form is not None:
        cuerpo = urllib.parse.urlencode(datos_form).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    else:
        headers["Content-Type"] = "application/json"

    if token:
        headers["Authorization"] = f"Bearer {token}"
    else:
        credenciales = f"{PAYPAL_CLIENT_ID}:{PAYPAL_CLIENT_SECRET}".encode("utf-8")
        headers["Authorization"] = "Basic " + base64.b64encode(credenciales).decode("utf-8")

    req = urllib.request.Request(url, data=cuerpo, headers=headers, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            texto = resp.read().decode("utf-8")
            return resp.status, json.loads(texto) if texto else {}
    except urllib.error.HTTPError as exc:
        texto = exc.read().decode("utf-8", errors="replace")
        try:
            detalle = json.loads(texto) if texto else {}
        except json.JSONDecodeError:
            detalle = {"detalle": texto}
        return exc.code, detalle


def obtener_token_paypal() -> str | None:
    if not PAYPAL_CLIENT_ID or not PAYPAL_CLIENT_SECRET:
        return None
    status, data = _solicitud_paypal(
        "POST",
        "/v1/oauth2/token",
        datos_form={"grant_type": "client_credentials"},
    )
    if status == 200:
        return data.get("access_token")
    return None


def verificar_orden_paypal(order_id: str) -> tuple[bool, str]:
    token = obtener_token_paypal()
    if not token:
        return False, "Falta configurar PAYPAL_CLIENT_ID o PAYPAL_CLIENT_SECRET en el servidor."

    order_id_seguro = urllib.parse.quote(order_id.strip(), safe="")
    status, orden = _solicitud_paypal("GET", f"/v2/checkout/orders/{order_id_seguro}", token=token)
    if status != 200 or not isinstance(orden, dict):
        return False, "No se pudo consultar la orden en PayPal."

    if orden.get("status") != "COMPLETED":
        return False, f"El pago aún no está completado (estado: {orden.get('status', 'desconocido')})."

    unidades = orden.get("purchase_units") or []
    if not unidades:
        return False, "La orden de PayPal no contiene unidades de compra."

    monto = (unidades[0].get("amount") or {})
    moneda = (monto.get("currency_code") or "").upper()
    valor_str = (monto.get("value") or "").strip()

    try:
        valor_num = float(valor_str)
    except ValueError:
        return False, "Monto de PayPal inválido."

    if moneda != "USD" or abs(valor_num - 1.0) > 1e-6:
        return False, f"Se requiere un pago de $1.00 USD (recibido: {valor_str} {moneda})."

    return True, ""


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


@app.route("/api/confirmar-pago", methods=["POST"])
def api_confirmar_pago():
    data = request.get_json(silent=True) or {}
    order_id = str(data.get("orderID") or "").strip()

    if not order_id:
        return jsonify({"error": "Falta el identificador de la orden de PayPal (orderID)."}), 400

    if order_id in ORDENES_CANJEADAS:
        return jsonify({"error": "Esta orden de PayPal ya fue utilizada."}), 409

    valido, motivo = verificar_orden_paypal(order_id)
    if not valido:
        return jsonify({"error": motivo}), 400

    ORDENES_CANJEADAS.add(order_id)
    codigo_actual = generar_codigo_ventana(obtener_ventana_actual())

    return jsonify({
        "codigo": codigo_actual,
        "intervalo_segundos": INTERVALO_SEGUNDOS,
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
