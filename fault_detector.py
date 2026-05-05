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
    промышленной частоты.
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
        self.timestamps_us = dat_data.get('header', {}).get('timestamps_us', [])
        self.num_samples = len(self.scaled_data)
        
        # Параметры детектирования
        self.fault_threshold_factor = 1.2  # Порог КЗ: 1.2 от установившегося значения
        self.steady_periods = 5  # Количество периодов для определения установившегося режима
        
    def _calculate_rms(self, values: List[float]) -> float:
        """
        Вычисление действующего значения (RMS) для списка значений.
        
        Args:
            values: Список значений тока
            
        Returns:
            Действующее значение (RMS)
        """
        if not values:
            return 0.0
        
        sum_squares = sum(v ** 2 for v in values)
        return math.sqrt(sum_squares / len(values))
    
    def _calculate_rms_window(self, channel_idx: int, start_sample: int, window_size: int) -> float:
        """
        Вычисление RMS в скользящем окне для конкретного канала.
        
        Args:
            channel_idx: Индекс канала
            start_sample: Начальный отсчет
            window_size: Размер окна в отсчетах
            
        Returns:
            RMS значение в окне
        """
        if start_sample < 0 or start_sample + window_size > self.num_samples:
            return 0.0
        
        values = []
        for i in range(start_sample, start_sample + window_size):
            if channel_idx < len(self.scaled_data[i]):
                values.append(self.scaled_data[i][channel_idx])
        
        return self._calculate_rms(values)
    
    def _find_steady_state_rms(self, channel_idx: int) -> Tuple[float, int]:
        """
        Поиск установившегося значения RMS для канала.
        Установившимся считается значение, которое сохраняется в течение 5 периодов.
        
        Args:
            channel_idx: Индекс канала
            
        Returns:
            Кортеж (steady_rms, end_of_steady_sample) - установившееся значение и 
            индекс последнего отсчета установившегося режима
        """
        # Требуем минимум 5 периодов стабильного режима
        steady_periods_needed = self.steady_periods
        window_size = self.period_samples
        
        if self.num_samples < window_size * (steady_periods_needed + 1):
            # Если данных недостаточно
            return 0.0, 0
        
        # Вычисляем RMS для каждого периода во всей осциллограмме
        rms_per_period = []
        for i in range(0, self.num_samples - window_size, window_size):
            values = []
            for j in range(i, i + window_size):
                if channel_idx < len(self.scaled_data[j]):
                    values.append(self.scaled_data[j][channel_idx])
            if len(values) == window_size:
                rms = self._calculate_rms(values)
                rms_per_period.append((i, rms))
        
        if len(rms_per_period) < steady_periods_needed:
            if rms_per_period:
                return rms_per_period[0][1], rms_per_period[0][0] + window_size
            return 0.0, 0
        
        # Ищем первую серию из 5+ периодов с одинаковым RMS (разница < 3%)
        tolerance = 0.03
        
        best_start = -1
        best_count = 0
        best_rms = 0.0
        current_start = 0
        current_count = 1
        
        for i in range(1, len(rms_per_period)):
            idx, rms = rms_per_period[i]
            prev_idx, prev_rms = rms_per_period[i-1]
            
            # Проверяем, отличается ли текущее RMS от предыдущего менее чем на 3%
            if abs(rms - prev_rms) / max(prev_rms, 0.001) < tolerance:
                current_count += 1
            else:
                # Началось новое значение - проверяем, была ли предыдущая серия достаточной
                if current_count >= steady_periods_needed and current_count > best_count:
                    best_start = current_start
                    best_count = current_count
                    best_rms = prev_rms
                current_start = i
                current_count = 1
        
        # Проверяем последнюю серию
        if current_count >= steady_periods_needed and current_count > best_count:
            best_start = current_start
            best_count = current_count
            best_rms = rms_per_period[-1][1]
        
        # Если не нашли 5 стабильных периодов, берем первые доступные после переходного процесса
        if best_start < 0:
            # Найдем участок где RMS перестает меняться
            for i in range(len(rms_per_period) - steady_periods_needed):
                segment = [rms_per_period[j][1] for j in range(i, i + steady_periods_needed)]
                avg_rms = sum(segment) / len(segment)
                if all(abs(r - avg_rms) / max(avg_rms, 0.001) < 0.05 for r in segment):
                    best_start = i
                    best_count = steady_periods_needed
                    best_rms = avg_rms
                    break
            
            if best_start < 0:
                # Все еще не нашли - берем последние доступные периоды как наиболее стабильные
                best_start = max(0, len(rms_per_period) - steady_periods_needed)
                best_count = min(steady_periods_needed, len(rms_per_period) - best_start)
                segment = [rms_per_period[j][1] for j in range(best_start, best_start + best_count)]
                best_rms = sum(segment) / len(segment)
        
        # Вычисляем среднее RMS за установившийся период
        steady_end_sample = rms_per_period[best_start][0] + best_count * window_size
        values = []
        for j in range(rms_per_period[best_start][0], steady_end_sample):
            if channel_idx < len(self.scaled_data[j]):
                values.append(self.scaled_data[j][channel_idx])
        steady_rms = self._calculate_rms(values) if values else best_rms
        
        return steady_rms, steady_end_sample
    
    def _detect_faults_for_channel(self, channel_idx: int) -> Dict[str, Any]:
        """
        Детектирование КЗ для одного канала.
        
        Args:
            channel_idx: Индекс канала
            
        Returns:
            Словарь с результатами детектирования для канала
        """
        # Находим установившееся значение
        steady_rms, steady_end = self._find_steady_state_rms(channel_idx)
        
        if steady_rms == 0:
            return {
                'fault_count': 0,
                'steady_rms': 0.0,
                'fault_rms': 0.0,
                'fault_starts': [],
                'fault_ends': []
            }
        
        fault_threshold = steady_rms * self.fault_threshold_factor
        
        # Скользящее окно для вычисления RMS (1 период)
        window_size = self.period_samples
        
        faults = []
        current_fault_start = None
        fault_rms_values = []
        
        # Проходим по всем отсчетам после установившегося режима
        step = max(1, window_size // 8)  # Шаг скольжения
        
        for i in range(0, self.num_samples - window_size, step):
            rms = self._calculate_rms_window(channel_idx, i, window_size)
            
            if rms > fault_threshold:
                fault_rms_values.append(rms)
                
                if current_fault_start is None:
                    # Начало КЗ
                    current_fault_start = i
            else:
                if current_fault_start is not None:
                    # Конец КЗ
                    faults.append({
                        'start_sample': current_fault_start,
                        'end_sample': i,
                        'start_time_us': self.timestamps_us[current_fault_start] if current_fault_start < len(self.timestamps_us) else 0,
                        'end_time_us': self.timestamps_us[i] if i < len(self.timestamps_us) else 0
                    })
                    current_fault_start = None
        
        # Если КЗ длится до конца осциллограммы
        if current_fault_start is not None:
            faults.append({
                'start_sample': current_fault_start,
                'end_sample': self.num_samples - 1,
                'start_time_us': self.timestamps_us[current_fault_start] if current_fault_start < len(self.timestamps_us) else 0,
                'end_time_us': self.timestamps_us[-1] if self.timestamps_us else 0
            })
        
        # Вычисляем среднее RMS во время КЗ
        fault_rms = self._calculate_rms(fault_rms_values) if fault_rms_values else 0.0
        
        fault_starts = [f['start_time_us'] for f in faults]
        fault_ends = [f['end_time_us'] for f in faults]
        
        return {
            'fault_count': len(faults),
            'steady_rms': steady_rms,
            'fault_rms': fault_rms,
            'fault_starts': fault_starts,
            'fault_ends': fault_ends,
            'faults_detail': faults
        }
    
    def detect(self) -> Dict[str, Any]:
        """
        Основной метод детектирования КЗ.
        
        Анализирует все указанные каналы и объединяет результаты.
        КЗ считается обнаруженным, если оно есть хотя бы в одном канале.
        Времена КЗ определяются по первому каналу, где обнаружено КЗ.
        
        Returns:
            Словарь с результатами:
            - fault_count: количество найденных КЗ
            - steady_rms: действующее значение тока в нормальном режиме (среднее по каналам)
            - fault_rms: действующее значение тока при КЗ (среднее по каналам)
            - fault_starts: времена возникновения КЗ (мкс)
            - fault_ends: времена устранения КЗ (мкс)
        """
        all_results = {}
        
        for ch_idx in self.channels:
            if ch_idx < len(self.cfg_data.get('channels', [])):
                result = self._detect_faults_for_channel(ch_idx)
                all_results[ch_idx] = result
        
        if not all_results:
            return {
                'fault_count': 0,
                'steady_rms': 0.0,
                'fault_rms': 0.0,
                'fault_starts': [],
                'fault_ends': []
            }
        
        # Объединяем результаты по всем каналам
        # Количество КЗ - максимум по каналам
        max_fault_count = max(r['fault_count'] for r in all_results.values())
        
        # Среднее steady_rms по каналам
        steady_rms_values = [r['steady_rms'] for r in all_results.values() if r['steady_rms'] > 0]
        avg_steady_rms = sum(steady_rms_values) / len(steady_rms_values) if steady_rms_values else 0.0
        
        # Среднее fault_rms по каналам (только где были КЗ)
        fault_rms_values = [r['fault_rms'] for r in all_results.values() if r['fault_rms'] > 0]
        avg_fault_rms = sum(fault_rms_values) / len(fault_rms_values) if fault_rms_values else 0.0
        
        # Для времен КЗ берем канал с наибольшим количеством КЗ или первый с КЗ
        reference_channel = None
        for ch_idx, result in all_results.items():
            if result['fault_count'] == max_fault_count and max_fault_count > 0:
                reference_channel = ch_idx
                break
        
        if reference_channel is None:
            # Нет КЗ ни в одном канале
            return {
                'fault_count': 0,
                'steady_rms': avg_steady_rms,
                'fault_rms': 0.0,
                'fault_starts': [],
                'fault_ends': []
            }
        
        ref_result = all_results[reference_channel]
        
        return {
            'fault_count': max_fault_count,
            'steady_rms': avg_steady_rms,
            'fault_rms': avg_fault_rms,
            'fault_starts': ref_result['fault_starts'],
            'fault_ends': ref_result['fault_ends']
        }


def test_fault_detector():
    """Тестирование FaultDetector на тестовых осциллограммах."""
    from comtrade_reader import ComtradeReader
    
    print("=" * 60)
    print("Тестирование FaultDetector")
    print("=" * 60)
    
    # TestSignals1: Трехфазное КЗ в 1000000 мкс, длится до конца
    print("\n--- TestSignals1 ---")
    reader1 = ComtradeReader('/workspace/oscillograms_9/TestSignals1.cfg')
    cfg1 = reader1.read_cfg
    dat1 = reader1.read_dat()
    
    detector1 = FaultDetector(cfg1, dat1, channels=[0, 1, 2])  # Первые три канала - токовые
    result1 = detector1.detect()
    
    print(f"Количество КЗ: {result1['fault_count']}")
    print(f"Steady RMS: {result1['steady_rms']:.3f} кА")
    print(f"Fault RMS: {result1['fault_rms']:.3f} кА")
    print(f"Времена начала КЗ: {result1['fault_starts']} мкс")
    print(f"Времена конца КЗ: {result1['fault_ends']} мкс")
    print(f"Ожидалось: КЗ в 1000000 мкс, длится до конца, steady=0.598 кА, fault=2.405 кА")
    
    # TestSignals2: КЗ не возникает
    print("\n--- TestSignals2 ---")
    reader2 = ComtradeReader('/workspace/oscillograms_9/TestSignals2.cfg')
    cfg2 = reader2.read_cfg
    dat2 = reader2.read_dat()
    
    detector2 = FaultDetector(cfg2, dat2, channels=[0, 1, 2])
    result2 = detector2.detect()
    
    print(f"Количество КЗ: {result2['fault_count']}")
    print(f"Steady RMS: {result2['steady_rms']:.3f} кА")
    print(f"Fault RMS: {result2['fault_rms']:.3f} кА")
    print(f"Времена начала КЗ: {result2['fault_starts']} мкс")
    print(f"Времена конца КЗ: {result2['fault_ends']} мкс")
    print(f"Ожидалось: КЗ нет, steady=0.598 кА")
    
    # TestSignals3: КЗ только в фазе А
    print("\n--- TestSignals3 ---")
    reader3 = ComtradeReader('/workspace/oscillograms_9/TestSignals3.cfg')
    cfg3 = reader3.read_cfg
    dat3 = reader3.read_dat()
    
    detector3 = FaultDetector(cfg3, dat3, channels=[0, 1, 2])
    result3 = detector3.detect()
    
    print(f"Количество КЗ: {result3['fault_count']}")
    print(f"Steady RMS: {result3['steady_rms']:.3f} А")
    print(f"Fault RMS: {result3['fault_rms']:.3f} А")
    print(f"Времена начала КЗ: {result3['fault_starts']} мкс")
    print(f"Времена конца КЗ: {result3['fault_ends']} мкс")
    print(f"Ожидалось: КЗ в фазе А")
    
    # TestSignals5: КЗ в 500000 мкс, устраняется в 644500 мкс, затем снова
    print("\n--- TestSignals5 ---")
    reader5 = ComtradeReader('/workspace/oscillograms_9/TestSignals5.cfg')
    cfg5 = reader5.read_cfg
    dat5 = reader5.read_dat()
    
    detector5 = FaultDetector(cfg5, dat5, channels=[0, 1, 2])  # Первые три канала
    result5 = detector5.detect()
    
    print(f"Количество КЗ: {result5['fault_count']}")
    print(f"Steady RMS: {result5['steady_rms']:.3f} А")
    print(f"Fault RMS: {result5['fault_rms']:.3f} А")
    print(f"Времена начала КЗ: {result5['fault_starts']} мкс")
    print(f"Времена конца КЗ: {result5['fault_ends']} мкс")
    print(f"Ожидалось: КЗ в 500000 мкс, конец в 644500 мкс, затем снова")
    
    print("\n" + "=" * 60)
    print("Тестирование завершено")
    print("=" * 60)


if __name__ == '__main__':
    test_fault_detector()
