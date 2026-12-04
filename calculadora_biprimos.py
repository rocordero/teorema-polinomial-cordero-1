import gc
import math
import multiprocessing as mp
import os
import random
import secrets
import subprocess
import sys
import time
from queue import Empty
from sympy import isprime, primerange

TRY_GMPY2 = True
try:
    import gmpy2
    from gmpy2 import mpz
except ImportError:
    try:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "-q", "gmpy2"]
        )
        import gmpy2
        from gmpy2 import mpz
    except Exception:
        TRY_GMPY2 = False

PRIMOS_PEQUENOS = [
    3, 5, 7, 11, 13, 17, 19, 23, 29, 31,
    37, 41, 43, 47, 53, 59, 61, 67, 71,
    73, 79, 83, 89, 97, 101, 103, 107,
    109, 113, 127, 131, 137, 139, 149,
    151, 157, 163, 167, 173, 179, 181,
    191, 193, 197, 199,
]

PRIMOS_BASE_P = list(primerange(3, 48))
WHEEL = 2310
RESIDUOS_VALIDOS = tuple(r for r in range(WHEEL) if math.gcd(r, WHEEL) == 1)
LOG2_10 = math.log2(10)

DIGITOS_B_MIN = 30
DIGITOS_B_MAX = 36
DIGITOS_R_MIN = 30
DIGITOS_R_MAX = 36
MAX_WORKERS = int(os.environ.get("BIPRIMOS_WORKERS", "4"))


def _num_workers_optimos():
    cores = mp.cpu_count() or 1
    return max(1, min(cores, MAX_WORKERS))


def _borrar_sensibles(*objetos):
    for obj in objetos:
        if isinstance(obj, (dict, list, set)):
            obj.clear()
    gc.collect()


def digitos(n):
    if n == 0:
        return 1
    return len(str(abs(n)))


def bits_de(n):
    if n <= 0:
        return 0
    return int(n).bit_length()


def bits_para_digitos(num_digitos):
    if num_digitos <= 1:
        return 2
    return math.ceil((num_digitos - 1) * LOG2_10) + 1


def _entero_aleatorio_digitos(min_digitos, max_digitos):
    num_digitos = min_digitos + secrets.randbelow(max_digitos - min_digitos + 1)
    limite_inf = 10 ** (num_digitos - 1) if num_digitos > 1 else 1
    limite_sup = 10 ** num_digitos
    return secrets.randbelow(limite_sup - limite_inf) + limite_inf


def elegir_objetivos_bits():
    if secrets.randbelow(100) < 35:
        escalones = [370, 410, 450, 490]
        base_escalon = secrets.choice(escalones) + secrets.randbelow(25)
    else:
        base_escalon = 315 + secrets.randbelow(30)

    segundo_escalon = base_escalon + 18 + secrets.randbelow(22)
    min_bits_1 = max(1050, bits_para_digitos(base_escalon))
    min_bits_2 = max(min_bits_1 + 60, bits_para_digitos(segundo_escalon))
    return min_bits_1, min_bits_2


def tiempo_espera_por_bits(min_bits):
    if min_bits <= 1300:
        return 5.0
    if min_bits <= 1600:
        return 8.0
    return 11.0


def generar_P_aleatorio(excluir_P=None):
    while True:
        p0 = secrets.choice(PRIMOS_BASE_P)
        u = secrets.randbelow(120) + 2
        v = secrets.randbelow(120) + 1
        P = u * u - u * v + p0 * v * v
        es_primo_p = gmpy2.is_prime(P, 25) if TRY_GMPY2 else isprime(P)
        if P > 1 and P != excluir_P and es_primo_p:
            return int(P)


def generar_polinomio_cordero(excluir_P=None, usar_rama_2=False):
    while True:
        b1 = _entero_aleatorio_digitos(DIGITOS_B_MIN, DIGITOS_B_MAX)
        b2 = _entero_aleatorio_digitos(DIGITOS_B_MIN, DIGITOS_B_MAX)
        if (
            b1 != b2
            and math.gcd(b1, b2) == 1
            and math.gcd(b1, WHEEL) == 1
            and math.gcd(b2, WHEEL) == 1
        ):
            break

    r = _entero_aleatorio_digitos(DIGITOS_R_MIN, DIGITOS_R_MAX)
    P = generar_P_aleatorio(excluir_P=excluir_P)

    inv_b2 = pow(b2, -1, b1)
    alpha = (-r * inv_b2) % b1
    beta = b2 - (b2 * alpha + r) // b1

    if not usar_rama_2:
        A = b1 * b1
        B = 2 * alpha * b1 - b1 * b1
        C = alpha * alpha - alpha * b1 + P * b1 * b1
    else:
        A = b2 * b2
        B = -2 * beta * b2 + b2 * b2
        C = beta * beta - beta * b2 + P * b2 * b2

    params = {
        "b1": b1,
        "b2": b2,
        "r": r,
        "P": P,
    }
    return A, B, C, params


def es_probable_primo_cripto(n, k_rounds=40, rng=None):
    if TRY_GMPY2:
        val = n if isinstance(n, mpz) else mpz(n)
        return bool(gmpy2.is_prime(val, k_rounds))

    if n < 2:
        return False
    if n in (2, 3):
        return True
    if not (n & 1) or n % 5 == 0:
        return False

    for q in PRIMOS_PEQUENOS:
        if n == q:
            return True
        if n % q == 0:
            return False

    d = n - 1
    s = 0
    while (d & 1) == 0:
        d >>= 1
        s += 1

    gen = rng if rng is not None else random.Random(secrets.randbits(128))
    for _ in range(k_rounds):
        a = gen.randrange(2, n - 1)
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue

        compuesto = True
        for _ in range(s - 1):
            x = (x * x) % n
            if x == n - 1:
                compuesto = False
                break

        if compuesto:
            return False

    return True


def construir_residuos_prohibidos_unico(A, B, C):
    prohibidos = {}
    for q in PRIMOS_PEQUENOS:
        Aq, Bq, Cq = A % q, B % q, C % q
        malos = frozenset(
            k for k in range(q) if (Aq * k * k + Bq * k + Cq) % q == 0
        )
        if len(malos) >= q:
            prohibidos.clear()
            return None
        if malos:
            prohibidos[q] = malos
    return prohibidos


def k_minimo(A, B, C, target):
    if A <= 0:
        return 0
    D = B * B - 4 * A * (C - target)
    if D < 0:
        return 0
    raiz = math.isqrt(D)
    k = max(0, (-B + raiz) // (2 * A))
    while k > 0 and (A * (k - 1) * (k - 1) + B * (k - 1) + C) >= target:
        k -= 1
    while (A * k * k + B * k + C) < target:
        k += 1
    return k


def calcular_base_para_bits(min_bits, A, B, C):
    target = 1 << (min_bits - 1)
    k_min = k_minimo(A, B, C, target)
    k_min = (102 * k_min) // 100 + 100

    while bits_de(A * k_min * k_min + B * k_min + C) < min_bits:
        k_min = (101 * k_min) // 100 + 1

    return ((k_min // WHEEL) + 1) * WHEEL


def _candidatos_wheel_paso(residuos_rotados, primos_activos, rem_base, res_mod, prohibidos):
    if not primos_activos:
        return residuos_rotados

    filtrados = []
    for r_wheel in residuos_rotados:
        cribado = False
        for q in primos_activos:
            if ((rem_base[q] + res_mod[(r_wheel, q)]) % q) in prohibidos[q]:
                cribado = True
                break
        if not cribado:
            filtrados.append(r_wheel)
    return filtrados


def _worker_loop(
    worker_id,
    num_workers,
    task_queue,
    queue_resultado,
    zona_actual,
):
    rng = random.Random(secrets.randbits(128) + worker_id)
    rot = worker_id % len(RESIDUOS_VALIDOS)
    residuos_rotados = RESIDUOS_VALIDOS[rot:] + RESIDUOS_VALIDOS[:rot]
    paso_worker = num_workers * WHEEL

    try:
        while True:
            tarea = task_queue.get()
            if tarea is None:
                return

            (
                mi_zona,
                base_busqueda,
                A,
                B,
                C,
                prohibidos,
                target_bits,
            ) = tarea

            if zona_actual.value != mi_zona:
                prohibidos.clear()
                del tarea, prohibidos
                gc.collect()
                continue

            primos_activos = tuple(prohibidos.keys())
            k_actual = base_busqueda + (worker_id * WHEEL)
            rem_base = {q: int(k_actual % q) for q in primos_activos}
            paso_mod = {q: int(paso_worker % q) for q in primos_activos}
            res_mod = {
                (r_wheel, q): r_wheel % q
                for r_wheel in residuos_rotados
                for q in primos_activos
            }

            if TRY_GMPY2:
                A_m = mpz(A)
                B_m = mpz(B)
                C_m = mpz(C)
                k_m = mpz(k_actual)
                paso_m = mpz(paso_worker)
                res_mpz = {r_wheel: mpz(r_wheel) for r_wheel in residuos_rotados}

                while zona_actual.value == mi_zona:
                    candidatos = _candidatos_wheel_paso(
                        residuos_rotados, primos_activos, rem_base, res_mod, prohibidos
                    )
                    for r_wheel in candidatos:
                        if zona_actual.value != mi_zona:
                            break

                        K_m = k_m + res_mpz[r_wheel]
                        F_m = (A_m * K_m + B_m) * K_m + C_m
                        if (
                            (F_m & 1)
                            and F_m.bit_length() >= target_bits
                            and gmpy2.is_prime(F_m, 20)
                        ):
                            if zona_actual.value == mi_zona:
                                queue_resultado.put((mi_zona, int(F_m)))
                            break

                    k_m += paso_m
                    for q in primos_activos:
                        rem_base[q] = (rem_base[q] + paso_mod[q]) % q
            else:
                while zona_actual.value == mi_zona:
                    candidatos = _candidatos_wheel_paso(
                        residuos_rotados, primos_activos, rem_base, res_mod, prohibidos
                    )
                    for r_wheel in candidatos:
                        if zona_actual.value != mi_zona:
                            break

                        K = k_actual + r_wheel
                        F = (A * K + B) * K + C
                        if (
                            (F & 1)
                            and F.bit_length() >= target_bits
                            and es_probable_primo_cripto(F, k_rounds=21, rng=rng)
                        ):
                            if zona_actual.value == mi_zona:
                                queue_resultado.put((mi_zona, F))
                            break

                    k_actual += paso_worker
                    for q in primos_activos:
                        rem_base[q] = (rem_base[q] + paso_mod[q]) % q

            rem_base.clear()
            paso_mod.clear()
            res_mod.clear()
            prohibidos.clear()
    finally:
        gc.collect()


def _crear_pool_persistente(num_cores):
    task_queue = mp.Queue()
    queue_resultado = mp.Queue()
    zona_actual = mp.Value("i", 0)
    procesos = []

    for w_id in range(num_cores):
        p = mp.Process(
            target=_worker_loop,
            args=(
                w_id,
                num_cores,
                task_queue,
                queue_resultado,
                zona_actual,
            ),
        )
        p.start()
        procesos.append(p)

    return procesos, task_queue, queue_resultado, zona_actual


def _cerrar_pool_persistente(procesos, task_queue, queue_resultado, zona_actual):
    with zona_actual.get_lock():
        zona_actual.value += 1
    for _ in procesos:
        task_queue.put(None)
    for p in procesos:
        p.join(timeout=1.0)
        if p.is_alive():
            p.terminate()
            p.join()
    task_queue.cancel_join_thread()
    task_queue.close()
    queue_resultado.cancel_join_thread()
    queue_resultado.close()
    procesos.clear()
    gc.collect()


def _enviar_zona(
    num_cores, task_queue, zona_actual, base_busqueda, A, B, C, prohibidos, target_bits
):
    with zona_actual.get_lock():
        zona_actual.value += 1
        mi_zona = zona_actual.value
    tarea = (mi_zona, base_busqueda, A, B, C, prohibidos, target_bits)
    for _ in range(num_cores):
        task_queue.put(tarea)
    return mi_zona


def buscar_factor_paralelo(
    base_busqueda,
    A,
    B,
    C,
    prohibidos,
    target_bits,
    etiqueta_fase,
    max_segundos=8.0,
    pool_ctx=None,
):
    num_cores = _num_workers_optimos()

    pool_propio = pool_ctx is None
    if pool_propio:
        procesos, task_queue, queue_resultado, zona_actual = _crear_pool_persistente(num_cores)
    else:
        procesos, task_queue, queue_resultado, zona_actual = pool_ctx

    while True:
        try:
            queue_resultado.get_nowait()
        except Empty:
            break

    mi_zona = _enviar_zona(
        num_cores, task_queue, zona_actual, base_busqueda, A, B, C, prohibidos, target_bits
    )

    t_inicio = time.perf_counter()
    limite_total = t_inicio + max_segundos
    primo_encontrado = None
    min_bits_req = max(1050, target_bits)

    try:
        while primo_encontrado is None:
            ahora = time.perf_counter()
            restante = limite_total - ahora
            if restante <= 0:
                break

            espera = max(0.01, min(0.1, restante))
            try:
                zona_item, candidato = queue_resultado.get(timeout=espera)
                if zona_item == mi_zona and candidato.bit_length() >= min_bits_req:
                    primo_encontrado = candidato
                    break
            except Empty:
                continue
    finally:
        with zona_actual.get_lock():
            zona_actual.value += 1
        if pool_propio:
            _cerrar_pool_persistente(
                procesos, task_queue, queue_resultado, zona_actual
            )
        _borrar_sensibles(prohibidos)

    return primo_encontrado


def buscar_factor_con_reintento(
    min_bits,
    etiqueta_fase,
    excluir_P=None,
    usar_rama_2=False,
    max_intentos=10,
    pool_ctx=None,
):
    min_bits = max(1050, min_bits)
    espera_base = tiempo_espera_por_bits(min_bits)
    num_cores = _num_workers_optimos()
    pool_propio = pool_ctx is None
    if pool_propio:
        pool_ctx = _crear_pool_persistente(num_cores)

    try:
        for _ in range(1, max_intentos + 1):
            while True:
                A, B, C, params = generar_polinomio_cordero(
                    excluir_P=excluir_P, usar_rama_2=usar_rama_2
                )
                prohibidos = construir_residuos_prohibidos_unico(A, B, C)
                if prohibidos is not None:
                    break

            base = calcular_base_para_bits(min_bits, A, B, C)
            primo = buscar_factor_paralelo(
                base,
                A,
                B,
                C,
                prohibidos,
                min_bits,
                etiqueta_fase,
                max_segundos=espera_base,
                pool_ctx=pool_ctx,
            )
            _borrar_sensibles(prohibidos)

            if primo is not None and bits_de(primo) >= 1050:
                return primo, params

        while True:
            A, B, C, params = generar_polinomio_cordero(
                excluir_P=excluir_P, usar_rama_2=usar_rama_2
            )
            prohibidos = construir_residuos_prohibidos_unico(A, B, C)
            if prohibidos is not None:
                break
        base = calcular_base_para_bits(min_bits, A, B, C)
        primo = buscar_factor_paralelo(
            base,
            A,
            B,
            C,
            prohibidos,
            min_bits,
            etiqueta_fase,
            max_segundos=max(espera_base * 2.0, 20.0),
            pool_ctx=pool_ctx,
        )
        _borrar_sensibles(prohibidos)
        return primo, params
    finally:
        if pool_propio:
            _cerrar_pool_persistente(*pool_ctx)


def comprobar_semiprimo(primo1, primo2, NP, min_bits):
    assert primo1 != primo2, "Error: los factores deben ser distintos."
    assert primo1 * primo2 == NP, "Error: NP no coincide con el producto de los factores."
    assert bits_de(primo1) >= max(1050, min_bits), (
        f"Error: factor 1 tiene menos de {max(1050, min_bits)} bits."
    )
    assert bits_de(primo2) >= max(1050, min_bits), (
        f"Error: factor 2 tiene menos de {max(1050, min_bits)} bits."
    )
    assert es_probable_primo_cripto(primo1, k_rounds=40), (
        "Error: factor 1 no pasó la prueba de primalidad."
    )
    assert es_probable_primo_cripto(primo2, k_rounds=40), (
        "Error: factor 2 no pasó la prueba de primalidad."
    )
    return True


def ejecutar_calculo_biprimo():
    t_inicio = time.perf_counter()
    MIN_BITS_1, MIN_BITS_2 = elegir_objetivos_bits()

    num_cores = _num_workers_optimos()
    pool_global = _crear_pool_persistente(num_cores)

    try:
        F1, params1 = buscar_factor_con_reintento(
            MIN_BITS_1,
            "1",
            excluir_P=None,
            usar_rama_2=False,
            pool_ctx=pool_global,
        )

        while True:
            F2, params2 = buscar_factor_con_reintento(
                MIN_BITS_2,
                "2",
                excluir_P=params1["P"],
                usar_rama_2=True,
                pool_ctx=pool_global,
            )
            if bits_de(F2) - bits_de(F1) >= 60:
                break
            MIN_BITS_2 += 8
    finally:
        _cerrar_pool_persistente(*pool_global)

    NP = F1 * F2
    comprobar_semiprimo(F1, F2, NP, 1050)
    tiempo_calculo = time.perf_counter() - t_inicio
    return F1, F2, NP, tiempo_calculo


if __name__ == "__main__":
    F1, F2, NP, tiempo_calculo = ejecutar_calculo_biprimo()
    print(f"F1 = {F1}")
    print(f"F2 = {F2}")
    print(f"NP = {NP}")
    print(f"Tiempo de cálculo: {tiempo_calculo:.3f} s")
