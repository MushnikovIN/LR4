"""
Класс для отображения осциллограмм аварийных событий
"""

import sqlite3
import math
from typing import List, Tuple
from collections import deque
import matplotlib.pyplot as plt


class OscilloscopeViewer:
    """
    Класс для отображения осциллограмм аварийных событий
    """
    
    def __init__(self, reader):
        """
        Инициализация просмотрщика осциллограмм
        
        Args:
            reader: объект ComtradeReader с загруженными данными
        """
        self.reader = reader
        self.fault_start = None
        self.fault_end = None
        self.settings = None
    
    def load_data_from_reader(self, channel_idx: int, 
                              start_time: float = None, 
                              end_time: float = None) -> Tuple[List[float], List[float]]:
        """
        Загрузка данных из объекта reader
        
        Args:
            channel_idx: индекс канала для отображения
            start_time: время начала периода отображения
            end_time: время окончания периода отображения
            
        Returns:
            кортеж (время, значения)
        """
        time_array = self.reader.get_time_array()
        values = self.reader.get_samples_for_channel(channel_idx)
        
        # Фильтрация по времени если указано
        if start_time is not None or end_time is not None:
            filtered_time = []
            filtered_values = []
            for t, v in zip(time_array, values):
                if start_time is not None and t < start_time:
                    continue
                if end_time is not None and t > end_time:
                    continue
                filtered_time.append(t)
                filtered_values.append(v)
            time_array = filtered_time
            values = filtered_values
        
        return time_array, values
    
    def plot_oscillogram(self, channel_name: str, channel_idx: int,
                        start_time: float = None, 
                        end_time: float = None,
                        fault_start: float = None,
                        fault_end: float = None,
                        settings: float = None):
        """
        Построение осциллограммы
        
        Args:
            channel_name: имя канала для отображения
            channel_idx: индекс канала в reader
            start_time: время начала периода отображения
            end_time: время окончания периода отображения
            fault_start: время начала КЗ
            fault_end: время окончания КЗ
            settings: значение уставки
        """
        time_array, values = self.load_data_from_reader(channel_idx, start_time, end_time)
        
        if not time_array:
            print(f"Нет данных для канала {channel_name}")
            return
        
        fig, axes = plt.subplots(2, 1, figsize=(12, 8))
        
        # График мгновенных значений
        axes[0].plot(time_array, values, 'b-', linewidth=0.5, label='Ток/Напряжение')
        axes[0].set_xlabel('Время (с)')
        axes[0].set_ylabel('Значение')
        axes[0].set_title(f'Осциллограмма канала: {channel_name}')
        axes[0].grid(True)
        axes[0].legend()
        
        # Маркеры КЗ
        if fault_start is not None and fault_end is not None:
            axes[0].axvspan(fault_start, fault_end, alpha=0.3, color='red', 
                          label=f'КЗ: {fault_start:.4f} - {fault_end:.4f} с')
        
        # График действующего значения (расчет через скользящее окно)
        window_size = 80  # примерно период для 50 Гц при 4000 Гц дискретизации
        
        rms_values = []
        window = deque(maxlen=window_size)
        
        for val in values:
            window.append(val)
            if len(window) >= window_size:
                rms = math.sqrt(sum(v**2 for v in window) / len(window))
                rms_values.append(rms)
            else:
                rms_values.append(None)
        
        rms_time = time_array[window_size-1:] if len(time_array) >= window_size else []
        rms_values = [v for v in rms_values if v is not None]
        
        if rms_values:
            axes[1].plot(rms_time, rms_values, 'g-', linewidth=1, label='Действующее значение')
            if settings is not None:
                axes[1].axhline(y=settings, color='r', linestyle='--', 
                              label=f'Уставка: {settings:.4f}')
            axes[1].set_xlabel('Время (с)')
            axes[1].set_ylabel('RMS')
            axes[1].set_title('Действующее значение')
            axes[1].grid(True)
            axes[1].legend()
        
        plt.tight_layout()
        plt.savefig(f'oscillogram_{channel_name}.png', dpi=150)
        print(f"Осциллограмма сохранена: oscillogram_{channel_name}.png")
        plt.show()
