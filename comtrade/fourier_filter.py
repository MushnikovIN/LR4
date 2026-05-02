"""
Класс фильтра Фурье для выделения основной гармоники
"""

import math
from typing import List


class FourierFilter:
    """
    Класс фильтра Фурье для выделения основной гармоники
    
    Принцип работы основан на формировании ортогональных составляющих:
    Fx = kф * Σ(x(k*Δtд) * sin(2π*f0*k*Δtд))
    Fy = kф * Σ(x(k*Δtд) * cos(2π*f0*k*Δtд))
    """
    
    def __init__(self, frequency: float = 50.0, sampling_rate: float = 4000.0):
        """
        Инициализация фильтра Фурье
        
        Args:
            frequency: частота сигнала (Гц), обычно 50 Гц
            sampling_rate: частота дискретизации (Гц)
        """
        self.frequency = frequency
        self.sampling_rate = sampling_rate
        self.period_samples = int(sampling_rate / frequency)  # число выборок за период
        self.k_fourier = 2.0 / self.period_samples  # коэффициент Фурье для компенсации
    
    def calculate_rms(self, samples: List[float], start_idx: int = 0) -> float:
        """
        Расчет действующего значения тока/напряжения с помощью фильтра Фурье
        
        Args:
            samples: список выборок сигнала
            start_idx: начальный индекс для расчета
            
        Returns:
            действующее значение (RMS)
        """
        if start_idx + self.period_samples > len(samples):
            # Если недостаточно выборок, берем доступные
            available = len(samples) - start_idx
            if available < 4:
                return 0.0
            m = available
        else:
            m = self.period_samples
        
        fx = 0.0
        fy = 0.0
        
        for k in range(m):
            x_k = samples[start_idx + k]
            angle = 2 * math.pi * self.frequency * k / self.sampling_rate
            fx += x_k * math.sin(angle)
            fy += x_k * math.cos(angle)
        
        fx *= self.k_fourier
        fy *= self.k_fourier
        
        # Амплитуда вектора
        amplitude = math.sqrt(fx**2 + fy**2)
        
        # Действующее значение (RMS) = амплитуда / sqrt(2)
        rms = amplitude / math.sqrt(2)
        
        return rms
    
    def calculate_rms_sliding(self, samples: List[float]) -> List[float]:
        """
        Расчет скользящего действующего значения
        
        Args:
            samples: список выборок сигнала
            
        Returns:
            список действующих значений для каждой точки
        """
        rms_values = []
        
        for i in range(len(samples)):
            if i < self.period_samples - 1:
                # Для первых точек используем доступные выборки
                rms = self.calculate_rms(samples, 0)
            else:
                start_idx = i - self.period_samples + 1
                rms = self.calculate_rms(samples, start_idx)
            rms_values.append(rms)
        
        return rms_values
    
    def calculate_phase_angle(self, samples: List[float], start_idx: int = 0) -> float:
        """
        Расчет фазового угла сигнала
        
        Args:
            samples: список выборок сигнала
            start_idx: начальный индекс для расчета
            
        Returns:
            фазовый угол в радианах
        """
        m = min(self.period_samples, len(samples) - start_idx)
        
        fx = 0.0
        fy = 0.0
        
        for k in range(m):
            x_k = samples[start_idx + k]
            angle = 2 * math.pi * self.frequency * k / self.sampling_rate
            fx += x_k * math.sin(angle)
            fy += x_k * math.cos(angle)
        
        return math.atan2(fx, fy)
    
    def calculate_impedance(self, voltage_samples: List[float], 
                           current_samples: List[float], 
                           start_idx: int = 0) -> float:
        """
        Расчет сопротивления по действующим значениям напряжения и тока
        
        Args:
            voltage_samples: выборки напряжения
            current_samples: выборки тока
            start_idx: начальный индекс для расчета
            
        Returns:
            сопротивление в Омах
        """
        v_rms = self.calculate_rms(voltage_samples, start_idx)
        i_rms = self.calculate_rms(current_samples, start_idx)
        
        if i_rms == 0:
            return float('inf')
        
        return v_rms / i_rms
