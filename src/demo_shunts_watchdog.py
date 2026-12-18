import math
from collections import deque


class KSMHubNetwork:
    """Модель коннектома КСМ с 8 опорными хабами, шунтами и контуром Watchdog."""

    HUB_DEFINITIONS = {
        "1.1": "Источник (N1, вегетативный коллектор)",
        "1.7": "Биоритм (N1, синхронизатор ритма)",
        "2.4": "Баланс (N2, кинематический стабилизатор)",
        "3.5": "Форма (N3, перцептивный координатор)",
        "3.7": "Вектор (N3, синхронизатор внимания)",
        "4.2": "Закон (N4, хранитель правил и грамматики)",
        "5.5": "Навык (N5, эфферентный исполнитель)",
        "5.7": "Решение (N5, целевой арбитр Точки Б)",
    }

    def __init__(self):
        self.levels = {
            "N1": {"name": "Энергия",   "etalon": 100.0, "tol": 10.0, "mode": "FULL_CASCADE", "amk": 0.0, "latch": "Базовый гомеостаз"},
            "N2": {"name": "Тело",      "etalon": 0.0,   "tol": 5.0,  "mode": "FULL_CASCADE", "amk": 0.0, "latch": "Постуральный покой"},
            "N3": {"name": "Образы",    "etalon": 0.0,   "tol": 0.2,  "mode": "FULL_CASCADE", "amk": 0.0, "latch": "Фокус на цели"},
            "N4": {"name": "Коды",      "etalon": 1.0,   "tol": 0.2,  "mode": "FULL_CASCADE", "amk": 0.0, "latch": "Правило пути"},
            "N5": {"name": "Стратегии", "etalon": 0.0,   "tol": 0.15, "mode": "FULL_CASCADE", "amk": 0.0, "latch": "Движение к Точке Б"},
            "N6": {"name": "Самость",   "etalon": 0.0,   "tol": 0.15, "mode": "FULL_CASCADE", "amk": 0.0, "latch": "Рабочий поток"},
            "N7": {"name": "Путь",      "etalon": 0.0,   "tol": 0.15, "mode": "FULL_CASCADE", "amk": 0.0, "latch": "Сопровождение цикла"},
        }
        self.shunt_bus = {}  # Буфер межуровневых шунтов с задержкой в 1 такт
        self.delta_t_ms = 130

    def step_tick(self, tick_name, readings):
        active_shunts = []
        watchdog_triggered = False
        zero_delta_levels = 0
        report = []

        # 1. Приём контекста из шунтов предыдущего такта (кроме стартового такта t0)
        if tick_name != "t0" and self.shunt_bus:
            for hub_id, payload in self.shunt_bus.items():
                active_shunts.append(f"Хаб {hub_id}: {payload}")

        next_shunt_bus = {}

        # 2. Сквозной проход по вертикали N1 -> N7
        for code in ["N1", "N2", "N3", "N4", "N5", "N6", "N7"]:
            node = self.levels[code]
            val = readings[code]

            if val is None:
                mismatch = 0.0
                null_flag = True
            else:
                mismatch = node["etalon"] - val
                null_flag = False

            scale = max(abs(node["etalon"]), 10.0 if code == "N2" else 1.0)
            rel_error = abs(mismatch) / scale

            # Проверка аварийного порога Watchdog (> 50% отклонения)
            if not null_flag and rel_error > 0.50 and abs(mismatch) > node["tol"] * 3.0:
                node["mode"] = "WATCHDOG_INTERRUPT"
                node["amk"] = 0.0  # Сброс проводимости автоматизма
                watchdog_triggered = True
                layers = "SURVIVAL (.1 -> .5)"
            elif not null_flag and abs(mismatch) <= node["tol"] and node["amk"] >= 1.0:
                node["mode"] = "ZERO_DELTA"
                zero_delta_levels += 1
                layers = "BYPASS .3/.4 (LATCH)"
            else:
                node["mode"] = "FULL_CASCADE"
                node["amk"] = min(1.0, node["amk"] + 0.5)
                layers = "ALL (.1 -> .7)"

            # Формирование исходящих пакетов для 8 хабов на следующий такт
            if code == "N1":
                next_shunt_bus["1.1"] = f"Энергия={val if val is not None else 'None'}"
                next_shunt_bus["1.7"] = f"Режим={node['mode']}"
            elif code == "N2":
                next_shunt_bus["2.4"] = f"Крен/Удар={val if val is not None else 'None'}"
            elif code == "N3":
                next_shunt_bus["3.5"] = f"Объект={val if val is not None else 'None'}"
                next_shunt_bus["3.7"] = f"Слежение={layers}"
            elif code == "N4":
                next_shunt_bus["4.2"] = f"Норма={'OK' if node['mode'] != 'WATCHDOG_INTERRUPT' else 'НАРУШЕНИЕ'}"
            elif code == "N5":
                next_shunt_bus["5.5"] = f"Привод={'СТОП' if watchdog_triggered else 'ХОД'}"
                next_shunt_bus["5.7"] = f"Курс={'СБРОС' if watchdog_triggered else 'УДЕРЖАНИЕ'}"

            report.append({
                "code": code,
                "name": node["name"],
                "val": "None" if val is None else val,
                "mode": node["mode"],
                "layers": layers,
                "amk": int(node["amk"] * 100),
            })

        self.shunt_bus = next_shunt_bus

        # 3. Адаптивный генератор ритма 7.7 Время
        if watchdog_triggered:
            self.delta_t_ms = 100  # Экстренное сжатие такта при аварии
        elif zero_delta_levels >= 5:
            self.delta_t_ms = 280  # Экономный ритм автоматизма
        else:
            self.delta_t_ms = 130  # Штатный контроль перехода

        return report, active_shunts, watchdog_triggered, zero_delta_levels, self.delta_t_ms


if __name__ == "__main__":
    net = KSMHubNetwork()

    scenario = [
        (
            "t0",
            "Такт 1: Штатный старт движения (шунты разомкнуты, первичная калибровка)",
            {"N1": 96.0, "N2": 1.0, "N3": 0.10, "N4": 0.95, "N5": 0.05, "N6": 0.05, "N7": 0.05},
        ),
        (
            "t1",
            "Такт 2: Освоенный участок (шунты хабов замкнуты, переход матрицы в автоматизм Zero-Delta)",
            {"N1": 98.0, "N2": 0.5, "N3": 0.05, "N4": 0.98, "N5": 0.02, "N6": 0.02, "N7": 0.02},
        ),
        (
            "t2",
            "Такт 3: АВАРИЯ — резкий удар и срыв опоры на уровне N2 (отклонение > 50%, сработка Watchdog)",
            {"N1": 94.0, "N2": 45.0, "N3": 0.08, "N4": 0.95, "N5": 0.04, "N6": 0.03, "N7": 0.04},
        ),
    ]

    print("=== СИМУЛЯЦИЯ ШУНТОВ 8 ХАБОВ И КОНТУРА ЭКСТРЕННОГО ПРЕРЫВАНИЯ WATCHDOG ===")
    for tick_id, title, data in scenario:
        rep, shunts, alert, zd_cnt, dt = net.step_tick(tick_id, data)
        print(f"\n[{tick_id}] {title}")
        print(f"Статус безопасности: {'АВАРИЙНОЕ ПРЕРЫВАНИЕ WATCHDOG!' if alert else 'ШТАТНЫЙ РЕЖИМ'} | В автоматизме: {zd_cnt}/7 | След. такт Δt: {dt} мс")
        if shunts:
            print("Активные межуровневые шунты (задержка 1 такт): " + " | ".join(shunts[:4]))
        else:
            print("Активные межуровневые шунты: разомкнуты (стартовая инициализация)")
        print("-" * 88)
        for row in rep:
            print(f"{row['code']} {row['name']:10} | Вход:{str(row['val']):<6} | {row['mode']:18} | {row['layers']:20} | АМК:{row['amk']:3}%")
