"""
Лабораторная работа 4: Чтение COMTRADE файлов, запись в БД и анализ с фильтром Фурье

Классы:
1. ComtradeReader - считывание данных из файлов COMTRADE (.cfg и .dat)
2. DatabaseWriter - запись данных в SQLite базы данных
3. FourierFilter - фильтр Фурье для выделения основной гармоники
4. FaultDetector - определение времени начала и окончания КЗ
5. OscilloscopeViewer - отображение осциллограмм
"""

import sqlite3
import re
import math
import argparse
from datetime import datetime
from typing import List, Dict, Tuple, Optional
import matplotlib.pyplot as plt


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


class DatabaseWriter:
    """
    Класс для записи данных COMTRADE в SQLite базы данных
    """
    
    def __init__(self, db_name: str):
        """
        Инициализация писателя БД
        
        Args:
            db_name: имя файла базы данных
        """
        self.db_name = db_name
        self.conn = None
        self.cursor = None
    
    def connect(self):
        """Подключение к базе данных"""
        self.conn = sqlite3.connect(self.db_name)
        self.cursor = self.conn.cursor()
    
    def close(self):
        """Закрытие подключения к базе данных"""
        if self.conn:
            self.conn.close()
    
    def create_cfg_database(self, cfg_data: Dict, analog_channels: List[Dict], 
                           digital_channels: List[Dict]):
        """
        Создание БД для хранения данных .cfg файла
        
        Args:
            cfg_data: данные конфигурации
            analog_channels: список аналоговых каналов
            digital_channels: список дискретных каналов
        """
        self.connect()
        
        # Таблица основной информации
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS config_info (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version TEXT,
                total_channels INTEGER,
                analog_channels INTEGER,
                digital_channels INTEGER,
                frequency REAL,
                sweep_type INTEGER,
                time_multiplier REAL,
                num_samples INTEGER,
                start_date TEXT,
                end_date TEXT,
                data_format TEXT
            )
        ''')
        
        # Таблица аналоговых каналов
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS analog_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_number INTEGER,
                name TEXT,
                phase TEXT,
                unit TEXT,
                multiplier REAL,
                offset REAL,
                min_value INTEGER,
                max_value INTEGER
            )
        ''')
        
        # Таблица дискретных каналов
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS digital_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_number INTEGER,
                name TEXT,
                normal_state INTEGER
            )
        ''')
        
        # Вставка данных
        self.cursor.execute('''
            INSERT INTO config_info (version, total_channels, analog_channels, 
                                     digital_channels, frequency, sweep_type,
                                     time_multiplier, num_samples, start_date,
                                     end_date, data_format)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            cfg_data.get('version', ''),
            cfg_data.get('total_channels', 0),
            cfg_data.get('analog_channels', 0),
            cfg_data.get('digital_channels', 0),
            cfg_data.get('frequency', 50.0),
            cfg_data.get('sweep_type', 1),
            cfg_data.get('time_multiplier', 1.0),
            cfg_data.get('num_samples', 0),
            cfg_data.get('start_date', ''),
            cfg_data.get('end_date', ''),
            cfg_data.get('data_format', 'ASCII')
        ))
        
        for ch in analog_channels:
            self.cursor.execute('''
                INSERT INTO analog_channels (channel_number, name, phase, unit,
                                            multiplier, offset, min_value, max_value)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                ch['number'], ch['name'], ch.get('phase', ''), ch.get('unit', ''),
                ch['multiplier'], ch['offset'], ch['min_value'], ch['max_value']
            ))
        
        for ch in digital_channels:
            self.cursor.execute('''
                INSERT INTO digital_channels (channel_number, name, normal_state)
                VALUES (?, ?, ?)
            ''', (ch['number'], ch['name'], ch['normal_state']))
        
        self.conn.commit()
        self.close()
        print(f"БД конфигурации создана: {self.db_name}")
    
    def create_dat_database(self, samples: List[Dict], channel_names: List[str]):
        """
        Создание БД для хранения данных .dat файла
        
        Args:
            samples: список выборок
            channel_names: имена каналов
        """
        self.connect()
        
        # Создание таблицы выборок
        columns = ', '.join([f'channel_{i}_val REAL' for i in range(len(channel_names))])
        create_sql = f'''
            CREATE TABLE IF NOT EXISTS samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sample_number INTEGER,
                time_us INTEGER,
                time_s REAL,
                {columns}
            )
        '''
        self.cursor.execute(create_sql)
        
        # Вставка данных - 3 базовых поля + количество каналов
        placeholders = ', '.join(['?' for _ in range(3 + len(channel_names))])
        insert_sql = f'''
            INSERT INTO samples (sample_number, time_us, time_s, 
                                {', '.join([f'channel_{i}_val' for i in range(len(channel_names))])})
            VALUES ({placeholders})
        '''
        
        for sample in samples:
            values = [
                sample['sample_number'],
                sample['time_us'],
                sample['time_s'],
                *sample['analog_values_scaled']
            ]
            self.cursor.execute(insert_sql, values)
        
        self.conn.commit()
        self.close()
        print(f"БД данных создана: {self.db_name}")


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


class OscilloscopeViewer:
    """
    Класс для отображения осциллограмм аварийных событий
    """
    
    def __init__(self, db_name_cfg: str, db_name_dat: str):
        """
        Инициализация просмотрщика осциллограмм
        
        Args:
            db_name_cfg: имя БД с конфигурацией
            db_name_dat: имя БД с данными
        """
        self.db_cfg = db_name_cfg
        self.db_dat = db_name_dat
        self.fault_start = None
        self.fault_end = None
        self.settings = None
    
    def load_data_from_db(self, channel_name: str, 
                         start_time: float = None, 
                         end_time: float = None) -> Tuple[List[float], List[float]]:
        """
        Загрузка данных из БД
        
        Args:
            channel_name: имя канала для отображения
            start_time: время начала периода отображения
            end_time: время окончания периода отображения
            
        Returns:
            кортеж (время, значения)
        """
        conn = sqlite3.connect(self.db_dat)
        cursor = conn.cursor()
        
        # Получаем номер канала по имени из БД конфигурации
        conn_cfg = sqlite3.connect(self.db_cfg)
        cursor_cfg = conn_cfg.cursor()
        cursor_cfg.execute("SELECT channel_number FROM analog_channels WHERE name LIKE ?", 
                          (f'%{channel_name}%',))
        result = cursor_cfg.fetchone()
        conn_cfg.close()
        
        if result:
            channel_num = result[0] - 1  # 0-based индекс
            column_name = f'channel_{channel_num}_val'
            
            query = f"SELECT time_s, {column_name} FROM samples"
            conditions = []
            params = []
            
            if start_time is not None:
                conditions.append("time_s >= ?")
                params.append(start_time)
            if end_time is not None:
                conditions.append("time_s <= ?")
                params.append(end_time)
            
            if conditions:
                query += " WHERE " + " AND ".join(conditions)
            
            cursor.execute(query, params)
            rows = cursor.fetchall()
            
            time_array = [row[0] for row in rows]
            values = [row[1] for row in rows]
        else:
            time_array = []
            values = []
        
        conn.close()
        return time_array, values
    
    def plot_oscillogram(self, channel_name: str, 
                        start_time: float = None, 
                        end_time: float = None,
                        fault_start: float = None,
                        fault_end: float = None,
                        settings: float = None):
        """
        Построение осциллограммы
        
        Args:
            channel_name: имя канала для отображения
            start_time: время начала периода отображения
            end_time: время окончания периода отображения
            fault_start: время начала КЗ
            fault_end: время окончания КЗ
            settings: значение уставки
        """
        time_array, values = self.load_data_from_db(channel_name, start_time, end_time)
        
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
        from collections import deque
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


def process_comtrade_file(filepath: str):
    """
    Обработка COMTRADE файла: чтение, создание БД
    
    Args:
        filepath: путь к файлу .cfg или .dat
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
    
    # Создание имен БД на основе имени файла
    base_name = filepath.replace('.cfg', '').replace('.dat', '')
    db_cfg_name = f"{base_name}_config.db"
    db_dat_name = f"{base_name}_data.db"
    
    # Запись в БД конфигурации
    db_writer_cfg = DatabaseWriter(db_cfg_name)
    db_writer_cfg.create_cfg_database(cfg_data, reader.analog_channels, reader.digital_channels)
    
    # Запись в БД данных с использованием фактических имен каналов
    db_writer_dat = DatabaseWriter(db_dat_name)
    db_writer_dat.create_dat_database(samples, channel_names)
    
    return reader, db_cfg_name, db_dat_name


def analyze_file(filepath: str):
    """
    Полный анализ файла: чтение, БД, фильтр Фурье, обнаружение КЗ
    
    Args:
        filepath: путь к файлу .cfg или .dat
    """
    # Обработка файла и создание БД
    reader, db_cfg, db_dat = process_comtrade_file(filepath)
    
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
    viewer = OscilloscopeViewer(db_cfg, db_dat)
    
    # Отображение первого канала (ток)
    print(f"\nПостроение осциллограммы для канала: {channel_names[0]}")
    viewer.plot_oscillogram(
        channel_names[0],
        fault_start=fault_start,
        fault_end=fault_end,
        settings=settings
    )
    
    return {
        'fault_start': fault_start,
        'fault_end': fault_end,
        'settings': settings,
        'db_cfg': db_cfg,
        'db_dat': db_dat
    }


def main():
    """Основная функция программы"""
    parser = argparse.ArgumentParser(
        description='Анализ COMTRADE файлов: чтение, БД, фильтр Фурье, обнаружение КЗ'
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
        
        # Если указаны параметры для отображения
        if args.channel:
            viewer = OscilloscopeViewer(result['db_cfg'], result['db_dat'])
            viewer.plot_oscillogram(
                args.channel,
                start_time=args.start_time,
                end_time=args.end_time,
                fault_start=result['fault_start'],
                fault_end=result['fault_end'],
                settings=result['settings']
            )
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
