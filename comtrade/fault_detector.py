"""
Класс для определения времени начала и окончания короткого замыкания
"""

from typing import Tuple, Optional

from .reader import ComtradeReader
from .fourier_filter import FourierFilter


class FaultDetector:
    """
    Класс для определения времени начала и окончания короткого замыкания
    """
    
    def __init__(self, reader: ComtradeReader, fourier_filter: FourierFilter):
        """
        Инициализация детектора КЗ
        
        Args:
            reader: объект для чтения COMTRADE файлов
            fourier_filter: фильтр Фурье для расчетов
        """
        self.reader = reader
        self.filter = fourier_filter
        self.settings_threshold = None
        self.is_current_based = True  # True - уставка по току, False - по сопротивлению
    
    def calculate_settings(self, current_channel_idx: int = 0, 
                          voltage_channel_idx: Optional[int] = None,
                          k_factor: float = 1.2) -> float:
        """
        Расчет уставки защиты
        
        Args:
            current_channel_idx: индекс канала тока
            voltage_channel_idx: индекс канала напряжения (если есть)
            k_factor: коэффициент отстройки (1.2 для тока, 0.9 для сопротивления)
            
        Returns:
            значение уставки
        """
        if not self.reader.samples:
            self.reader.read_dat()
        
        current_samples = self.reader.get_samples_for_channel(current_channel_idx)
        
        # Определяем нормальный режим (берем первые периоды до предполагаемого КЗ)
        normal_samples_count = min(self.filter.period_samples * 5, len(current_samples) // 4)
        normal_current = current_samples[:normal_samples_count]
        
        if voltage_channel_idx is not None:
            # Расчет уставки по сопротивлению
            voltage_samples = self.reader.get_samples_for_channel(voltage_channel_idx)
            normal_voltage = voltage_samples[:normal_samples_count]
            
            # Среднее сопротивление в нормальном режиме
            z_normal = self.filter.calculate_impedance(normal_voltage, normal_current, 0)
            self.settings_threshold = z_normal * 0.9  # коэффициент отстройки для сопротивления
            self.is_current_based = False
        else:
            # Расчет уставки по току
            i_normal_rms = self.filter.calculate_rms(normal_current, 0)
            self.settings_threshold = i_normal_rms * k_factor  # коэффициент отстройки 1.2
            self.is_current_based = True
        
        return self.settings_threshold
    
    def detect_fault(self, current_channel_idx: int = 0,
                    voltage_channel_idx: Optional[int] = None) -> Tuple[float, float]:
        """
        Определение времени начала и окончания КЗ
        
        Args:
            current_channel_idx: индекс канала тока
            voltage_channel_idx: индекс канала напряжения (если есть)
            
        Returns:
            кортеж (время_начала_КЗ, время_окончания_КЗ) в секундах
        """
        if not self.reader.samples:
            self.reader.read_dat()
        
        if self.settings_threshold is None:
            self.calculate_settings(current_channel_idx, voltage_channel_idx)
        
        time_array = self.reader.get_time_array()
        
        if self.is_current_based:
            # Анализ по току
            current_samples = self.reader.get_samples_for_channel(current_channel_idx)
            rms_values = self.filter.calculate_rms_sliding(current_samples)
            
            fault_start = None
            fault_end = None
            
            in_fault = False
            for i, rms in enumerate(rms_values):
                if rms > self.settings_threshold and not in_fault:
                    fault_start = time_array[i]
                    in_fault = True
                elif rms <= self.settings_threshold and in_fault:
                    fault_end = time_array[i]
                    break
            
            if in_fault and fault_end is None:
                fault_end = time_array[-1]
        
        else:
            # Анализ по сопротивлению
            current_samples = self.reader.get_samples_for_channel(current_channel_idx)
            voltage_samples = self.reader.get_samples_for_channel(voltage_channel_idx)
            
            fault_start = None
            fault_end = None
            in_fault = False
            
            for i in range(len(current_samples) - self.filter.period_samples + 1):
                z = self.filter.calculate_impedance(
                    voltage_samples[i:i+self.filter.period_samples],
                    current_samples[i:i+self.filter.period_samples],
                    0
                )
                
                if z < self.settings_threshold and not in_fault:
                    fault_start = time_array[i]
                    in_fault = True
                elif z >= self.settings_threshold and in_fault:
                    fault_end = time_array[i]
                    break
            
            if in_fault and fault_end is None:
                fault_end = time_array[-1]
        
        if fault_start is None:
            fault_start = 0.0
        if fault_end is None:
            fault_end = time_array[-1] if time_array else 0.0
        
        return (fault_start, fault_end)
