"""
Oscillogram Plotter Module
Класс для отрисовки осциллограмм с помощью matplotlib.
"""

import os
from typing import Dict, List, Any, Optional
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timedelta


class OscillogramPloter:
    """
    Класс для отрисовки осциллограмм.
    
    На вход получает cfg_data, dat_data и fault_data (результат работы FaultDetector).
    Отрисовывает каждый канал на отдельных осях.
    """
    
    def __init__(self, cfg_data: Dict[str, Any], dat_data: Dict[str, Any], 
                 fault_data: Optional[Dict[str, Any]] = None):
        """
        Инициализация плоттера осциллограмм.
        
        Args:
            cfg_data: Словарь с данными из .cfg файла (channels, sample_rate и т.д.)
            dat_data: Словарь с данными из .dat файла (scaled_data, header и т.д.)
            fault_data: Словарь result из модуля FaultDetector (опционально)
        """
        self.cfg_data = cfg_data
        self.dat_data = dat_data
        self.fault_data = fault_data
        
        # Получаем данные
        self.channels = cfg_data.get('channels', [])
        self.scaled_data = dat_data.get('scaled_data', [])
        self.header = dat_data.get('header', {})
        self.timestamps_us = self.header.get('timestamps_us', [])
        self.sample_rate = cfg_data.get('sample_rate', 4000)
        
        # Если timestamps пустой, генерируем его
        if not self.timestamps_us and self.scaled_data:
            step_us = 1e6 / self.sample_rate
            self.timestamps_us = [int(i * step_us) for i in range(len(self.scaled_data))]
    
    def _get_channel_name(self, channel_idx: int) -> str:
        """Получение имени канала с единицами измерения."""
        if channel_idx < len(self.channels):
            ch = self.channels[channel_idx]
            name = ch.get('name', f'Channel {channel_idx}')
            units = ch.get('units', '')
            if units:
                return f'{name} ({units})'
            return name
        return f'Channel {channel_idx}'
    
    def plot(self, output_path: str = 'oscillograms_png') -> None:
        """
        Отрисовка осциллограммы и сохранение в файл.
        
        Args:
            output_path: Путь к папке для сохранения PNG файлов или полный путь к файлу
        """
        if not self.scaled_data:
            print("Нет данных для отрисовки")
            return
        
        num_channels = len(self.channels)
        if num_channels == 0:
            print("Нет каналов для отрисовки")
            return
        
        # Определяем имя файла для сохранения
        if output_path.endswith('.png'):
            save_path = Path(output_path)
            output_dir = save_path.parent
        else:
            output_dir = Path(output_path)
            output_dir.mkdir(parents=True, exist_ok=True)
            # Генерируем имя файла на основе cfg файла или default
            cfg_name = Path(self.cfg_data.get('cfg_file', 'oscillogram')).stem
            save_path = output_dir / f'{cfg_name}.png'
        
        # Создаем фигуру с подграфиками для каждого канала
        fig, axes = plt.subplots(num_channels, 1, figsize=(14, 3 * num_channels), 
                                  sharex=True, squeeze=False)
        axes = axes.flatten()
        
        # Конвертируем timestamps в секунды для оси X
        timestamps_sec = [t / 1e6 for t in self.timestamps_us]
        
        # Получаем информацию о неисправности если есть
        fault_channels = []
        normal_current_rms = None
        fault_current_rms = None
        fault_times = []
        
        if self.fault_data:
            fault_channels = set()
            for ft in self.fault_data.get('fault_times', []):
                fault_channels.update(ft.get('channels', []))
                fault_times.append({
                    'start_time_us': ft.get('start_time_us', 0),
                    'end_time_us': ft.get('end_time_us', 0)
                })
            normal_current_rms = self.fault_data.get('normal_current_rms')
            fault_current_rms = self.fault_data.get('fault_current_rms')
        
        # Отрисовка каждого канала
        for ch_idx in range(num_channels):
            ax = axes[ch_idx]
            
            # Получаем данные канала
            channel_values = [row[ch_idx] for row in self.scaled_data]
            channel_name = self._get_channel_name(ch_idx)
            
            # Рисуем сигнал
            ax.plot(timestamps_sec, channel_values, linewidth=0.8, label='Signal')
            
            # Подписываем оси
            ax.set_ylabel(channel_name, fontsize=10)
            
            # Добавляем сетку
            ax.grid(True, linestyle='--', alpha=0.7)
            
            # Если канал участвует в fault_data, рисуем горизонтальные линии
            if ch_idx in fault_channels:
                colors = {'normal': 'green', 'threshold': 'orange', 'fault': 'red'}
                
                # Линия normal_current_rms
                if normal_current_rms is not None:
                    ax.axhline(y=normal_current_rms, color=colors['normal'], 
                              linestyle='-', linewidth=2, 
                              label=f'Normal RMS={normal_current_rms:.3f}')
                
                # Линия уставки 1.2 * normal_current_rms
                if normal_current_rms is not None:
                    threshold = 1.2 * normal_current_rms
                    ax.axhline(y=threshold, color=colors['threshold'], 
                              linestyle='--', linewidth=2, 
                              label=f'Сurrent setting={threshold:.3f}')
                
                # Линия fault_current_rms
                if fault_current_rms is not None:
                    ax.axhline(y=fault_current_rms, color=colors['fault'], 
                              linestyle='-.', linewidth=2, 
                              label=f'Fault RMS={fault_current_rms:.3f}')
            
            # Вертикальные линии для fault_times (для всех каналов)
            for ft in fault_times:
                start_sec = ft['start_time_us'] / 1e6
                end_sec = ft['end_time_us'] / 1e6
                
                # Вертикальная линия начала КЗ
                ax.axvline(x=start_sec, color='purple', linestyle=':', 
                          linewidth=1.5, alpha=0.8)
                # Вертикальная линия конца КЗ
                ax.axvline(x=end_sec, color='purple', linestyle=':', 
                          linewidth=1.5, alpha=0.8)
        
        # Подпись оси X только на нижнем графике
        axes[-1].set_xlabel('Time (s)', fontsize=10)
        
        # Добавляем легенду на первый график (если есть fault_data и каналы с fault)
        if fault_channels:
            handles, labels = axes[0].get_legend_handles_labels()
            if handles:
                axes[0].legend(loc='upper right', fontsize=8)
        
        plt.tight_layout()
        plt.savefig(save_path, dpi=150, bbox_inches='tight')
        plt.show()
        plt.close(fig)
        
        print(f"\nОсциллограмма сохранена в: {save_path}")

'''
def test_oscillogram_ploter():
    """Тестирование OscillogramPloter на тестовых осциллограммах."""
    from comtrade_reader import ComtradeReader
    from fault_detector import FaultDetector
    
    print("=" * 60)
    print("Тестирование OscillogramPloter")
    print("=" * 60)
    
    # Создаем папку для результатов
    output_dir = 'oscillograms_png'
    os.makedirs(output_dir, exist_ok=True)
    
    test_files = ['TestSignals1', 'TestSignals2', 'TestSignals3', 'TestSignals4', 'TestSignals5']
    
    for test_name in test_files:
        print(f"\n--- {test_name} ---")
        
        cfg_path = f'oscillograms_9/{test_name}.cfg'
        dat_path = f'oscillograms_9/{test_name}.dat'
        
        try:
            # Чтение данных
            reader = ComtradeReader(cfg_path, dat_path)
            cfg_data = reader.read_cfg
            dat_data = reader.read_dat()
            
            # Определение токовых каналов (первые 3 канала обычно токовые)
            # Для TestSignals4 есть дополнительные токовые каналы 6-8
            if test_name == 'TestSignals4':
                channels = [0, 1, 2]  # Можно также добавить [6, 7, 8]
            else:
                channels = [0, 1, 2]
            
            # Детектирование неисправностей
            detector = FaultDetector(cfg_data, dat_data, channels=channels)
            fault_data = detector.detect()
            
            print(f"Fault detection result: {fault_data['count']} faults detected")
            
            # Отрисовка осциллограммы
            ploter = OscillogramPloter(cfg_data, dat_data, fault_data)
            output_path = f'{output_dir}/{test_name}.png'
            ploter.plot(output_path)
            
        except Exception as e:
            print(f"Ошибка при обработке {test_name}: {e}")
            import traceback
            traceback.print_exc()
    
    print("\n" + "=" * 60)
    print("Тестирование завершено")
    print("=" * 60)


if __name__ == '__main__':
    test_oscillogram_ploter()
'''