import os
import time
from flask import Flask, jsonify, send_from_directory, request
from calculadora_biprimos import ejecutar_calculo_biprimo

app = Flask(__name__, static_folder=".")
ACCESS_CODE = os.environ.get("BIPRIME_ACCESS_CODE", "BIPRIMO-1USD-2026")


@app.route("/")
def inicio():
    return send_from_directory(".", "index.html")


@app.route("/<path:archivo>")
def archivos_estaticos(archivo):
    return send_from_directory(".", archivo)


@app.route("/api/generar", methods=["POST"])
def api_generar():
    data = request.get_json(silent=True) or {}
    codigo = (data.get("codigo") or request.headers.get("X-Access-Code") or "").strip()

    if codigo != ACCESS_CODE:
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
