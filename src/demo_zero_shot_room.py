import math
from collections import deque


class KSMLevelNode:
    """Базовый вычислительный контур одного уровня матрицы КСМ (.1 - .7)."""

    def __init__(self, code, name, etalon, tolerances, alpha=0.001, eps=1e-6, beta=0.1):
        self.code = code
        self.name = name
        self.etalon = list(etalon)
        self.base_tol = list(tolerances)
        self.current_tol = list(tolerances)
        self.alpha = alpha
        self.eps = eps
        self.beta = beta

        self.sram_history = deque(maxlen=8)
        self.amk_conductance = 0.0
        self.matrix_b = None
        self.latch_state = None
        self.mode = "FULL_CASCADE"
        self.watchdog_alert = False
        self.has_null_params = False

    def _cosine_similarity(self, vec_a, vec_b):
        num_a, num_b = [], []
        for a, b in zip(vec_a, vec_b):
            if a is not None and b is not None:
                num_a.append(a)
                num_b.append(b)
        if not num_a:
            return 1.0
        dot = sum(a * b for a, b in zip(num_a, num_b))
        norm_a = math.sqrt(sum(a * a for a in num_a))
        norm_b = math.sqrt(sum(b * b for b in num_b))
        denom = max(norm_a * norm_b, self.eps)
        return dot / denom

    def step(self, input_a, action_hint, shunt_context=0.0):
        # .1 Инициация (Слой IV + К-AER)
        index_p = {}
        self.watchdog_alert = False
        self.has_null_params = False

        for i, (e_val, a_val, tol) in enumerate(zip(self.etalon, input_a, self.current_tol)):
            if a_val is None:
                self.has_null_params = True  # Маркер null исключается из расчёта первичной невязки
                continue
            mismatch = e_val - a_val
            if abs(mismatch) > tol:
                index_p[i] = round(mismatch, 4)

            # Проверка аварийного порога Watchdog (> 50% от базового масштаба на любом уровне N1-N7)
            scale = max(abs(e_val), 1.0)
            if abs(mismatch) / scale > 0.50 and abs(mismatch) > tol * 3.0:
                self.watchdog_alert = True

        # .2 Детекция новизны (SRAM(8) + АМК)
        self.sram_history.append(len(index_p))
        if self.watchdog_alert:
            self.mode = "WATCHDOG_INTERRUPT"
        elif not index_p and self.amk_conductance >= 1.0:
            self.mode = "ZERO_DELTA"
        else:
            self.mode = "FULL_CASCADE"

        # .3 и .4 Дедукция и дивергенция (или режим удержания Last-Valid-State Latch)
        if self.mode == "FULL_CASCADE":
            self.latch_state = f"{action_hint} | ctx={round(shunt_context, 2)}"
            self.amk_conductance = min(1.0, self.amk_conductance + 0.5)
            active_layers = "ALL (.1-.7)"
        elif self.mode == "ZERO_DELTA":
            active_layers = "BYPASS .3/.4 (LATCH)"
        else:
            active_layers = "SURVIVAL (.1->.5)"

        # .5 и .6 Действие и интеграция в Matrix (опорный рабочий паттерн сверки B(t))
        clean_a = [0.0 if v is None else v for v in input_a]
        if self.matrix_b is None:
            self.matrix_b = list(clean_a)
            k_coh = 1.0
            delta_theta = 0.0
        else:
            # .7 TRN (косинусное сходство K) + Слой I (сатуратор порогов)
            k_coh = self._cosine_similarity(clean_a, self.matrix_b)
            loss = max(0.0, 1.0 - k_coh)
            raw_dtheta = -self.alpha * loss / (loss * loss + self.eps)
            delta_theta = max(-self.beta, min(self.beta, raw_dtheta))
            self.current_tol = [max(0.01, t + delta_theta) for t in self.base_tol]
            self.matrix_b = list(clean_a)

        return {
            "code": self.code,
            "name": self.name,
            "mode": self.mode,
            "layers": active_layers,
            "amk": int(self.amk_conductance * 100),
            "K": round(k_coh, 4),
            "dTheta": round(delta_theta, 4),
            "index_p": index_p,
            "has_null": self.has_null_params,
        }


class KSMMatrix7x7:
    """Полная матрица 7x7 (49 функций) с межуровневыми шунтами и генератором ритма 7.7."""

    def __init__(self):
        self.levels = {
            "N1": KSMLevelNode("N1", "Энергия",   [100.0, 50.0, 100.0, 100.0, 0.0], [10.0, 5.0, 5.0, 10.0, 5.0]),
            "N2": KSMLevelNode("N2", "Тело",      [0.0, 100.0, 0.0, 0.0],          [2.0, 20.0, 5.0, 0.15]),
            "N3": KSMLevelNode("N3", "Образы",    [0.0, 0.0, 0.0],                 [0.2, 0.2, 0.2]),
            "N4": KSMLevelNode("N4", "Коды",      [1.0, 1.0, 1.0, 1.0],            [0.2, 0.2, 0.2, 0.2]),
            "N5": KSMLevelNode("N5", "Стратегии", [0.0, 0.0, 0.0],                 [0.15, 0.15, 0.15]),
            "N6": KSMLevelNode("N6", "Самость",   [0.0, 0.0, 0.0],                 [0.15, 0.15, 0.15]),
            "N7": KSMLevelNode("N7", "Путь",      [0.0, 0.0, 0.0],                 [0.15, 0.15, 0.15]),
        }
        self.delta_t_ms = 130

    def run_tick(self, tick_label, sensor_packet, hints):
        results = {}
        zero_delta_count = 0
        probe_active = False

        for code, node in self.levels.items():
            shunt = 0.0 if tick_label == "t0" else 1.0
            res = node.step(sensor_packet[code], hints[code], shunt_context=shunt)
            results[code] = res
            if res["mode"] == "ZERO_DELTA":
                zero_delta_count += 1
            if res["has_null"]:
                probe_active = True

        # Адаптивный тактовый генератор узла 7.7
        if zero_delta_count == 0:
            self.delta_t_ms = 120  # Сжатие окна при максимальной новизне
        elif zero_delta_count < 5:
            self.delta_t_ms = 130  # Контроль фазового перехода
        else:
            self.delta_t_ms = 280  # Экономичный ритм сопровождения (5 из 7 в автоматизме)

        saved_compute = round((zero_delta_count / 7.0) * 70.0, 1)
        return results, zero_delta_count, saved_compute, self.delta_t_ms, probe_active


if __name__ == "__main__":
    ksm = KSMMatrix7x7()

    # Сценарий: Zero-Shot навигация и манипуляция в незнакомой комнате
    mission_ticks = [
        (
            "t0",
            "Фаза 1: Вход в незнакомую комнату, тень и ножка стула, вес груза = None (null)",
            {
                "N1": [92.0, 47.0, 94.0, 78.0, 12.0],
                "N2": [-1.0, 130.0, 0.0, None],   # weight = null до контакта
                "N3": [0.60, 0.70, 0.00],
                "N4": [0.90, 0.85, 0.85, 0.65],
                "N5": [0.90, 0.10, 0.12],
                "N6": [0.40, 0.10, 0.12],
                "N7": [0.85, 0.05, 0.08],
            },
            {
                "N1": "Балансировка питания",
                "N2": "Сброс преднатяга, предзахват",
                "N3": "Фокус на цилиндре в тени",
                "N4": "Сборка грамматики 3 шагов",
                "N5": "Дуговой обход ножки слева",
                "N6": "Санкция на разведку действием",
                "N7": "Сжатие такта под новизну",
            },
        ),
        (
            "t1",
            "Фаза 2: Объезд завершён, бутылка опознана (0.95), касание схвата, вес = None",
            {
                "N1": [95.0, 49.0, 99.0, 92.0, 7.0],
                "N2": [0.0, 104.0, 8.0, None],     # Касание 8 Н, вес ещё null
                "N3": [0.15, 0.10, 0.10],
                "N4": [0.90, 0.85, 0.85, 0.95],
                "N5": [0.60, 0.05, 0.06],
                "N6": [0.12, 0.04, 0.05],
                "N7": [0.35, 0.02, 0.03],
            },
            {
                "N1": "Доводка теплового режима",
                "N2": "Тестовый микроподъём 2 см",
                "N3": "Удержание фокуса на цели",
                "N4": "Переход к шагу 2 (захват)",
                "N5": "Контроль подъёма груза",
                "N6": "Вход в рабочий поток",
                "N7": "Подготовка замера массы",
            },
        ),
        (
            "t2",
            "Фаза 3: Отрыв от пола, вес раскрыт (0.52 кг), перенос груза к столику справа",
            {
                "N1": [98.0, 50.0, 99.0, 90.0, 4.0],
                "N2": [0.0, 102.0, 14.0, 0.52],    # Раскрытие null -> 0.52 кг
                "N3": [0.08, 0.05, 0.05],
                "N4": [0.90, 0.85, 0.92, 0.98],
                "N5": [0.20, 0.02, 0.03],
                "N6": [0.04, 0.02, 0.02],
                "N7": [0.08, 0.01, 0.01],
            },
            {
                "N1": "Фоновый гомеостаз",
                "N2": "Стабилизация хвата 14 Н",
                "N3": "Трекинг цели на столик",
                "N4": "Переход к шагу 3 (перенос)",
                "N5": "Сопровождение к Точке Б",
                "N6": "Фиксация опыта 'делать'",
                "N7": "Перевод матрицы в эконом-ритм",
            },
        ),
    ]

    print("=== СИМУЛЯЦИЯ МАТРИЦЫ КСМ 7x7 (49 ФУНКЦИЙ) ===")
    for t_id, desc, packet, hints in mission_ticks:
        res_map, zd_cnt, saved_pct, next_dt, probe_active = ksm.run_tick(t_id, packet, hints)
        probe_status = "АКТИВЕН (обнаружен маркер None)" if probe_active else "ЗАВЕРШЁН (параметры определены)"
        print(f"\n[{t_id}] {desc}")
        print(f"Контур эмпирической пробы (N7 -> N6 -> N5): {probe_status}")
        print(f"В автоматизме Zero-Delta: {zd_cnt}/7 уровней | Экономия вычислений: ~{saved_pct}% | След. такт Δt: {next_dt} мс")
        print("-" * 92)
        for code, r in res_map.items():
            print(f"{code} {r['name']:10} | {r['mode']:18} | {r['layers']:20} | АМК:{r['amk']:3}% | K={r['K']:<6} | Δθ={r['dTheta']:<7}")
