"""
Класс для чтения файлов COMTRADE (.cfg и .dat)
"""

import re
from typing import List, Dict


class ComtradeReader:
    """
    Класс для чтения файлов COMTRADE (.cfg и .dat)
    """
    
    def __init__(self, filepath: str):
        """
        Инициализация читателя COMTRADE файлов
        
        Args:
            filepath: путь к файлу .cfg или .dat
        """
        self.filepath = filepath
        if filepath.endswith('.cfg'):
            self.cfg_path = filepath
            self.dat_path = filepath.replace('.cfg', '.dat')
        elif filepath.endswith('.dat'):
            self.dat_path = filepath
            self.cfg_path = filepath.replace('.dat', '.cfg')
        else:
            raise ValueError("Файл должен иметь расширение .cfg или .dat")
        
        self.cfg_data = {}
        self.analog_channels = []
        self.digital_channels = []
        self.samples = []
        
    def read_cfg(self) -> Dict:
        """
        Чтение и парсинг .cfg файла
        
        Returns:
            словарь с данными конфигурации
        """
        with open(self.cfg_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        # Первая строка: версия и год стандарта
        self.cfg_data['version'] = lines[0].strip()
        
        # Вторая строка: количество каналов (всего, аналоговых, дискретных)
        parts = lines[1].strip().split(',')
        self.cfg_data['total_channels'] = int(parts[0])
        self.cfg_data['analog_channels'] = int(parts[1].replace('A', ''))
        self.cfg_data['digital_channels'] = int(parts[2].replace('D', ''))
        
        # Чтение аналоговых каналов
        self.analog_channels = []
        line_idx = 2
        for i in range(self.cfg_data['analog_channels']):
            parts = lines[line_idx].strip().split(',')
            channel = {
                'number': int(parts[0]),
                'name': parts[1],
                'phase': parts[2] if len(parts) > 2 else '',
                'unit': parts[5] if len(parts) > 5 else '',
                'multiplier': float(parts[6]) if len(parts) > 6 else 1.0,
                'offset': float(parts[7]) if len(parts) > 7 else 0.0,
                'min_value': int(parts[8]) if len(parts) > 8 else -32768,
                'max_value': int(parts[9]) if len(parts) > 9 else 32767,
            }
            self.analog_channels.append(channel)
            line_idx += 1
        
        # Чтение дискретных каналов
        self.digital_channels = []
        for i in range(self.cfg_data['digital_channels']):
            parts = lines[line_idx].strip().split(',')
            # Обработка случая, когда normal_state может быть пустым
            normal_state = 0
            if len(parts) > 3 and parts[3].strip():
                try:
                    normal_state = int(parts[3])
                except ValueError:
                    normal_state = 0
            channel = {
                'number': int(parts[0]),
                'name': parts[1],
                'normal_state': normal_state
            }
            self.digital_channels.append(channel)
            line_idx += 1
        
        # Частота сети
        self.cfg_data['frequency'] = float(lines[line_idx].strip())
        line_idx += 1
        
        # Тип развертки (обычно 1)
        self.cfg_data['sweep_type'] = int(lines[line_idx].strip())
        line_idx += 1
        
        # Период дискретизации и количество выборок
        parts = lines[line_idx].strip().split(',')
        self.cfg_data['time_multiplier'] = float(parts[0])
        self.cfg_data['num_samples'] = int(parts[1])
        line_idx += 1
        
        # Дата и время начала
        self.cfg_data['start_date'] = lines[line_idx].strip()
        line_idx += 1
        
        # Дата и время окончания (может совпадать с началом)
        self.cfg_data['end_date'] = lines[line_idx].strip()
        line_idx += 1
        
        # Формат данных (ASCII, BINARY и т.д.)
        self.cfg_data['data_format'] = lines[line_idx].strip()
        line_idx += 1
        
        # Дополнительные поля (CTT, HDR и т.д.)
        if line_idx < len(lines):
            self.cfg_data['additional'] = lines[line_idx].strip()
        
        return self.cfg_data
    
    def read_dat(self) -> List[Dict]:
        """
        Чтение и парсинг .dat файла
        
        Returns:
            список словарей с выборками
        """
        if not self.cfg_data:
            self.read_cfg()
        
        self.samples = []
        
        with open(self.dat_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                
                parts = [p.strip() for p in line.split(',')]
                
                # Подсчет количества значений в строке данных
                # Формат: номер_выборки, время, аналоговые_каналы, дискретные_каналы
                num_values_in_line = len(parts)
                expected_analog = self.cfg_data['analog_channels']
                expected_digital = self.cfg_data['digital_channels']
                
                # Адаптивное определение количества каналов по данным
                # Если в строке меньше данных чем ожидалось, корректируем
                actual_analog = min(expected_analog, num_values_in_line - 2 - expected_digital)
                
                sample = {
                    'sample_number': int(parts[0]),
                    'time_us': int(parts[1]),  # время в микросекундах
                    'time_s': int(parts[1]) * self.cfg_data['time_multiplier'] / 1e6,  # время в секундах
                    'analog_values_raw': [],
                    'analog_values_scaled': [],
                    'digital_values': []
                }
                
                # Чтение аналоговых значений
                for i in range(actual_analog):
                    raw_value = int(parts[2 + i])
                    if i < len(self.analog_channels):
                        channel = self.analog_channels[i]
                        scaled_value = raw_value * channel['multiplier'] + channel['offset']
                    else:
                        scaled_value = raw_value
                    sample['analog_values_raw'].append(raw_value)
                    sample['analog_values_scaled'].append(scaled_value)
                
                # Чтение дискретных значений
                digital_start = 2 + actual_analog
                actual_digital = num_values_in_line - digital_start
                for i in range(actual_digital):
                    if digital_start + i < num_values_in_line:
                        sample['digital_values'].append(int(parts[digital_start + i]))
                
                self.samples.append(sample)
        
        return self.samples
    
    def get_channel_names(self) -> List[str]:
        """Получить имена всех аналоговых каналов"""
        return [ch['name'] for ch in self.analog_channels]
    
    def get_samples_for_channel(self, channel_idx: int) -> List[float]:
        """
        Получить все выборки для указанного канала
        
        Args:
            channel_idx: индекс канала (0-based)
            
        Returns:
            список масштабированных значений
        """
        if not self.samples:
            self.read_dat()
        return [s['analog_values_scaled'][channel_idx] for s in self.samples]
    
    def get_time_array(self) -> List[float]:
        """Получить массив времени в секундах"""
        if not self.samples:
            self.read_dat()
        return [s['time_s'] for s in self.samples]
    
    def get_actual_analog_channels_count(self) -> int:
        """Получить фактическое количество аналоговых каналов в данных"""
        if not self.samples:
            self.read_dat()
        if self.samples:
            return len(self.samples[0]['analog_values_scaled'])
        return 0
    
    def get_actual_channel_names(self) -> List[str]:
        """Получить имена фактических каналов из данных"""
        if not self.samples:
            self.read_dat()
        actual_count = self.get_actual_analog_channels_count()
        names = []
        for i in range(actual_count):
            if i < len(self.analog_channels):
                names.append(self.analog_channels[i]['name'])
            else:
                names.append(f'Channel_{i}')
        return names
