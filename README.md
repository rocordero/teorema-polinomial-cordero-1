# Calculadora de Biprimos

Aplicación web en Flask y Gunicorn para generar biprimos estructurados (`F1`, `F2` y `NP = F1 * F2`), mostrando la cantidad exacta de dígitos de cada número y el tiempo de cálculo en el servidor.

## Cambios incluidos
- **`app.py`**: calcula y devuelve `digitos_F1`, `digitos_F2`, `digitos_NP` y `tiempo` en `/api/generar`.
- **`index.html`**: muestra la cantidad de dígitos de `F1`, `F2` y `NP` junto con sus valores y el tiempo de cálculo.
- **`calculadora_biprimos.py`**: limita el número de procesos con `BIPRIMOS_WORKERS` (por defecto `4`) y ajusta los tiempos de espera por ronda para adaptarse a entornos con cuota de CPU compartida.
- **`styles.css`**, **`requirements.txt`**, **`Procfile`**, **`.gitignore`** y **`README.md`**: archivos base para despliegue en Render.
