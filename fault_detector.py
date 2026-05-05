"""
Fault Detector Module
Класс для обнаружения коротких замыканий в осциллограммах токов.
"""

from typing import Dict, List, Any, Optional, Tuple
import math


class FaultDetector:
    """
    Класс для поиска времени начала и конца короткого замыкания в осциллограмме.

    Принимает cfg_data и dat_data из ComtradeReader, а также массив номеров каналов,
    в которых нужно искать КЗ.

    Определяет время возникновения КЗ как момент, когда действующее значение тока
    превысит 1.2 от первого установившегося значения.
    Установившимся считается действующее значение, которое повторяется больше 5 периодов
    промышленной частоты (проверка на стабильность: отклонение <= 5%).
    """

    def __init__(self, cfg_data: Dict[str, Any], dat_data: Dict[str, Any], channels: List[int]):
        """
        Инициализация детектора КЗ.

        Args:
            cfg_data: Словарь с данными из .cfg файла (частота, sample_rate и т.д.)
            dat_data: Словарь с данными из .dat файла (scaled_data, timestamps_us и т.д.)
            channels: Список номеров каналов (0-based индексы), в которых нужно искать КЗ
        """
        self.cfg_data = cfg_data
        self.dat_data = dat_data
        self.channels = channels

        # Получаем параметры из cfg_data
        self.frequency = cfg_data.get('frequency', 50.0)  # Промышленная частота, Гц
        self.sample_rate = cfg_data.get('sample_rate', 4000)  # Частота дискретизации, Гц
        self.period_samples = int(self.sample_rate / self.frequency)  # Количество отсчетов на период

        # Получаем данные из dat_data
        self.scaled_data = dat_data.get('scaled_data', [])
        # Обработка случаев, когда timestamps может быть вложен или отсутствовать
        header = dat_data.get('header', {})
        self.timestamps_us = header.get('timestamps_us', [])

        # Если timestamps пустой, генерируем его на основе sample_rate
        if not self.timestamps_us and self.scaled_data:
            step_us = 1e6 / self.sample_rate
            self.timestamps_us = [int(i * step_us) for i in range(len(self.scaled_data))]

        self.num_samples = len(self.scaled_data)

        # Параметры детектирования
        self.fault_threshold_factor = 1.2  # Порог КЗ: 1.2 от установившегося значения
        self.steady_periods_count = 5      # Количество периодов для окна стабильности
        self.stability_tolerance = 0.05    # Допустимое отклонение (5%)

    def _calculate_rms(self, values: List[float]) -> float:
        """Вычисление действующего значения (RMS) для списка значений."""
        if not values:
            return 0.0
        sum_squares = sum(v ** 2 for v in values)
        return math.sqrt(sum_squares / len(values))

    def _get_channel_slice(self, channel_idx: int, start: int, end: int) -> List[float]:
        """Безопасное получение среза данных канала."""
        end = min(end, self.num_samples)
        if start >= end:
            return []
        return [self.scaled_data[i][channel_idx] for i in range(start, end)]

    def _find_steady_state_rms(self, channel_idx: int) -> Tuple[float, int]:
        """
        Поиск установившегося значения RMS для конкретного канала.

        Алгоритм:
        1. Проходим по осциллограмме окнами размером в 5 периодов.
        2. Внутри окна проверяем, что RMS каждого отдельного периода отличается
           от среднего по окну не более чем на 5%.
        3. Первое окно, удовлетворяющее условию, считается установившимся режимом.

        Returns:
            (steady_rms_value, index_end_of_steady_state)
        """
        window_size = self.period_samples * self.steady_periods_count

        if self.num_samples < window_size:
            # Если данных мало, считаем установившимся всё, что есть
            values = self._get_channel_slice(channel_idx, 0, self.num_samples)
            return self._calculate_rms(values), self.num_samples

        # Шаг проверки - один период
        step = self.period_samples

        for i in range(0, self.num_samples - window_size + 1, step):
            # Вычисляем RMS для каждого из 5 периодов в текущем окне
            period_rms_values = []
            valid_window = True

            for p in range(self.steady_periods_count):
                p_start = i + p * self.period_samples
                p_end = p_start + self.period_samples
                vals = self._get_channel_slice(channel_idx, p_start, p_end)
                if not vals:
                    valid_window = False
                    break
                period_rms_values.append(self._calculate_rms(vals))

            if not valid_window or not period_rms_values:
                continue

            # Вычисляем среднее значение RMS в этом окне
            avg_rms = sum(period_rms_values) / len(period_rms_values)

            if avg_rms == 0:
                continue

            # Проверяем стабильность: каждый период должен отличаться от среднего не более чем на 5%
            is_stable = True
            for rms_val in period_rms_values:
                if abs(rms_val - avg_rms) / avg_rms > self.stability_tolerance:
                    is_stable = False
                    break

            if is_stable:
                # Найдено установившееся состояние
                return avg_rms, i + window_size

        # Если стабильный участок не найден, возвращаем RMS первых 5 периодов как базовое значение
        values = self._get_channel_slice(channel_idx, 0, window_size)
        return self._calculate_rms(values), window_size

    def _detect_faults_in_channel(self, channel_idx: int, steady_rms: float) -> List[Tuple[int, int]]:
        """
        Обнаружение КЗ в одном канале.
        Сканирует всю осциллограмму, вычисляя RMS по периодам.
        Игнорирует неполные периоды в конце осциллограммы.
        """
        if steady_rms == 0:
            return []

        threshold = steady_rms * self.fault_threshold_factor
        faults = []
        in_fault = False
        fault_start_sample = None

        # Проходим по периодам, но останавливаемся заранее, чтобы избежать неполных периодов
        # Требуем минимум half_period_samples для корректного вычисления RMS
        half_period_samples = self.period_samples // 2
        max_i = self.num_samples - half_period_samples
        
        i = 0
        while i < max_i:
            # Вычисляем RMS для текущего периода
            vals = self._get_channel_slice(channel_idx, i, i + self.period_samples)
            
            # Если период неполный (меньше половины), пропускаем его
            if len(vals) < half_period_samples:
                i += self.period_samples
                continue
                
            if not vals:
                i += self.period_samples
                continue

            period_rms = self._calculate_rms(vals)

            if not in_fault and period_rms >= threshold:
                # Начало КЗ
                fault_start_sample = i
                in_fault = True
            elif in_fault and period_rms < threshold:
                # Конец КЗ
                fault_end_sample = i
                # Конвертируем индексы в время
                start_time = self.timestamps_us[fault_start_sample] if fault_start_sample < len(self.timestamps_us) else 0
                end_time = self.timestamps_us[fault_end_sample] if fault_end_sample < len(self.timestamps_us) else 0
                faults.append((start_time, end_time))
                in_fault = False
                fault_start_sample = None

            i += self.period_samples

        # Если КЗ не закончилось до конца данных
        if in_fault and fault_start_sample is not None:
            start_time = self.timestamps_us[fault_start_sample] if fault_start_sample < len(self.timestamps_us) else 0
            end_time = self.timestamps_us[-1] if self.timestamps_us else 0
            faults.append((start_time, end_time))

        return faults

    def detect(self) -> Dict[str, Any]:
        """
        Основной метод обнаружения всех КЗ в указанных каналах.
        """
        if not self.channels or not self.scaled_data:
            return {
                'count': 0,
                'normal_current_rms': 0.0,
                'fault_current_rms': 0.0,
                'fault_times': []
            }

        # 1. Находим установившееся значение для каждого канала и берем среднее/первое
        # Для многоканальной системы обычно нормальный режим одинаков, но может отличаться немного.
        # Возьмем среднее установившееся значение по всем каналам для порога,
        # либо будем искать КЗ независимо в каждом. По ТЗ: "действующее значение... которое повторяется".
        # Будем считать общий базовый ток как среднее из найденных установившихся токов каналов.

        steady_rms_values = []
        channel_steady_map = {}

        for ch in self.channels:
            rms_val, _ = self._find_steady_state_rms(ch)
            steady_rms_values.append(rms_val)
            channel_steady_map[ch] = rms_val

        global_steady_rms = sum(steady_rms_values) / len(steady_rms_values) if steady_rms_values else 0.0

        all_faults = []
        fault_samples_data = [] # Для подсчета RMS при КЗ

        # 2. Детектирование КЗ в каждом канале
        for ch in self.channels:
            # Используем глобальное установившееся значение для порога
            threshold = global_steady_rms * self.fault_threshold_factor

            channel_faults = self._detect_faults_in_channel(ch, global_steady_rms)

            for start_time, end_time in channel_faults:
                all_faults.append({
                    'channel': ch,
                    'start_time_us': start_time,
                    'end_time_us': end_time
                })

                # Сбор данных для расчета тока КЗ
                try:
                    start_idx = self.timestamps_us.index(start_time)
                    # Ищем индекс конца (может быть неточным из-за дискретизации, берем ближайший)
                    end_idx = start_idx
                    for k in range(start_idx, len(self.timestamps_us)):
                        if self.timestamps_us[k] >= end_time:
                            end_idx = k
                            break

                    for i in range(start_idx, end_idx + 1):
                        fault_samples_data.append(self.scaled_data[i][ch])
                except ValueError:
                    pass

        # 3. Объединение одновременных КЗ в разных фазах в одно событие
        # Сортируем по времени начала
        all_faults.sort(key=lambda x: x['start_time_us'])

        merged_faults = []
        if all_faults:
            current_group = [all_faults[0]]

            for i in range(1, len(all_faults)):
                prev = current_group[-1]
                curr = all_faults[i]

                # Если начало текущего КЗ близко к началу предыдущего (в пределах 1 периода)
                # и они пересекаются по времени
                time_diff = abs(curr['start_time_us'] - prev['start_time_us'])
                period_us = 1e6 / self.frequency

                if time_diff <= period_us:
                    # Расширяем группу, обновляя конец времени до самого позднего
                    current_group.append(curr)
                else:
                    # Формируем событие из группы
                    min_start = min(f['start_time_us'] for f in current_group)
                    max_end = max(f['end_time_us'] for f in current_group)
                    channels_involved = [f['channel'] for f in current_group]

                    merged_faults.append({
                        'start_time_us': min_start,
                        'end_time_us': max_end,
                        'channels': channels_involved
                    })
                    current_group = [curr]

            # Добавляем последнюю группу
            if current_group:
                min_start = min(f['start_time_us'] for f in current_group)
                max_end = max(f['end_time_us'] for f in current_group)
                channels_involved = [f['channel'] for f in current_group]
                merged_faults.append({
                    'start_time_us': min_start,
                    'end_time_us': max_end,
                    'channels': channels_involved
                })

        # 4. Расчет тока КЗ
        fault_current_rms = 0.0
        if fault_samples_data:
            sum_sq = sum(v**2 for v in fault_samples_data)
            fault_current_rms = math.sqrt(sum_sq / len(fault_samples_data))

        return {
            'count': len(merged_faults),
            'normal_current_rms': round(global_steady_rms, 3),
            'fault_current_rms': round(fault_current_rms, 3),
            'fault_times': merged_faults
        }

'''
def test_fault_detector():
    """Тестирование FaultDetector на тестовых осциллограммах."""
    from comtrade_reader import ComtradeReader

    print("=" * 60)
    print("Тестирование FaultDetector")
    print("=" * 60)

    # TestSignals1: Трехфазное КЗ в 1000000 мкс, длится до конца
    print("\n--- TestSignals1 ---")
    reader1 = ComtradeReader('oscillograms_9/TestSignals1.cfg')
    cfg1 = reader1.read_cfg
    dat1 = reader1.read_dat()

    detector1 = FaultDetector(cfg1, dat1, channels=[0, 1, 2])  # Первые три канала - токовые
    result1 = detector1.detect()

    print(f"Количество КЗ: {result1['count']}")
    print(f"Normal RMS: {result1['normal_current_rms']:.3f} кА")
    print(f"Fault RMS: {result1['fault_current_rms']:.3f} кА")
    if result1['fault_times']:
        for ft in result1['fault_times']:
            print(f"  Каналы {ft['channels']}: начало={ft['start_time_us']} мкс, конец={ft['end_time_us']} мкс")
    else:
        print("Времена начала КЗ: [] мкс")
        print("Времена конца КЗ: [] мкс")
    print("Ожидалось: КЗ в 1000000 мкс, длится до конца, steady≈0.598 кА, fault≈2.405 кА")

    # TestSignals2: КЗ не возникает
    print("\n--- TestSignals2 ---")
    reader2 = ComtradeReader('oscillograms_9/TestSignals2.cfg')
    cfg2 = reader2.read_cfg
    dat2 = reader2.read_dat()

    detector2 = FaultDetector(cfg2, dat2, channels=[0, 1, 2])
    result2 = detector2.detect()

    print(f"Количество КЗ: {result2['count']}")
    print(f"Normal RMS: {result2['normal_current_rms']:.3f} кА")
    print(f"Fault RMS: {result2['fault_current_rms']:.3f} кА")
    if result2['fault_times']:
        for ft in result2['fault_times']:
            print(f"  Каналы {ft['channels']}: начало={ft['start_time_us']} мкс, конец={ft['end_time_us']} мкс")
    print("Ожидалось: КЗ нет, steady≈0.598 кА")

    # TestSignals3: КЗ только в фазе А
    print("\n--- TestSignals3 ---")
    reader3 = ComtradeReader('oscillograms_9/TestSignals3.cfg')
    cfg3 = reader3.read_cfg
    dat3 = reader3.read_dat()

    detector3 = FaultDetector(cfg3, dat3, channels=[0, 1, 2])
    result3 = detector3.detect()

    print(f"Количество КЗ: {result3['count']}")
    print(f"Normal RMS: {result3['normal_current_rms']:.3f} А")
    print(f"Fault RMS: {result3['fault_current_rms']:.3f} А")
    if result3['fault_times']:
        for ft in result3['fault_times']:
            print(f"  Каналы {ft['channels']}: начало={ft['start_time_us']} мкс, конец={ft['end_time_us']} мкс")
    print("Ожидалось: КЗ в фазе А")

    # TestSignals4: Двухстороннее питание с КЗ
    print("\n--- TestSignals4 ---")
    reader4 = ComtradeReader('oscillograms_9/TestSignals4.cfg')
    cfg4 = reader4.read_cfg
    dat4 = reader4.read_dat()

    # Каналы 0-2: токи IRMXUADVANCED1, каналы 6-8: токи IRMXUADVANCED2
    detector4 = FaultDetector(cfg4, dat4, channels=[0, 1, 2]) #6, 7, 8])
    result4 = detector4.detect()

    print(f"Количество КЗ: {result4['count']}")
    print(f"Normal RMS: {result4['normal_current_rms']:.3f} А")
    print(f"Fault RMS: {result4['fault_current_rms']:.3f} А")
    if result4['fault_times']:
        for ft in result4['fault_times']:
            print(f"  Каналы {ft['channels']}: начало={ft['start_time_us']} мкс, конец={ft['end_time_us']} мкс")
    else:
        print("КЗ не обнаружено")
    print("Ожидалось: КЗ начинается ~500000 мкс, длится до конца")

    # TestSignals5: КЗ в 500000 мкс, устраняется в 644500 мкс, затем снова
    print("\n--- TestSignals5 ---")
    reader5 = ComtradeReader('oscillograms_9/TestSignals5.cfg')
    cfg5 = reader5.read_cfg
    dat5 = reader5.read_dat()

    detector5 = FaultDetector(cfg5, dat5, channels=[0, 1, 2])  # Первые три канала
    result5 = detector5.detect()

    print(f"Количество КЗ: {result5['count']}")
    print(f"Normal RMS: {result5['normal_current_rms']:.3f} А")
    print(f"Fault RMS: {result5['fault_current_rms']:.3f} А")
    if result5['fault_times']:
        for ft in result5['fault_times']:
            print(f"  Каналы {ft['channels']}: начало={ft['start_time_us']} мкс, конец={ft['end_time_us']} мкс")
    print("Ожидалось: КЗ в 500000 мкс, конец в 644500 мкс, затем снова")

    print("\n" + "=" * 60)
    print("Тестирование завершено")
    print("=" * 60)


if __name__ == '__main__':
    test_fault_detector()
'''