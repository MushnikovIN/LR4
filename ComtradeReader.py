"""
Comtrade Reader Module
"""

import re
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path


class ComtradeReader:
    def __init__(self, cfg_path: str, dat_path: Optional[str] = None):
        self.cfg_path = Path(cfg_path)
        if dat_path is None:
            self.dat_path = self.cfg_path.with_suffix('.dat')
        else:
            self.dat_path = Path(dat_path)
        
        self._cfg_data: Optional[Dict[str, Any]] = None
        self._dat_data: Optional[Dict[str, Any]] = None

    @property
    def read_cfg(self) -> Dict[str, Any]:
        with open(self.cfg_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        cfg_data = {'channels': []}

        # Line 1: Версия
        version_line = lines[0].strip()
        parts = [p.strip() for p in version_line.split(',')]
        cfg_data['version'] = parts[0] if parts else ''
        if len(parts) >= 3:
            cfg_data['standard_version'] = parts[2]

        # Line 2: Количество каналов
        channel_line = lines[1].strip()
        channel_parts = [p.strip() for p in channel_line.split(',')]
        cfg_data['total_channels'] = int(channel_parts[0])
        cfg_data['analog_channels'] = int(channel_parts[1][:-1])
        cfg_data['digital_channels'] = int(channel_parts[2][:-1])

        channel_start = 2
        for i in range(cfg_data['total_channels']):
            line_idx = channel_start + i
            if line_idx < len(lines):
                channel_info = self._parse_channel_line(lines[line_idx].strip())
                cfg_data['channels'].append(channel_info)
        
        # частота
        idx = channel_start + cfg_data['total_channels']
        cfg_data['frequency'] = float(lines[idx].strip())

        idx += 1
        cfg_data['num_rates'] = int(lines[idx].strip())
        
        # частота дискретизации и номер последнего измерения
        idx += 1
        sample_parts = [p.strip() for p in lines[idx].strip().split(',')]
        cfg_data['sample_rate'] = float(sample_parts[0])
        cfg_data['num_samples'] = int(sample_parts[1]) if len(sample_parts) > 1 else int(sample_parts[0])
        
        # время начала измений
        idx += 1
        cfg_data['start_time'] = self._parse_datetime(lines[idx].strip())
        
        # время конца измерений
        idx += 1
        cfg_data['end_time'] = self._parse_datetime(lines[idx].strip())

        idx += 1
        cfg_data['data_format'] = lines[idx].strip().upper()

        idx += 1
        cfg_data['flags'] = lines[idx].strip()
        
        self._cfg_data = cfg_data
        return cfg_data
    
    def _parse_channel_line(self, line: str) -> Dict[str, Any]:
        parts = [p.strip() for p in line.split(',')]

        # Определяем тип канала по количеству полей
        # Дискретный канал: nn,id,m (3 поля) где m - нормальное состояние (0 или 1)
        # Аналоговый канал: 13 полей
        #   index,name,phasing_id,ccitt,units,multiplier,offset,skew,min_val,max_val,primary,secondary,PS
        is_digital = len(parts) < 10

        if is_digital:
            # Дискретный канал: nn,id,m
            # где m - нормальное состояние этого канала (0 или 1)
            channel = {
                'index': int(float(parts[0])) if len(parts) > 0 and parts[0] else 0,
                'name': parts[1] if len(parts) > 1 else '',
                'normal_state': int(float(parts[2])) if len(parts) > 2 and parts[2] else 0
            }
        else:
            # Аналоговый канал со всеми полями
            channel = {
                'index': int(float(parts[0])) if len(parts) > 0 and parts[0] else 0,
                'name': parts[1] if len(parts) > 1 else '',
                'phasing_id': parts[2] if len(parts) > 2 else '',
                'ccitt': parts[3] if len(parts) > 3 else '',
                'units': parts[4] if len(parts) > 4 else '',
                'multiplier': float(parts[5]) if len(parts) > 5 and parts[5] else 1.0,
                'offset': float(parts[6]) if len(parts) > 6 and parts[6] else 0.0,
                'skew': float(parts[7]) if len(parts) > 7 and parts[7] else 0.0,
                'min_val': float(parts[8]) if len(parts) > 8 and parts[8] else 0.0,
                'max_val': float(parts[9]) if len(parts) > 9 and parts[9] else 0.0,
                'primary': float(parts[10]) if len(parts) > 10 and parts[10] else 1.0,
                'secondary': float(parts[11]) if len(parts) > 11 and parts[11] else 1.0,
                'ps_indicator': parts[12] if len(parts) > 12 else 'S'
            }
        
        return channel
    
    def _parse_datetime(self, dt_string: str) -> Optional[datetime]:
        try:
            dt_string = dt_string.strip()
            if ',' in dt_string:
                date_part, time_part = dt_string.split(',', 1)
                day, month, year = map(int, date_part.split('/'))
                time_components = time_part.split(':')
                hour = int(time_components[0])
                minute = int(time_components[1])
                
                sec_parts = time_components[2].split('.')
                second = int(sec_parts[0])
                microsecond = int(sec_parts[1].ljust(6, '0')[:6]) if len(sec_parts) > 1 else 0
                
                return datetime(year, month, day, hour, minute, second, microsecond)
        except (ValueError, IndexError):
            pass
        return None
    
    def read_dat(self) -> Dict[str, Any]:
        if self._cfg_data is None:
            self.read_cfg
        
        cfg_data = self._cfg_data
        channels = cfg_data['channels']
        num_channels = len(channels)
        

        raw_data = []
        scaled_data = []
        sample_numbers = []
        timestamps = []
        status_bytes = []
        

        column_names = []
        for ch in channels:

            if ch.get('units'):
                col_name = f"{ch['name']}__{ch['units']}"
            else:
                col_name = ch['name']
            column_names.append(col_name)
        
        # Add header columns
        header_columns = ['sample_number', 'timestamp_us']
        if cfg_data.get('data_format') == 'ASCII' and cfg_data.get('flags', '').strip():
            header_columns.append('status_byte')
        
        with open(self.dat_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                

                values = [v.strip() for v in line.split(',')]
                
                if len(values) < 2:
                    continue
                

                sample_num = int(values[0])
                sample_numbers.append(sample_num)
                

                timestamp_us = int(values[1])
                timestamps.append(timestamp_us)
                

                has_status = False
                if cfg_data.get('flags', '').strip():

                    if len(values) > num_channels + 2:
                        has_status = True
                        status_bytes.append(int(values[-1]))

                channel_values_start = 2
                channel_values_end = len(values) - 1 if has_status else len(values)
                
                raw_row = []
                scaled_row = []
                
                for i in range(min(num_channels, channel_values_end - channel_values_start)):
                    try:
                        raw_value = float(values[channel_values_start + i])
                        raw_row.append(raw_value)

                        ch = channels[i]
                        if 'multiplier' in ch and 'offset' in ch:
                            multiplier = ch['multiplier']
                            offset = ch['offset']
                            scaled_value = raw_value * multiplier + offset
                        else:

                            scaled_value = raw_value
                        scaled_row.append(scaled_value)
                    except (ValueError, IndexError):
                        raw_row.append(0.0)
                        scaled_row.append(0.0)

                raw_data.append(raw_row)
                scaled_data.append(scaled_row)
        
        dat_data = {
            'header': {
                'columns': header_columns + column_names,
                'sample_numbers': sample_numbers,
                'timestamps_us': timestamps,
                'status_bytes': status_bytes if status_bytes else None
            },
            'scaled_data': scaled_data,
            'column_names': column_names,
            'channel_info': channels,
            'metadata': {
                'cfg_file': str(self.cfg_path),
                'dat_file': str(self.dat_path),
                'num_samples': len(raw_data),
                'num_channels': num_channels,
                'sample_rate': cfg_data.get('sample_rate', 0),
                'frequency': cfg_data.get('frequency', 0),
                'start_time': cfg_data.get('start_time'),
                'data_format': cfg_data.get('data_format', 'ASCII')
            }
        }
        
        self._dat_data = dat_data
        return dat_data
