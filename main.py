"""
Лабораторная работа 4: Чтение COMTRADE файлов и анализ с фильтром Фурье

Классы импортируются из пакета comtrade:
1. ComtradeReader - считывание данных из файлов COMTRADE (.cfg и .dat)
2. FourierFilter - фильтр Фурье для выделения основной гармоники
3. FaultDetector - определение времени начала и окончания КЗ
4. OscilloscopeViewer - отображение осциллограмм

Примечание: .cfg файл не записывается в базу данных, а просто считывается и используется в программе.
"""

import argparse
from typing import Dict, List

from comtrade import ComtradeReader, FourierFilter, FaultDetector, OscilloscopeViewer


def process_comtrade_file(filepath: str):
    """
    Обработка COMTRADE файла: чтение данных
    
    Args:
        filepath: путь к файлу .cfg или .dat
        
    Returns:
        reader: объект ComtradeReader с загруженными данными
    """
    print(f"\n{'='*60}")
    print(f"Обработка файла: {filepath}")
    print('='*60)
    
    # Чтение файла
    reader = ComtradeReader(filepath)
    cfg_data = reader.read_cfg()
    samples = reader.read_dat()
    
    print(f"Версия: {cfg_data['version']}")
    print(f"Каналы: {cfg_data['analog_channels']} аналоговых, {cfg_data['digital_channels']} дискретных")
    print(f"Частота: {cfg_data['frequency']} Гц")
    print(f"Выборок: {cfg_data['num_samples']}")
    
    # Используем фактические имена каналов из данных
    channel_names = reader.get_actual_channel_names()
    print(f"Имена каналов: {channel_names}")
    
    return reader


def analyze_file(filepath: str):
    """
    Полный анализ файла: чтение, фильтр Фурье, обнаружение КЗ
    
    Args:
        filepath: путь к файлу .cfg или .dat
    """
    # Обработка файла
    reader = process_comtrade_file(filepath)
    
    # Инициализация фильтра Фурье
    # Частота дискретизации рассчитывается из времени между выборками
    # В COMTRADE время указывается в микросекундах, шаг = time_multiplier мкс
    sampling_rate = 1e6 / reader.cfg_data['time_multiplier']  # Гц (1e6 мкс / шаг в мкс)
    frequency = reader.cfg_data['frequency']
    fourier_filter = FourierFilter(frequency=frequency, sampling_rate=sampling_rate)
    
    print(f"\nФильтр Фурье:")
    print(f"  Частота сети: {frequency} Гц")
    print(f"  Частота дискретизации: {sampling_rate} Гц")
    print(f"  Выборок за период: {fourier_filter.period_samples}")
    
    # Определение наличия напряжений
    channel_names = reader.get_channel_names()
    has_voltage = any('Up' in name or 'Vol' in name or 'Uph' in name for name in channel_names)
    current_channel_idx = 0  # Первый канал обычно ток
    
    # Поиск канала напряжения если есть
    voltage_channel_idx = None
    if has_voltage:
        for i, name in enumerate(channel_names):
            if 'Up' in name or 'Vol' in name or 'Uph' in name:
                voltage_channel_idx = i
                break
    
    # Детектор КЗ
    detector = FaultDetector(reader, fourier_filter)
    
    # Расчет уставки
    if has_voltage and voltage_channel_idx is not None:
        settings = detector.calculate_settings(current_channel_idx, voltage_channel_idx, k_factor=0.9)
        print(f"\nРасчет уставки по сопротивлению:")
        print(f"  Уставка (Z): {settings:.4f} Ом")
    else:
        settings = detector.calculate_settings(current_channel_idx, k_factor=1.2)
        print(f"\nРасчет уставки по току:")
        print(f"  Уставка (I): {settings:.4f} {reader.analog_channels[current_channel_idx]['unit']}")
    
    # Обнаружение КЗ
    fault_start, fault_end = detector.detect_fault(current_channel_idx, voltage_channel_idx)
    
    print(f"\nРезультаты обнаружения КЗ:")
    print(f"  Время начала КЗ: {fault_start:.6f} с")
    print(f"  Время окончания КЗ: {fault_end:.6f} с")
    print(f"  Длительность КЗ: {fault_end - fault_start:.6f} с")
    
    # Отображение осциллограммы
    viewer = OscilloscopeViewer(reader)
    
    # Отображение первого канала (ток)
    print(f"\nПостроение осциллограммы для канала: {channel_names[0]}")
    viewer.plot_oscillogram(
        channel_names[0],
        channel_idx=0,
        fault_start=fault_start,
        fault_end=fault_end,
        settings=settings
    )
    
    return {
        'fault_start': fault_start,
        'fault_end': fault_end,
        'settings': settings
    }


def main():
    """Основная функция программы"""
    parser = argparse.ArgumentParser(
        description='Анализ COMTRADE файлов: чтение, фильтр Фурье, обнаружение КЗ'
    )
    parser.add_argument('filepath', nargs='?', help='Путь к файлу .cfg или .dat')
    parser.add_argument('--all', action='store_true', help='Обработать все файлы в папке oscillograms_9')
    parser.add_argument('--start-time', type=float, help='Время начала периода отображения (с)')
    parser.add_argument('--end-time', type=float, help='Время окончания периода отображения (с)')
    parser.add_argument('--channel', type=str, help='Имя канала для отображения')
    parser.add_argument('--experiment', type=int, default=1, help='Номер эксперимента')
    
    args = parser.parse_args()
    
    if args.all:
        # Обработка всех файлов в папке
        import os
        folder = 'oscillograms_9'
        files = [f for f in os.listdir(folder) if f.endswith('.cfg')]
        
        results = {}
        for filename in sorted(files):
            filepath = os.path.join(folder, filename)
            result = analyze_file(filepath)
            results[filename] = result
        
        print("\n" + "="*60)
        print("СВОДНАЯ ТАБЛИЦА РЕЗУЛЬТАТОВ")
        print("="*60)
        print(f"{'Файл':<25} {'Начало КЗ (с)':<15} {'Конец КЗ (с)':<15} {'Уставка':<15}")
        print("-"*70)
        for filename, result in results.items():
            print(f"{filename:<25} {result['fault_start']:<15.6f} {result['fault_end']:<15.6f} {result['settings']:<15.4f}")
        
    elif args.filepath:
        # Обработка одного файла
        result = analyze_file(args.filepath)
        
    else:
        # По умолчанию обработать все файлы
        import os
        folder = 'oscillograms_9'
        if os.path.exists(folder):
            files = [f for f in os.listdir(folder) if f.endswith('.cfg')]
            if files:
                print(f"Найдено файлов: {len(files)}")
                for filename in sorted(files):
                    filepath = os.path.join(folder, filename)
                    analyze_file(filepath)
        else:
            parser.print_help()


if __name__ == '__main__':
    main()
